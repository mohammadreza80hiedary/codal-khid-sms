from __future__ import annotations

from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Announcement
from ..schemas import SmsSettingsIn, TelegramSettingsIn, TemplatePreviewIn, TemplateSettingsIn, TestSmsIn
from ..serializers import dispatch_out, sms_settings_out, telegram_settings_out
from ..services import telegram
from ..services.dispatcher import DispatchError, create_test_dispatch
from ..services.scheduler import auto_sync
from ..services.sms import SMSError, get_provider
from ..services.templates import PLACEHOLDERS, TemplateError, render_sms, render_telegram, validate_template
from ..settings_store import (
    DEFAULT_SHAREHOLDER_TEMPLATE,
    DEFAULT_TELEGRAM_TEMPLATE,
    DEFAULT_VIP_TEMPLATE,
    GeneralSettings,
    SchedulerSettings,
    SmsAccount,
    SmsSettings,
    TelegramSettings,
    TemplateSettings,
    general_settings,
    save_section,
    scheduler_settings,
    sms_settings,
    telegram_settings,
    template_settings,
)
from ..textutils import sms_info

router = APIRouter(prefix="/settings", tags=["settings"])

# Shown in the template editor until a real announcement exists.
_EXAMPLE = SimpleNamespace(
    symbol="وثخوز",
    company_name="سرمایه گذاری توسعه خوزستان",
    category="assembly",
    title="آگهی دعوت به مجمع عمومی عادی سالیانه دوره ۱۲ ماهه منتهی به ۱۴۰۴/۱۲/۲۹",
    publish_datetime="1405/04/10 14:30:00",
    tracing_no=1234567,
    codal_url="https://www.codal.ir/Reports/Decision.aspx?LetterSerial=ABCDEFGHIJKLMNOPQRSTUV%3D%3D",
    extracted={
        "event": "دعوت به مجمع عمومی عادی سالیانه",
        "event_date": "1405/04/25",
        "event_time_location": "ساعت 10:00، اهواز، سالن اجتماعات شرکت",
        "key_fact": "",
    },
)


@router.get("")
def get_settings(db: Session = Depends(get_db)) -> dict:
    return {
        "sms": sms_settings_out(sms_settings(db)),
        "telegram": telegram_settings_out(telegram_settings(db)),
        "scheduler": scheduler_settings(db).model_dump(),
        "templates": template_settings(db).model_dump(),
        "general": general_settings(db).model_dump(),
        "placeholders": PLACEHOLDERS,
        "default_templates": {
            "vip": DEFAULT_VIP_TEMPLATE,
            "shareholder": DEFAULT_SHAREHOLDER_TEMPLATE,
            "telegram": DEFAULT_TELEGRAM_TEMPLATE,
        },
    }


@router.put("/sms")
def put_sms(body: SmsSettingsIn, db: Session = Depends(get_db)) -> dict:
    current = sms_settings(db)
    data = body.model_dump()
    account = SmsAccount(**{name: data.pop(name) or "" for name in SmsAccount.model_fields})
    if body.api_key is None:
        account.api_key = current.account(body.provider).api_key
    account.api_key = account.api_key.strip()
    updated = SmsSettings(**data, accounts={**current.accounts, body.provider: account})
    if not updated.sandbox:
        try:
            get_provider(updated)
        except SMSError as exc:
            raise HTTPException(422, f"حالت تست خاموش نشد: {exc}") from None
    save_section(db, "sms", updated)
    return sms_settings_out(updated)


@router.put("/telegram")
def put_telegram(body: TelegramSettingsIn, db: Session = Depends(get_db)) -> dict:
    current = telegram_settings(db)
    data = body.model_dump()
    data["bot_token"] = current.bot_token if body.bot_token is None else body.bot_token.strip()
    updated = TelegramSettings(**data)
    if updated.enabled and not (updated.bot_token and updated.chat_id):
        raise HTTPException(422, "برای روشن کردن تلگرام، توکن ربات و شناسه‌ی کانال را وارد کنید.")
    save_section(db, "telegram", updated)
    return telegram_settings_out(updated)


@router.put("/scheduler")
def put_scheduler(body: SchedulerSettings, db: Session = Depends(get_db)) -> dict:
    save_section(db, "scheduler", body)
    auto_sync.apply(body)
    return body.model_dump()


@router.put("/templates")
def put_templates(body: TemplateSettingsIn, db: Session = Depends(get_db)) -> dict:
    updated = TemplateSettings(**body.model_dump())
    save_section(db, "templates", updated)
    return updated.model_dump()


@router.put("/general")
def put_general(body: GeneralSettings, db: Session = Depends(get_db)) -> dict:
    save_section(db, "general", body)
    return body.model_dump()


@router.post("/template-preview")
def template_preview(body: TemplatePreviewIn, db: Session = Depends(get_db)) -> dict:
    """Renders a template that is being edited with the latest announcement."""
    try:
        validate_template(body.template)
    except TemplateError as exc:
        return {"text": "", "error": str(exc), **sms_info("")}
    example = db.scalars(select(Announcement).order_by(Announcement.publish_datetime.desc()).limit(1)).first() or _EXAMPLE
    if body.audience == "telegram":
        text = render_telegram(body.template, example)
    else:
        text = render_sms(body.template, example, body.audience, sms_settings(db).digits)
    return {"text": text, "error": "", **sms_info(text)}


@router.post("/sms/test-connection")
def sms_connection(db: Session = Depends(get_db)) -> dict:
    """Reads the account credit; sends nothing."""
    settings = sms_settings(db)
    try:
        # Even in test mode the saved credentials are what the admin wants to check.
        name = settings.provider if settings.account().api_key else "sandbox"
        return {"ok": True, "message": f"اتصال برقرار است. موجودی: {get_provider(settings, name).balance()}"}
    except SMSError as exc:
        return {"ok": False, "message": str(exc)}


@router.post("/sms/test-send")
def sms_test_send(body: TestSmsIn, db: Session = Depends(get_db)) -> dict:
    try:
        dispatch = create_test_dispatch(db, None, body.mobile, body.text)
    except DispatchError as exc:
        raise HTTPException(409, str(exc)) from None
    db.refresh(dispatch)
    return dispatch_out(dispatch)


@router.post("/telegram/test")
def telegram_test(db: Session = Depends(get_db)) -> dict:
    ok, message = telegram.test_connection(telegram_settings(db))
    return {"ok": ok, "message": message}
