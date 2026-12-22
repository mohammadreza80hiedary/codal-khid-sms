from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from ..constants import AnnouncementStatus, Channel
from ..database import get_db
from ..models import Announcement, Dispatch
from ..schemas import ApproveIn, DraftIn, PreviewIn, PublishIn, TestSmsIn
from ..serializers import announcement_out, dispatch_out
from ..services import dispatcher
from ..services.codal_client import CodalClient
from ..services.dispatcher import DispatchError
from ..services.extraction import unverified_values
from ..services.jobs import send_worker
from ..services.pipeline import prepare
from ..services.templates import render_sms
from ..settings_store import sms_settings, telegram_settings, template_settings
from ..textutils import clean_text, finalize_sms, has_url, sms_info, to_en_digits
from ..timeutils import utcnow
from .helpers import get_or_404, jalali_param, paginate

router = APIRouter(prefix="/announcements", tags=["announcements"])


def _get(db: Session, announcement_id: int) -> Announcement:
    return get_or_404(db, Announcement, announcement_id, "اطلاعیه")


def _detail(db: Session, row: Announcement) -> dict:
    db.expire_all()  # the send worker may have moved things on in its own session
    groups = dispatcher.active_groups(db)
    done = dispatcher.sent_groups(db, row.id)
    dispatches = db.scalars(select(Dispatch).where(Dispatch.announcement_id == row.id).order_by(Dispatch.id.desc()).limit(50)).all()
    return announcement_out(row, full=True) | {
        "groups": [{"batch_no": g, "status": done.get(g)} for g in groups],
        "dispatches": [dispatch_out(d) for d in dispatches],
        "telegram_text": dispatcher.telegram_text(db, row),
    }


def _warnings(db: Session, row: Announcement, text: str, audience: str) -> list[str]:
    """What the admin should look at before this text goes out."""
    templates = template_settings(db)
    allowed = f"{row.tracing_no} {row.publish_datetime} {templates.vip} {templates.shareholder}"
    warnings = []
    unknown = unverified_values(text, f"{row.title}\n{row.content_text}", allowed)
    if unknown:
        warnings.append("این عدد یا تاریخ در متن اطلاعیه پیدا نشد: " + "، ".join(unknown[:6]))
    if audience == "shareholder" and has_url(text):
        warnings.append("پیامک سهامداران نباید لینک داشته باشد؛ گوشی‌های ساده آن را باز نمی‌کنند.")
    return warnings


