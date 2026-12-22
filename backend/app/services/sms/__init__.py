"""SMS gateways. `get_provider` picks one from the saved settings; a new gateway only needs a class
here and its name in constants.SmsProviderName."""
from __future__ import annotations

from typing import Any

from ...settings_store import SmsSettings
from .base import HTTPProvider, Pattern, Receipt, SendResult, SMSError, SMSProvider
from .farazsms import FarazSMS
from .ippanel import IPPanel
from .kavenegar import Kavenegar
from .melipayamak import MeliPayamak
from .sandbox import SandboxSMS
from .smsir import SMSIr

__all__ = ["PROVIDERS", "Pattern", "Receipt", "SMSError", "SMSProvider", "SendResult", "get_provider", "provider_info"]

PROVIDERS: dict[str, type[HTTPProvider]] = {cls.name: cls for cls in (FarazSMS, IPPanel, Kavenegar, SMSIr, MeliPayamak)}


def get_provider(settings: SmsSettings, name: str | None = None) -> SMSProvider:
    """`name` pins the gateway a dispatch was created with, so a later settings change cannot
    turn a test dispatch into a real one."""
    name = name or ("sandbox" if settings.sandbox else settings.provider)
    if name == "sandbox":
        return SandboxSMS()
    cls, account = PROVIDERS[name], settings.account(name)
    if not account.api_key or not account.sender or (cls.needs_username and not account.username):
        raise SMSError(f"اطلاعات اتصال «{cls.label}» در تنظیمات کامل نیست.")
    options: dict[str, Any] = {}
    if cls is FarazSMS:
        options["digits"] = settings.digits
    if cls.needs_username:
        options["username"] = account.username
    return cls(account.api_key, account.sender, **options)


def provider_info() -> list[dict[str, Any]]:
    """What the settings page needs to draw the form of each gateway."""
    return [
        {
            "name": cls.name,
            "label": cls.label,
            "key_label": cls.key_label,
            "needs_username": cls.needs_username,
            "help": cls.help,
            "pattern_help": cls.pattern_help,
        }
        for cls in PROVIDERS.values()
    ]
