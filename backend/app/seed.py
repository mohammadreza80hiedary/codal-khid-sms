"""First-run data."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import config
from .models import AppSetting, Symbol
from .services.sms import PROVIDERS
from .settings_store import SmsAccount, SmsSettings, TelegramSettings, save_section


def seed(db: Session) -> None:
    # The marker keeps a symbol the admin deleted from coming back after a restart.
    if db.get(AppSetting, "seeded") is None:
        if db.scalar(select(Symbol.id).limit(1)) is None:
            db.add(
                Symbol(
                    symbol="وثخوز",
                    company_name="سرمایه گذاری توسعه خوزستان",
                    send_to_shareholders=True,
                    send_to_vip=True,
                )
            )
        db.add(AppSetting(key="seeded", value={"value": True}))
        db.commit()
    # Environment values only fill settings that were never saved; the UI wins afterwards.
    if db.get(AppSetting, "sms") is None and config.initial_sms_api_key:
        provider = config.initial_sms_provider if config.initial_sms_provider in PROVIDERS else "farazsms"
        account = SmsAccount(
            username=config.initial_sms_username, api_key=config.initial_sms_api_key, sender=config.initial_sms_sender
        )
        save_section(db, "sms", SmsSettings(provider=provider, accounts={provider: account}))
    if db.get(AppSetting, "telegram") is None and config.initial_telegram_token:
        save_section(db, "telegram", TelegramSettings(bot_token=config.initial_telegram_token, chat_id=config.initial_telegram_chat_id))