@router.get("")
def list_announcements(
    symbol: str | None = None,
    category: str | None = None,
    status: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    from_date: str | None = None,
    to_date: str | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    query: Select = select(Announcement)
    if symbol:
        query = query.where(Announcement.symbol == symbol)
    if category:
        query = query.where(Announcement.category == category)
    if status:
        query = query.where(Announcement.status == status)
    if q and q.strip():
        term = clean_text(q)
        filters = [Announcement.title.contains(term, autoescape=True), Announcement.company_name.contains(term, autoescape=True)]
        digits = to_en_digits(term)
        if digits.isdigit():
            filters.append(Announcement.tracing_no == int(digits))
        query = query.where(or_(*filters))
    # Jalali strings sort chronologically.
    if first := jalali_param(from_date):
        query = query.where(Announcement.publish_datetime >= first)
    if last := jalali_param(to_date):
        query = query.where(Announcement.publish_datetime <= f"{last} 23:59:59")
    rows, total = paginate(db, query, Announcement.publish_datetime.desc(), page, size)
    return {"items": [announcement_out(row) for row in rows], "total": total, "page": page, "size": size}


@router.get("/queue")
def queue(db: Session = Depends(get_db)) -> list[dict]:
    query = select(Announcement).where(Announcement.status.in_(AnnouncementStatus.QUEUE))
    return [announcement_out(row) for row in db.scalars(query.order_by(Announcement.publish_datetime.desc()).limit(200)).all()]


@router.get("/{announcement_id}")
def get_announcement(announcement_id: int, db: Session = Depends(get_db)) -> dict:
    return _detail(db, _get(db, announcement_id))


@router.patch("/{announcement_id}")
def save_draft(announcement_id: int, body: DraftIn, db: Session = Depends(get_db)) -> dict:
    row = _get(db, announcement_id)
    digits = sms_settings(db).digits
    if body.shareholder_text is not None:
        row.shareholder_text = finalize_sms(body.shareholder_text, "shareholder", digits)
    if body.vip_text is not None:
        row.vip_text = finalize_sms(body.vip_text, "vip", digits)
    row.text_edited = True
    db.commit()
    return _detail(db, row)


@router.post("/{announcement_id}/preview")
def preview(announcement_id: int, body: PreviewIn, db: Session = Depends(get_db)) -> dict:
    """The exact text that would be sent, its page count and any warnings."""
    row = _get(db, announcement_id)
    text = finalize_sms(body.text, body.audience, sms_settings(db).digits)
    return {"text": text, **sms_info(text), "warnings": _warnings(db, row, text, body.audience)}


@router.post("/{announcement_id}/render")
def render_from_template(announcement_id: int, body: PreviewIn, db: Session = Depends(get_db)) -> dict:
    """A fresh draft from the current template; nothing is saved."""
    row = _get(db, announcement_id)
    templates = template_settings(db)
    template = templates.shareholder if body.audience == "shareholder" else templates.vip
    return {"text": render_sms(template, row, body.audience, sms_settings(db).digits)}


@router.post("/{announcement_id}/approve")
def approve(announcement_id: int, body: ApproveIn, db: Session = Depends(get_db)) -> dict:
    row = _get(db, announcement_id)
    if row.status not in AnnouncementStatus.APPROVABLE:
        raise HTTPException(409, "این اطلاعیه در صف تأیید نیست یا همین الان در حال ارسال است.")
    text = finalize_sms(body.text, "shareholder", sms_settings(db).digits)
    if not body.confirmed and (row.status == AnnouncementStatus.REVIEW or _warnings(db, row, text, "shareholder")):
        raise HTTPException(409, "ابتدا متن را با اطلاعیه‌ی کدال تطبیق دهید و گزینه‌ی «تطبیق دادم» را علامت بزنید.")
    try:
        dispatches = dispatcher.create_shareholder_dispatches(db, row, text, body.groups)
    except DispatchError as exc:
        raise HTTPException(409, str(exc)) from None
    if text != row.shareholder_text:
        row.shareholder_text, row.text_edited = text, True
    first_approval = row.approved_at is None
    row.approved_at = utcnow()
    db.commit()
    telegram = telegram_settings(db)
    if first_approval and telegram.enabled and telegram.auto_publish and row.telegram_status != "sent":
        send_worker.submit(dispatcher.publish_telegram, row.id, "", True)
    return _detail(db, row) | {"created": len(dispatches), "recipients": sum(d.total for d in dispatches)}


@router.post("/{announcement_id}/reject")
def reject(announcement_id: int, db: Session = Depends(get_db)) -> dict:
    row = _get(db, announcement_id)
    if row.status not in AnnouncementStatus.APPROVABLE:
        raise HTTPException(409, "این اطلاعیه در صف تأیید نیست.")
    row.status = AnnouncementStatus.REJECTED
    db.commit()
    return _detail(db, row)


@router.post("/{announcement_id}/requeue")
def requeue(announcement_id: int, db: Session = Depends(get_db)) -> dict:
    """Bring a rejected letter back, queue a CEO-only one, or repeat a rehearsal for real."""
    row = _get(db, announcement_id)
    if row.status in (AnnouncementStatus.PENDING, AnnouncementStatus.REVIEW, AnnouncementStatus.SENDING):
        raise HTTPException(409, "این اطلاعیه همین الان در صف است.")
    if dispatcher.sent_groups(db, row.id):
        raise HTTPException(409, "این پیامک قبلاً برای سهامداران ارسال شده است.")
    row.status = AnnouncementStatus.REVIEW if row.issues else AnnouncementStatus.PENDING
    db.commit()
    return _detail(db, row)


@router.post("/{announcement_id}/publish")
def publish(announcement_id: int, body: PublishIn, db: Session = Depends(get_db)) -> dict:
    """Manual publishing of any letter to any audience."""
    row = _get(db, announcement_id)
    if body.channel == Channel.TELEGRAM:
        ok, error = dispatcher.publish_telegram(row.id, body.text)
        if not ok:
            raise HTTPException(502, error)
        return _detail(db, row)
    try:
        if body.channel == Channel.VIP:
            dispatcher.create_vip_dispatch(db, row, body.text)
        else:
            if not body.groups:
                raise DispatchError("حداقل یک گروه از سهامداران را انتخاب کنید.")
            dispatcher.create_shareholder_dispatches(db, row, body.text, body.groups, force=body.force)
    except DispatchError as exc:
        raise HTTPException(409, str(exc)) from None
    return _detail(db, row)


@router.post("/{announcement_id}/test-sms")
def test_sms(announcement_id: int, body: TestSmsIn, db: Session = Depends(get_db)) -> dict:
    row = _get(db, announcement_id)
    try:
        dispatch = dispatcher.create_test_dispatch(db, row, body.mobile, body.text)
    except DispatchError as exc:
        raise HTTPException(409, str(exc)) from None
    db.refresh(dispatch)
    return dispatch_out(dispatch)


@router.post("/{announcement_id}/reprocess")
def reprocess(announcement_id: int, db: Session = Depends(get_db)) -> dict:
    """Read the letter from Codal again and redo the extraction."""
    row = _get(db, announcement_id)
    if row.status == AnnouncementStatus.SENDING:
        raise HTTPException(409, "این اطلاعیه در حال ارسال است.")
    with CodalClient() as client:
        prepare(db, row, client)
    if row.content_status == "error":
        raise HTTPException(502, row.content_error or "متن اطلاعیه خوانده نشد.")
    return _detail(db, row)
