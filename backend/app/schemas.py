"""Request bodies. Validation messages are Persian because the UI shows them as they are."""
from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, model_validator

from .constants import SmsProviderName
from .services.templates import parse_pattern_vars, validate_template
from .textutils import clean_text, normalize_mobile
from .timeutils import normalize_jalali


def _mobile(value: str) -> str:
    mobile = normalize_mobile(value)
    if mobile is None:
        raise ValueError("شماره موبایل معتبر نیست؛ نمونه‌ی درست: 09121234567")
    return mobile


def _required(value: str) -> str:
    value = clean_text(value)
    if not value:
        raise ValueError("این فیلد نمی‌تواند خالی باشد.")
    return value


def _jalali(value: str | None) -> str | None:
    if not value:
        return None
    day = normalize_jalali(value)
    if day is None:
        raise ValueError("تاریخ شمسی معتبر نیست؛ نمونه‌ی درست: 1405/09/25")
    return day


def _template(value: str) -> str:
    validate_template(value)
    return value


def _pattern_vars(value: str) -> str:
    parse_pattern_vars(value)
    return value


def _http_url(value: str) -> str:
    value = clean_text(value).rstrip("/")
    if not value:
        return ""
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("نشانی واسط تلگرام باید با http:// یا https:// شروع شود.")
    return value


def _proxy_url(value: str) -> str:
    value = clean_text(value)
    if not value:
        return ""
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https", "socks5", "socks5h"} or not parts.netloc:
        raise ValueError("نشانی پروکسی باید با http://، https://، socks5:// یا socks5h:// شروع شود.")
    return value


Mobile = Annotated[str, AfterValidator(_mobile)]
Required = Annotated[str, AfterValidator(_required)]
Clean = Annotated[str, AfterValidator(clean_text)]
JalaliDate = Annotated[str | None, AfterValidator(_jalali)]
Template = Annotated[str, AfterValidator(_template)]
PatternVars = Annotated[str, AfterValidator(_pattern_vars)]
HttpUrlOpt = Annotated[str, AfterValidator(_http_url)]
ProxyUrlOpt = Annotated[str, AfterValidator(_proxy_url)]
SmsText = Annotated[str, Field(max_length=2000)]


class LoginIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=200)


class SymbolIn(BaseModel):
    symbol: Required
    company_name: Clean = ""
    is_active: bool = True
    send_to_shareholders: bool = False
    send_to_vip: bool = True


class SyncIn(BaseModel):
    symbol_id: int | None = None
    from_date: JalaliDate = None
    to_date: JalaliDate = None

    @model_validator(mode="after")
    def _ordered(self) -> "SyncIn":
        if self.from_date and self.to_date and self.from_date > self.to_date:
            raise ValueError("«از تاریخ» باید قبل از «تا تاریخ» باشد.")
        return self


class DraftIn(BaseModel):
    shareholder_text: SmsText | None = None
    vip_text: SmsText | None = None


class PreviewIn(BaseModel):
    text: SmsText
    audience: Literal["vip", "shareholder"] = "shareholder"


class ApproveIn(BaseModel):
    text: SmsText
    groups: list[int] | None = None  # None: every group that has not received it yet
    confirmed: bool = False  # the admin compared the text with the letter


class PublishIn(BaseModel):
    channel: Literal["vip", "shareholder", "telegram"]
    text: Annotated[str, Field(max_length=4000)]
    groups: list[int] | None = None
    force: bool = False


class TestSmsIn(BaseModel):
    mobile: Mobile
    text: SmsText


class ShareholderIn(BaseModel):
    full_name: Clean = ""
    mobile: Mobile
    batch_no: int | None = Field(default=None, ge=1, le=100_000)
    is_active: bool = True


class RegroupIn(BaseModel):
    count: int | None = Field(default=None, ge=1, le=200)
    size: int | None = Field(default=None, ge=1, le=100_000)

    @model_validator(mode="after")
    def _one_of(self) -> "RegroupIn":
        if (self.count is None) == (self.size is None):
            raise ValueError("یا تعداد گروه‌ها را وارد کنید یا اندازه‌ی هر گروه را.")
        return self


class VipIn(BaseModel):
    full_name: Required
    role: Clean = ""
    mobile: Mobile
    is_active: bool = True
    all_symbols: bool = True
    symbol_ids: list[int] = []

    @model_validator(mode="after")
    def _follows_something(self) -> "VipIn":
        if not self.all_symbols and not self.symbol_ids:
            raise ValueError("حداقل یک نماد انتخاب کنید یا «همه نمادها» را روشن کنید.")
        return self


class SmsSettingsIn(BaseModel):
    sandbox: bool
    provider: SmsProviderName
    username: Clean = ""
    api_key: str | None = None  # None keeps the saved key
    sender: Clean = ""
    digits: Literal["fa", "en"] = "fa"
    vip_pattern_code: Clean = ""
    vip_pattern_vars: PatternVars = ""
    shareholder_pattern_code: Clean = ""
    shareholder_pattern_vars: PatternVars = ""
    chunk_size: int = Field(default=100, ge=1, le=1000)
    chunk_delay: float = Field(default=1, ge=0, le=60)


class TelegramSettingsIn(BaseModel):
    enabled: bool
    bot_token: str | None = None  # None keeps the saved token
    chat_id: Clean = ""
    auto_publish: bool = False
    api_base: HttpUrlOpt = ""
    proxy: ProxyUrlOpt = ""


class TemplateSettingsIn(BaseModel):
    vip: Template
    shareholder: Template
    telegram: Template


class TemplatePreviewIn(BaseModel):
    template: Annotated[str, Field(max_length=4000)]
    audience: Literal["vip", "shareholder", "telegram"]
