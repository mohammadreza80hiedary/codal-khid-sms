"""Telegram channel publishing. Never raises: SMS sending must not depend on Telegram."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from ..settings_store import TelegramSettings

logger = logging.getLogger(__name__)


def _call(settings: TelegramSettings, method: str, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Returns (result, error). Errors never include the URL, because it holds the bot token."""
    if not settings.bot_token:
        return None, "توکن ربات تلگرام وارد نشده است."
    base = (settings.api_base or "https://api.telegram.org").rstrip("/")
    try:
        with httpx.Client(timeout=httpx.Timeout(20, connect=10), proxy=settings.proxy or None) as http:
            response = http.post(f"{base}/bot{settings.bot_token}/{method}", json=payload)
        data = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        logger.warning("telegram %s failed: %s", method, type(exc).__name__)
        return None, "سرور تلگرام در دسترس نیست؛ روی سرور داخل ایران معمولاً «نشانی واسط» یا «پروکسی» لازم است."
    if data.get("ok"):
        return data.get("result") or {}, ""
    code, detail = data.get("error_code"), str(data.get("description") or "")
    known = {401: "توکن ربات معتبر نیست.", 404: "توکن ربات معتبر نیست.", 403: "ربات در کانال ادمین نیست یا اجازه‌ی ارسال ندارد."}
    if "chat not found" in detail.lower():
        return None, "کانال پیدا نشد؛ شناسه‌ی کانال را بررسی کنید و ربات را ادمین کانال کنید."
    return None, known.get(code, f"تلگرام درخواست را نپذیرفت (کد {code}).")


def publish(settings: TelegramSettings, text: str) -> tuple[bool, str]:
    if not settings.enabled:
        return False, "انتشار در تلگرام در تنظیمات خاموش است."
    if not settings.chat_id:
        return False, "شناسه‌ی کانال تلگرام وارد نشده است."
    result, error = _call(settings, "sendMessage", {"chat_id": settings.chat_id, "text": text, "disable_web_page_preview": True})
    return (True, str(result.get("message_id") or "")) if result is not None else (False, error)


def test_connection(settings: TelegramSettings) -> tuple[bool, str]:
    """Checks the token and that the bot can see the channel, without posting anything."""
    bot, error = _call(settings, "getMe", {})
    if bot is None:
        return False, error
    if not settings.chat_id:
        return False, "توکن درست است، ولی شناسه‌ی کانال وارد نشده است."
    chat, error = _call(settings, "getChat", {"chat_id": settings.chat_id})
    if chat is None:
        return False, error
    member, error = _call(settings, "getChatMember", {"chat_id": settings.chat_id, "user_id": bot.get("id")})
    if member is None or member.get("status") not in {"administrator", "creator"}:
        return False, "ربات کانال را می‌بیند ولی ادمین آن نیست؛ ربات را با اجازه‌ی ارسال پیام ادمین کنید."
    return True, f"اتصال برقرار است: ربات @{bot.get('username', '')} در کانال «{chat.get('title', '')}» ادمین است."
