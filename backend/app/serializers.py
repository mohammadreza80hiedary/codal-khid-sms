"""ORM rows -> JSON for the UI, with Jalali dates already formatted."""
from __future__ import annotations

from typing import Any

from .constants import CATEGORIES
from .models import Announcement, Dispatch, MessageLog, Shareholder, Symbol, SyncRun, Vip
from .services.sms import PROVIDERS, provider_info
from .settings_store import SmsSettings, TelegramSettings
from .textutils import sms_info
from .timeutils import to_jalali


def symbol_out(row: Symbol) -> dict[str, Any]:
    return {
        "id": row.id,
        "symbol": row.symbol,
        "company_name": row.company_name,
        "is_active": row.is_active,
        "send_to_shareholders": row.send_to_shareholders,
        "send_to_vip": row.send_to_vip,
        "last_synced_at": to_jalali(row.last_synced_at),
        "last_error": row.last_error,
    }


def announcement_out(row: Announcement, full: bool = False) -> dict[str, Any]:
    data = {
        "id": row.id,
        "tracing_no": row.tracing_no,
        "symbol": row.symbol,
        "company_name": row.company_name,
        "title": row.title,
        "letter_code": row.letter_code,
        "category": row.category,
        "category_label": CATEGORIES.get(row.category, CATEGORIES["other"]),
        "publish_datetime": row.publish_datetime[:16],
        "status": row.status,
        "issues": row.issues or [],
        "key_fact": (row.extracted or {}).get("key_fact", ""),
        "subsidiary": (row.extracted or {}).get("subsidiary", ""),
        "is_correction": bool((row.extracted or {}).get("is_correction")),
        "vip_status": row.vip_status,
        "telegram_status": row.telegram_status,
        "telegram_error": row.telegram_error,
        "codal_url": row.codal_url,
        "pdf_url": row.pdf_url,
        "excel_url": row.excel_url,
        "attachment_url": row.attachment_url,
        "created_at": to_jalali(row.created_at),
    }
    if full:
        data |= {
            "extracted": row.extracted or {},
            "content_status": row.content_status,
            "content_source": row.content_source,
            "content_text": row.content_text[:20_000],
            "vip_text": row.vip_text,
            "shareholder_text": row.shareholder_text,
            "vip_sms": sms_info(row.vip_text),
            "shareholder_sms": sms_info(row.shareholder_text),
        }
    return data


def dispatch_out(row: Dispatch) -> dict[str, Any]:
    return {
        "id": row.id,
        "announcement_id": row.announcement_id,
        "title": row.announcement.title if row.announcement else "",
        "symbol": row.symbol,
        "channel": row.channel,
        "batch_no": row.batch_no,
        "text": row.text,
        "pages": row.pages,
        "uses_pattern": bool(row.pattern_code),
        "sandbox": row.provider == "sandbox",
        "provider_label": PROVIDERS[row.provider].label if row.provider in PROVIDERS else "",
        "supports_delivery": row.provider in PROVIDERS and PROVIDERS[row.provider].supports_delivery,
        "is_auto": row.is_auto,
        "total": row.total,
        "sent": row.sent,
        "failed": row.failed,
        "status": row.status,
        "error": row.error,
        "created_at": to_jalali(row.created_at),
        "finished_at": to_jalali(row.finished_at),
    }


def log_out(row: MessageLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "dispatch_id": row.dispatch_id,
        "symbol": row.symbol,
        "channel": row.channel,
        "batch_no": row.batch_no,
        "recipient_name": row.recipient_name,
        "recipient": row.recipient,
        "text": row.dispatch.text if row.dispatch else "",
        "status": row.status,
        "sandbox": row.dispatch.provider == "sandbox" if row.dispatch else False,
        "provider_message_id": row.provider_message_id,
        "error": row.error,
        "created_at": to_jalali(row.created_at),
        "sent_at": to_jalali(row.sent_at),
    }


def shareholder_out(row: Shareholder) -> dict[str, Any]:
    return {
        "id": row.id,
        "full_name": row.full_name,
        "mobile": row.mobile,
        "batch_no": row.batch_no,
        "is_active": row.is_active,
    }


def vip_out(row: Vip, symbol_ids: list[int]) -> dict[str, Any]:
    return {
        "id": row.id,
        "full_name": row.full_name,
        "role": row.role,
        "mobile": row.mobile,
        "is_active": row.is_active,
        "all_symbols": row.all_symbols,
        "symbol_ids": symbol_ids,
    }


def run_out(row: SyncRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "is_auto": row.is_auto,
        "from_date": row.from_date,
        "to_date": row.to_date,
        "status": row.status,
        "total_symbols": row.total_symbols,
        "done_symbols": row.done_symbols,
        "current_symbol": row.current_symbol,
        "found": row.found,
        "new": row.new,
        "vip_skipped_old": row.vip_skipped_old,
        "errors": row.errors or [],
        "started_at": to_jalali(row.started_at),
        "finished_at": to_jalali(row.finished_at),
    }


def _hint(secret: str) -> str:
    return f"…{secret[-4:]}" if len(secret) >= 8 else ("…" if secret else "")


def sms_settings_out(value: SmsSettings) -> dict[str, Any]:
    """Secrets never leave the server; the UI only learns whether one is saved."""
    accounts = {
        info["name"]: {**account.model_dump(exclude={"api_key"}), "api_key_hint": _hint(account.api_key)}
        for info in provider_info()
        for account in [value.account(info["name"])]
    }
    return {**value.model_dump(exclude={"accounts"}), "accounts": accounts, "providers": provider_info()}


def telegram_settings_out(value: TelegramSettings) -> dict[str, Any]:
    return {**value.model_dump(exclude={"bot_token"}), "bot_token_hint": _hint(value.bot_token)}
