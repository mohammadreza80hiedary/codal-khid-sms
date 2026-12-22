from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..schemas import LoginIn
from ..security import admin_auth, client_ip, login_limiter, require_admin

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, request: Request) -> dict:
    client = client_ip(request)
    login_limiter.check(client)
    if not admin_auth.verify(body.username.strip(), body.password):
        login_limiter.fail(client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "نام کاربری یا رمز عبور درست نیست.")
    login_limiter.reset(client)
    token, expires_in = admin_auth.create_token()
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in, "username": body.username.strip()}


@router.get("/me")
def me(username: str = Depends(require_admin)) -> dict:
    return {"username": username}
