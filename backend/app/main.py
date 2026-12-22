"""FastAPI application: JSON API under /api, the React build everywhere else."""
from __future__ import annotations

import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select

from .api import announcements, audiences, auth, codal, dashboard, history, settings, symbols
from .config import config
from .database import init_db, session_scope
from .models import Symbol
from .security import admin_auth, require_admin
from .seed import seed
from .services.dispatcher import resume_interrupted
from .services.jobs import send_worker, sync_worker
from .services.pipeline import close_interrupted_runs
from .services.scheduler import auto_sync
from .settings_store import scheduler_settings

logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs full URLs at INFO, and a Telegram URL contains the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    with session_scope() as db:
        admin_auth.setup(db)
        seed(db)
        schedule = scheduler_settings(db)
    close_interrupted_runs()
    sync_worker.start()
    send_worker.start()
    resume_interrupted()
    auto_sync.start(schedule)
    logger.info("ready")
    yield
    auto_sync.stop()
    sync_worker.stop()
    send_worker.stop()


app = FastAPI(
    title="Codal SMS Hub",
    lifespan=lifespan,
    docs_url="/api/docs" if config.enable_docs else None,
    openapi_url="/api/openapi.json" if config.enable_docs else None,
    redoc_url=None,
)

if config.cors_origins:  # only needed when the frontend runs on another origin
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# --- Errors, always as {"detail": "<Persian text>"} ----------------------------------------------

_FIELD_NAMES = {
    "username": "نام کاربری", "sender": "شماره خط فرستنده", "provider": "پنل پیامک", "api_key": "کلید API",
    "chat_id": "شناسه کانال", "password": "رمز عبور", "symbol": "نماد", "full_name": "نام", "mobile": "شماره موبایل",
    "text": "متن", "from_date": "از تاریخ", "to_date": "تا تاریخ", "interval_minutes": "فاصله‌ی بررسی خودکار",
    "batch_count": "تعداد گروه‌ها", "batch_no": "شماره گروه", "count": "تعداد گروه‌ها", "size": "اندازه‌ی گروه",
    "chunk_size": "تعداد در هر درخواست", "chunk_delay": "فاصله‌ی بین درخواست‌ها", "file": "فایل",
    "vip_max_age_hours": "حداکثر سن اطلاعیه", "lookback_days": "بازه‌ی پیش‌فرض بررسی", "vip": "قالب مدیران",
    "shareholder": "قالب سهامداران", "telegram": "قالب تلگرام", "vip_pattern_vars": "متغیرهای پترن مدیران",
    "shareholder_pattern_vars": "متغیرهای پترن سهامداران", "api_base": "نشانی واسط تلگرام", "proxy": "پروکسی",
}


def _persian_error(error: dict) -> str:
    kind, context = error.get("type", ""), error.get("ctx") or {}
    if kind == "value_error":
        return str(error.get("msg", "")).removeprefix("Value error, ")
    field = next((str(part) for part in reversed(error.get("loc", ())) if isinstance(part, str)), "")
    name = _FIELD_NAMES.get(field, "ورودی")
    if kind == "missing":
        return f"«{name}» وارد نشده است."
    if kind == "greater_than_equal":
        return f"«{name}» نباید کمتر از {context.get('ge')} باشد."
    if kind == "less_than_equal":
        return f"«{name}» نباید بیشتر از {context.get('le')} باشد."
    if kind == "string_too_long":
        return f"«{name}» بیش از حد طولانی است."
    return f"مقدار «{name}» درست نیست."


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    messages = dict.fromkeys(_persian_error(error) for error in exc.errors())
    return JSONResponse({"detail": " ".join(messages)}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "خطای داخلی سرور؛ جزئیات در لاگ برنامه ثبت شد."}, status_code=500)


# --- Routes -------------------------------------------------------------------------------------

api = APIRouter(prefix="/api")


@api.get("/health", tags=["health"])
def health() -> dict:
    """Used by the hosting platform; touches the database so a missing disk shows up."""
    with session_scope() as db:
        db.scalar(select(Symbol.id).limit(1))
    return {"status": "ok"}


api.include_router(auth.router)
for module in (dashboard, codal, symbols, announcements, audiences, history, settings):
    api.include_router(module.router, dependencies=[Depends(require_admin)])


@api.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str) -> None:
    raise HTTPException(404, "این نشانی در API وجود ندارد.")


app.include_router(api)


def _static(file: Path, cache: str) -> Response:
    media_type = _MEDIA_TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    return Response(file.read_bytes(), media_type=media_type, headers={"Cache-Control": cache})


# Slim images have no /etc/mime.types, and a script served with a wrong type does not run.
_MEDIA_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".map": "application/json",
    ".html": "text/html; charset=utf-8",
}


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str) -> Response:
    """Static files of the React build; any other path is a page of the single-page app."""
    root = config.frontend_dist
    index = root / "index.html"
    if path:
        file = (root / path).resolve()
        if file.is_relative_to(root) and file.is_file():
            # Vite puts a content hash in the names under /assets.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return _static(file, cache)
        if path.startswith("assets/"):
            raise HTTPException(404, "فایل پیدا نشد.")
    if not index.is_file():
        raise HTTPException(503, "فایل‌های رابط کاربری ساخته نشده‌اند؛ در پوشه‌ی frontend دستور npm run build را اجرا کنید.")
    return _static(index, "no-cache")
