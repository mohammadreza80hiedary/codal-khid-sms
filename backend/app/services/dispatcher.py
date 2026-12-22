"""Creates send jobs (Dispatch) and runs them recipient by recipient or in chunks.

Every recipient has its own MessageLog row that is committed before and after each request, so a
restart in the middle of a bulk send continues where it stopped instead of starting over.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..constants import AnnouncementStatus, Channel, DispatchStatus, LogStatus
from ..database import session_scope
from ..models import Announcement, Dispatch, MessageLog, Shareholder, Vip, VipSymbol
from ..settings_store import sms_settings, telegram_settings, template_settings
from ..textutils import finalize_sms, sms_info
from ..timeutils import utcnow
from . import telegram
from .jobs import send_worker
from .sms import Pattern, Receipt, SMSError, get_provider
from .templates import TemplateError, render_pattern_vars, render_telegram

logger = logging.getLogger(__name__)
_create_lock = threading.Lock()  # a double click must not create two dispatches
MAX_FAILED_CHUNKS = 3


class DispatchError(Exception):
    """Message is Persian and safe to show."""


# --- Creating -----------------------------------------------------------------------------------


def _new_dispatch(
    db: Session,
    announcement: Announcement | None,
    channel: str,
    text: str,
    recipients: list[tuple[str, str]],
    batch_no: int | None = None,
    is_auto: bool = False,
) -> Dispatch:
    settings = sms_settings(db)
    audience = "shareholder" if channel == Channel.SHAREHOLDER else "vip"
    text = finalize_sms(text, audience, settings.digits)
    if not text:
        raise DispatchError("متن پیامک خالی است.")
    if not recipients:
        raise DispatchError("هیچ گیرنده‌ی فعالی برای این ارسال وجود ندارد.")
    account = settings.account()
    code = account.shareholder_pattern_code if audience == "shareholder" else account.vip_pattern_code
    spec = account.shareholder_pattern_vars if audience == "shareholder" else account.vip_pattern_vars
    use_pattern = bool(code) and announcement is not None
    try:
        variables = render_pattern_vars(spec, announcement, audience, settings.digits) if use_pattern else {}
    except TemplateError as exc:
        raise DispatchError(str(exc)) from None
    dispatch = Dispatch(
        announcement_id=announcement.id if announcement else None,
        symbol=announcement.symbol if announcement else "",
        channel=channel,
        batch_no=batch_no,
        text=text,
        pages=sms_info(text)["pages"],
        pattern_code=code if use_pattern else "",
        pattern_vars=variables,
        provider="sandbox" if settings.sandbox else settings.provider,
        is_auto=is_auto,
        total=len(recipients),
    )
    db.add(dispatch)
    db.flush()
    db.add_all(
        MessageLog(
            dispatch_id=dispatch.id,
            symbol=dispatch.symbol,
            channel=channel,
            batch_no=batch_no,
            recipient_name=name,
            recipient=mobile,
        )
        for name, mobile in recipients
    )
    return dispatch


def vip_recipients(db: Session, symbol_id: int | None) -> list[tuple[str, str]]:
    followers = select(VipSymbol.vip_id).where(VipSymbol.symbol_id == symbol_id)
    query = select(Vip).where(Vip.is_active.is_(True), Vip.all_symbols.is_(True) | Vip.id.in_(followers)).order_by(Vip.id)
    return [(vip.full_name, vip.mobile) for vip in db.scalars(query).all()]


def create_vip_dispatch(db: Session, announcement: Announcement, text: str = "", is_auto: bool = False) -> Dispatch:
    recipients = vip_recipients(db, announcement.symbol_id)
    if not recipients:
        raise DispatchError("هیچ مدیر یا فرد خاص فعالی این نماد را دنبال نمی‌کند.")
    dispatch = _new_dispatch(db, announcement, Channel.VIP, text or announcement.vip_text, recipients, is_auto=is_auto)
    db.commit()
    send_worker.submit(run_dispatch, dispatch.id)
    return dispatch


def create_test_dispatch(db: Session, announcement: Announcement | None, mobile: str, text: str) -> Dispatch:
    dispatch = _new_dispatch(db, announcement, Channel.TEST, text, [("ارسال آزمایشی", mobile)])
    db.commit()
    send_worker.submit(run_dispatch, dispatch.id)
    return dispatch


def active_groups(db: Session) -> list[int]:
    query = select(Shareholder.batch_no).where(Shareholder.is_active.is_(True)).group_by(Shareholder.batch_no)
    return sorted(db.scalars(query).all())


def _current_dispatches(db: Session, announcement_id: int, sandbox: bool) -> list[Dispatch]:
    """Shareholder dispatches of the current mode: a rehearsal in test mode must not block,
    or count as, the real one."""
    query = select(Dispatch).where(Dispatch.announcement_id == announcement_id, Dispatch.channel == Channel.SHAREHOLDER)
    return [d for d in db.scalars(query).all() if (d.provider == "sandbox") == sandbox]


def sent_groups(db: Session, announcement_id: int) -> dict[int, str]:
    """{group: dispatch status} for groups already sent to, or being sent to, in the current mode."""
    current = _current_dispatches(db, announcement_id, sms_settings(db).sandbox)
    return {d.batch_no: d.status for d in current if d.status in DispatchStatus.ACTIVE or d.sent}


def create_shareholder_dispatches(
    db: Session, announcement: Announcement, text: str, groups: list[int] | None = None, force: bool = False
) -> list[Dispatch]:
    """One dispatch per group; None means every group that has not received it yet."""
    with _create_lock:
        existing = active_groups(db)
        if not existing:
            raise DispatchError("فهرست سهامداران خالی است؛ ابتدا فایل اکسل را در بخش مخاطبین وارد کنید.")
        done = {} if force else sent_groups(db, announcement.id)
        wanted = sorted(set(groups)) if groups else [g for g in existing if g not in done]
        if not wanted:
            raise DispatchError("این پیامک قبلاً برای همه‌ی گروه‌ها ارسال شده است.")
        if unknown := [g for g in wanted if g not in existing]:
            raise DispatchError(f"گروه {unknown[0]} سهامدار فعالی ندارد.")
        if repeated := [g for g in wanted if g in done]:
            raise DispatchError(f"این پیامک قبلاً برای گروه {repeated[0]} ارسال شده است.")
        dispatches = []
        for group in wanted:
            people = db.scalars(
                select(Shareholder)
                .where(Shareholder.batch_no == group, Shareholder.is_active.is_(True))
                .order_by(Shareholder.id)
            ).all()
            recipients = [(person.full_name, person.mobile) for person in people]
            dispatches.append(_new_dispatch(db, announcement, Channel.SHAREHOLDER, text, recipients, batch_no=group))
        if announcement.status not in (AnnouncementStatus.ARCHIVED, AnnouncementStatus.REJECTED):
            announcement.status = AnnouncementStatus.SENDING
        db.commit()
    for dispatch in dispatches:
        send_worker.submit(run_dispatch, dispatch.id)
    return dispatches


# --- Running ------------------------------------------------------------------------------------


def run_dispatch(dispatch_id: int) -> None:
    with session_scope() as db:
        dispatch = db.get(Dispatch, dispatch_id)
        if dispatch is None or dispatch.status != DispatchStatus.QUEUED:
            return
        dispatch.status = DispatchStatus.RUNNING
        dispatch.error = None
        db.commit()
        settings = sms_settings(db)
        try:
            provider = get_provider(settings, dispatch.provider)
        except SMSError as exc:
            _stop(db, dispatch, LogStatus.FAILED, str(exc))
            _finish(db, dispatch)
            return

        pattern = Pattern(dispatch.pattern_code, dispatch.pattern_vars) if dispatch.pattern_code else None
        single = pattern is not None or dispatch.channel != Channel.SHAREHOLDER
        failures = 0
        while rows := _next_chunk(db, dispatch, 1 if single else min(settings.chunk_size, provider.max_recipients)):
            key = rows[0].idempotency_key or ""
            mobiles = [row.recipient for row in rows]
            if single:
                result = provider.send_single(mobiles[0], dispatch.text, key, pattern)
            else:
                result = provider.send_bulk(mobiles, dispatch.text, key)
            for row in rows:
                receipt = result.receipts.get(row.recipient) or Receipt(result.message_id, LogStatus.SENT, result.error)
                row.provider_message_id = receipt.message_id or None
                row.error = receipt.error or None
                if result.ok:
                    row.status, row.sent_at = receipt.status, utcnow()
                else:
                    row.status = LogStatus.UNKNOWN if result.uncertain else LogStatus.FAILED
            _count(db, dispatch)
            db.commit()
            failures = 0 if result.ok else failures + 1
            if failures >= MAX_FAILED_CHUNKS:
                # A wrong key or empty credit fails for everyone; do not hammer the gateway.
                _stop(db, dispatch, LogStatus.FAILED, f"ارسال پس از چند خطای پیاپی متوقف شد: {result.error}")
                break
            db.refresh(dispatch)
            if dispatch.status == DispatchStatus.CANCELLED:
                break
            if provider.name != "sandbox":
                time.sleep(0.2 if single else settings.chunk_delay)
        _finish(db, dispatch)


def _next_chunk(db: Session, dispatch: Dispatch, size: int) -> list[MessageLog]:
    """Rows of an interrupted request first (same key, same recipients), then queued ones."""
    if dispatch.status != DispatchStatus.RUNNING:
        return []
    mine = select(MessageLog).where(MessageLog.dispatch_id == dispatch.id).order_by(MessageLog.id)
    interrupted = db.scalars(mine.where(MessageLog.status == LogStatus.SENDING).limit(1)).first()
    if interrupted:
        return list(
            db.scalars(
                mine.where(
                    MessageLog.status == LogStatus.SENDING, MessageLog.idempotency_key == interrupted.idempotency_key
                )
            ).all()
        )
    rows = list(db.scalars(mine.where(MessageLog.status == LogStatus.QUEUED).limit(size)).all())
    key = uuid.uuid4().hex
    for row in rows:
        row.status, row.idempotency_key = LogStatus.SENDING, key
    db.commit()
    return rows


def _stop(db: Session, dispatch: Dispatch, status: str, reason: str) -> None:
    """Give every recipient that has not been tried yet a final status."""
    db.execute(
        update(MessageLog)
        .where(MessageLog.dispatch_id == dispatch.id, MessageLog.status == LogStatus.QUEUED)
        .values(status=status, error=reason)
    )
    dispatch.error = reason
    db.commit()


def _count(db: Session, dispatch: Dispatch) -> None:
    db.flush()
    query = select(MessageLog.status, func.count(MessageLog.id)).where(MessageLog.dispatch_id == dispatch.id)
    counts = {status: count for status, count in db.execute(query.group_by(MessageLog.status)).all()}
    dispatch.sent = sum(counts.get(status, 0) for status in LogStatus.OK)
    dispatch.failed = sum(counts.get(s, 0) for s in (LogStatus.FAILED, LogStatus.BLACKLIST, LogStatus.UNKNOWN))


def _finish(db: Session, dispatch: Dispatch) -> None:
    _count(db, dispatch)
    if dispatch.status != DispatchStatus.CANCELLED:
        if dispatch.failed == 0:
            dispatch.status = DispatchStatus.DONE
        else:
            dispatch.status = DispatchStatus.PARTIAL if dispatch.sent else DispatchStatus.FAILED
        if dispatch.failed and not dispatch.error:
            query = select(MessageLog.error).where(MessageLog.dispatch_id == dispatch.id, MessageLog.error.is_not(None))
            dispatch.error = db.scalars(query.limit(1)).first()
    dispatch.finished_at = utcnow()
    db.commit()
    if dispatch.channel == Channel.SHAREHOLDER and dispatch.announcement_id:
        update_announcement_status(db, dispatch.announcement_id)


def update_announcement_status(db: Session, announcement_id: int) -> None:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None or announcement.status in (AnnouncementStatus.ARCHIVED, AnnouncementStatus.REJECTED):
        return
    latest = db.scalars(
        select(Dispatch)
        .where(Dispatch.announcement_id == announcement_id, Dispatch.channel == Channel.SHAREHOLDER)
        .order_by(Dispatch.id.desc())
        .limit(1)
    ).first()
    if latest is None:
        return
    current = _current_dispatches(db, announcement_id, latest.provider == "sandbox")
    reached = {d.batch_no for d in current if d.sent}
    if any(d.status in DispatchStatus.ACTIVE for d in current):
        announcement.status = AnnouncementStatus.SENDING
    elif not reached:
        announcement.status = AnnouncementStatus.REVIEW if announcement.issues else AnnouncementStatus.PENDING
    elif set(active_groups(db)) <= reached:
        announcement.status = AnnouncementStatus.SENT
    else:
        announcement.status = AnnouncementStatus.PARTIAL
    db.commit()


# --- Follow-up ----------------------------------------------------------------------------------


def retry_dispatch(db: Session, dispatch: Dispatch, include_unknown: bool = False) -> int:
    """Queue the failed recipients again. Returns how many."""
    if dispatch.channel == Channel.TELEGRAM or dispatch.status in DispatchStatus.ACTIVE:
        raise DispatchError("این ارسال الان قابل تکرار نیست.")
    try:
        idempotent = get_provider(sms_settings(db), dispatch.provider).idempotent
    except SMSError as exc:
        raise DispatchError(str(exc)) from None
    mine = select(MessageLog).where(MessageLog.dispatch_id == dispatch.id)
    rows = db.scalars(mine.where(MessageLog.status.in_([LogStatus.FAILED, LogStatus.CANCELLED]))).all()
    for row in rows:
        row.status, row.idempotency_key, row.error = LogStatus.QUEUED, None, None
    unknown = db.scalars(mine.where(MessageLog.status == LogStatus.UNKNOWN)).all()
    if idempotent:  # repeating the very same request cannot send twice
        for row in unknown:
            row.status, row.error = LogStatus.SENDING, None
    elif include_unknown:  # the admin accepts that some people may get it twice
        for row in unknown:
            row.status, row.idempotency_key, row.error = LogStatus.QUEUED, None, None
    else:
        unknown = []
    count = len(rows) + len(unknown)
    if not count:
        raise DispatchError("پیامک ناموفقی برای ارسال دوباره وجود ندارد.")
    dispatch.status, dispatch.error, dispatch.finished_at = DispatchStatus.QUEUED, None, None
    db.commit()
    send_worker.submit(run_dispatch, dispatch.id)
    return count


def cancel_dispatch(db: Session, dispatch: Dispatch) -> None:
    if dispatch.status not in DispatchStatus.ACTIVE:
        raise DispatchError("این ارسال تمام شده است و دیگر قابل توقف نیست.")
    dispatch.status = DispatchStatus.CANCELLED
    dispatch.finished_at = utcnow()
    _stop(db, dispatch, LogStatus.CANCELLED, "ارسال به درخواست مدیر متوقف شد.")
    _count(db, dispatch)
    db.commit()
    if dispatch.announcement_id and dispatch.channel == Channel.SHAREHOLDER:
        update_announcement_status(db, dispatch.announcement_id)


def refresh_delivery(db: Session, dispatch: Dispatch) -> int:
    """Ask the gateway what became of each message. Returns the number of updated rows."""
    if dispatch.provider == "sandbox" or dispatch.channel == Channel.TELEGRAM:
        raise DispatchError("برای این ارسال گزارش تحویل وجود ندارد.")
    rows = db.scalars(
        select(MessageLog).where(MessageLog.dispatch_id == dispatch.id, MessageLog.provider_message_id.is_not(None))
    ).all()
    try:
        provider = get_provider(sms_settings(db), dispatch.provider)
        if not provider.supports_delivery:
            raise SMSError(f"گزارش تحویل «{provider.label}» از داخل برنامه خوانده نمی‌شود؛ آن را در خود پنل ببینید.")
        statuses = provider.delivery({row.recipient: row.provider_message_id or "" for row in rows})
    except SMSError as exc:
        raise DispatchError(str(exc)) from None
    updated = 0
    for row in rows:
        status = statuses.get(row.recipient)
        if status and status != row.status:
            row.status = status
            updated += 1
    _count(db, dispatch)
    db.commit()
    return updated


def resume_interrupted() -> None:
    """Called at startup: continue what a restart cut off."""
    with session_scope() as db:
        dispatches = db.scalars(select(Dispatch).where(Dispatch.status.in_(DispatchStatus.ACTIVE)).order_by(Dispatch.id)).all()
        for dispatch in dispatches:
            try:
                idempotent = get_provider(sms_settings(db), dispatch.provider).idempotent
            except SMSError:
                idempotent = False
            if not idempotent:
                db.execute(
                    update(MessageLog)
                    .where(MessageLog.dispatch_id == dispatch.id, MessageLog.status == LogStatus.SENDING)
                    .values(status=LogStatus.UNKNOWN, error="برنامه هنگام ارسال از نو راه‌اندازی شد؛ گزارش پنل پیامک را ببینید.")
                )
            dispatch.status = DispatchStatus.QUEUED
        db.commit()
        ids = [dispatch.id for dispatch in dispatches]
    for dispatch_id in ids:
        send_worker.submit(run_dispatch, dispatch_id)


# --- Telegram -----------------------------------------------------------------------------------


def telegram_text(db: Session, announcement: Announcement) -> str:
    return render_telegram(template_settings(db).telegram, announcement)


def publish_telegram(announcement_id: int, text: str = "", is_auto: bool = False) -> tuple[bool, str]:
    """Publish one announcement and log it. Returns (ok, error)."""
    with session_scope() as db:
        announcement = db.get(Announcement, announcement_id)
        if announcement is None:
            return False, "اطلاعیه پیدا نشد."
        settings = telegram_settings(db)
        text = text.strip() or telegram_text(db, announcement)
        ok, detail = telegram.publish(settings, text)
        now = utcnow()
        dispatch = Dispatch(
            announcement_id=announcement.id,
            symbol=announcement.symbol,
            channel=Channel.TELEGRAM,
            text=text,
            pages=0,
            provider="telegram",
            is_auto=is_auto,
            total=1,
            sent=int(ok),
            failed=int(not ok),
            status=DispatchStatus.DONE if ok else DispatchStatus.FAILED,
            error=None if ok else detail,
            finished_at=now,
        )
        db.add(dispatch)
        db.flush()
        db.add(
            MessageLog(
                dispatch_id=dispatch.id,
                symbol=announcement.symbol,
                channel=Channel.TELEGRAM,
                recipient_name="کانال تلگرام",
                recipient=settings.chat_id or "-",
                status=LogStatus.SENT if ok else LogStatus.FAILED,
                provider_message_id=detail if ok else None,
                error=None if ok else detail,
                sent_at=now if ok else None,
            )
        )
        announcement.telegram_status = "sent" if ok else "failed"
        announcement.telegram_error = None if ok else detail
        db.commit()
        return ok, "" if ok else detail
