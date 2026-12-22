"""Settings the admin edits in the UI. Each section is one JSON row in app_settings."""
from __future__ import annotations

from typing import Literal, TypeVar

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .config import config
from .constants import SmsProviderName
from .models import AppSetting
from .timeutils import utcnow

DEFAULT_VIP_TEMPLATE = """{نماد} | {دسته}
{عنوان}
{نکته}
تاریخ: {تاریخ_رویداد}
{زمان_و_مکان}
انتشار: {تاریخ_انتشار}
رهگیری: {کد_رهگیری}
{لینک}"""

DEFAULT_SHAREHOLDER_TEMPLATE = """سهامدار گرامی {شرکت} ({نماد})
{رویداد}
{مبلغ}
تاریخ: {تاریخ_رویداد}
{زمان_و_مکان}
کد رهگیری: {کد_رهگیری}"""

DEFAULT_TELEGRAM_TEMPLATE = """📢 #{نماد} | {دسته}
{شرکت}

{عنوان}
{نکته}
📅 تاریخ: {تاریخ_رویداد}
📍 {زمان_و_مکان}

🕒 انتشار در کدال: {تاریخ_انتشار}
🔖 کد رهگیری: {کد_رهگیری}
🔗 {لینک}"""

DEFAULT_PATTERN_VARS = """symbol={نماد}
event={رویداد}
date={تاریخ_رویداد}
code={کد_رهگیری}"""


class SmsAccount(BaseModel):
    """Everything that belongs to one gateway."""

    username: str = ""
    api_key: str = ""
    sender: str = ""
    vip_pattern_code: str = ""
    vip_pattern_vars: str = DEFAULT_PATTERN_VARS
    shareholder_pattern_code: str = ""
    shareholder_pattern_vars: str = DEFAULT_PATTERN_VARS


class SmsSettings(BaseModel):
    sandbox: bool = True
    provider: SmsProviderName = "farazsms"
    # Kept per gateway, so switching back and forth loses nothing.
    accounts: dict[str, SmsAccount] = {}
    digits: Literal["fa", "en"] = "fa"
    chunk_size: int = Field(default=100, ge=1, le=1000)
    chunk_delay: float = Field(default=1, ge=0, le=60)

    def account(self, name: str | None = None) -> SmsAccount:
        return self.accounts.get(name or self.provider) or SmsAccount()


class TelegramSettings(BaseModel):
    enabled: bool = False
    bot_token: str = ""
    chat_id: str = ""
    auto_publish: bool = False
    api_base: str = config.telegram_api_base
    proxy: str = config.telegram_proxy


class SchedulerSettings(BaseModel):
    enabled: bool = False
    interval_minutes: int = Field(default=10, ge=5, le=1440)


class TemplateSettings(BaseModel):
    vip: str = DEFAULT_VIP_TEMPLATE
    shareholder: str = DEFAULT_SHAREHOLDER_TEMPLATE
    telegram: str = DEFAULT_TELEGRAM_TEMPLATE


class GeneralSettings(BaseModel):
    batch_count: int = Field(default=4, ge=1, le=200)
    vip_max_age_hours: int = Field(default=72, ge=0, le=24 * 365)  # 0 = no limit
    lookback_days: int = Field(default=7, ge=1, le=90)


SECTIONS: dict[str, type[BaseModel]] = {
    "sms": SmsSettings,
    "telegram": TelegramSettings,
    "scheduler": SchedulerSettings,
    "templates": TemplateSettings,
    "general": GeneralSettings,
}

T = TypeVar("T", bound=BaseModel)


def _load(db: Session, key: str, model: type[T]) -> T:
    row = db.get(AppSetting, key)
    return model(**row.value) if row else model()


def save_section(db: Session, key: str, value: BaseModel) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value.model_dump(), updated_at=utcnow()))
    else:
        row.value = value.model_dump()
        row.updated_at = utcnow()
    db.commit()


def sms_settings(db: Session) -> SmsSettings:
    return _load(db, "sms", SmsSettings)


def telegram_settings(db: Session) -> TelegramSettings:
    return _load(db, "telegram", TelegramSettings)


def scheduler_settings(db: Session) -> SchedulerSettings:
    return _load(db, "scheduler", SchedulerSettings)


def template_settings(db: Session) -> TemplateSettings:
    return _load(db, "templates", TemplateSettings)


def general_settings(db: Session) -> GeneralSettings:
    return _load(db, "general", GeneralSettings)
