"""Single-admin authentication: bcrypt-checked credentials from the environment, JWT bearer tokens."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import config
from .models import AppSetting

logger = logging.getLogger(__name__)
ALGORITHM = "HS256"


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


class AdminAuth:
    """Holds the password hash and the signing key after setup() has run at startup."""

    def __init__(self) -> None:
        self._password_hash = ""
        self._secret = ""
        self._stamp = ""

    def setup(self, db: Session) -> None:
        self._secret = config.jwt_secret_key or self._stored(db, "jwt_secret", lambda: secrets.token_urlsafe(48))
        password = config.admin_password
        if password.startswith(("$2a$", "$2b$", "$2y$")):  # already a bcrypt hash
            self._password_hash = password
        elif password:
            self._password_hash = _hash(password)
        else:
            self._password_hash = self._stored(db, "admin_password_hash", self._generate_password)
            password = self._password_hash
        # Changing the credentials invalidates tokens issued before the change.
        self._stamp = hmac.new(
            self._secret.encode(), f"{config.admin_username}:{password}".encode(), hashlib.sha256
        ).hexdigest()[:16]

    @staticmethod
    def _generate_password() -> str:
        password = secrets.token_urlsafe(12)
        logger.warning(
            "ADMIN_PASSWORD is not set. Generated password for user '%s': %s  (shown only once)",
            config.admin_username,
            password,
        )
        return _hash(password)

    @staticmethod
    def _stored(db: Session, key: str, create) -> str:
        row = db.get(AppSetting, key)
        if row is None:
            row = AppSetting(key=key, value={"value": create()})
            db.add(row)
            db.commit()
        return row.value["value"]

    def verify(self, username: str, password: str) -> bool:
        try:
            password_ok = bcrypt.checkpw(password.encode()[:72], self._password_hash.encode())
        except ValueError:
            return False
        return hmac.compare_digest(username.encode(), config.admin_username.encode()) and password_ok

    def create_token(self) -> tuple[str, int]:
        lifetime = timedelta(hours=config.jwt_expire_hours)
        payload = {"sub": config.admin_username, "stamp": self._stamp, "exp": int(time.time() + lifetime.total_seconds())}
        return jwt.encode(payload, self._secret, algorithm=ALGORITHM), int(lifetime.total_seconds())

    def username_from(self, token: str) -> str | None:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[ALGORITHM])
        except jwt.PyJWTError:
            return None
        return payload.get("sub") if payload.get("stamp") == self._stamp else None


class LoginLimiter:
    """Slows down password guessing: 5 failures per client in 5 minutes."""

    def __init__(self, limit: int = 5, window: int = 300) -> None:
        self.limit, self.window = limit, window
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        if len(self._failures) <= 1000:
            return
        expired = [key for key, times in self._failures.items() if not times or now - times[-1] >= self.window]
        for key in expired:
            self._failures.pop(key, None)

    def check(self, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            recent = [t for t in self._failures.get(client, []) if now - t < self.window]
            if recent:
                self._failures[client] = recent
            else:
                self._failures.pop(client, None)
            if len(recent) >= self.limit:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS, "تعداد تلاش‌های ناموفق زیاد است؛ چند دقیقه‌ی دیگر دوباره امتحان کنید."
                )

    def fail(self, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            self._failures.setdefault(client, []).append(now)

    def reset(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)


admin_auth = AdminAuth()
login_limiter = LoginLimiter()
_bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    """The last X-Forwarded-For entry is the one the hosting proxy added; earlier ones are client-supplied."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def require_admin(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    username = admin_auth.username_from(credentials.credentials) if credentials else None
    if username is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "نشست شما معتبر نیست؛ دوباره وارد شوید.")
    return username
