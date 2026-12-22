# 02_backend.md

## FILE: codal-sms-hub/backend/app/__init__.py

```python
"""Codal SMS Hub backend."""
```

---

## FILE: codal-sms-hub/backend/app/api/__init__.py

```python

```

---

## FILE: codal-sms-hub/backend/app/api/announcements.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/api/audiences.py

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Shareholder, Symbol, Vip, VipSymbol
from ..schemas import RegroupIn, ShareholderIn, VipIn
from ..serializers import shareholder_out, vip_out
from ..services import shareholder_import
from ..settings_store import general_settings, save_section
from ..textutils import clean_text, to_en_digits
from .helpers import get_or_404, paginate

router = APIRouter(tags=["audiences"])
MAX_UPLOAD = 15 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# --- Shareholders -------------------------------------------------------------------------------


@router.get("/shareholders")
def list_shareholders(
    q: str | None = Query(default=None, max_length=100),
    batch_no: int | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Shareholder)
    if batch_no:
        query = query.where(Shareholder.batch_no == batch_no)
    if q and q.strip():
        term = clean_text(q)
        query = query.where(
            or_(Shareholder.full_name.contains(term, autoescape=True), Shareholder.mobile.contains(to_en_digits(term), autoescape=True))
        )
    rows, total = paginate(db, query, Shareholder.id, page, size)
    return {"items": [shareholder_out(row) for row in rows], "total": total, "page": page, "size": size}


@router.get("/shareholders/groups")
def groups(db: Session = Depends(get_db)) -> dict:
    count = func.count(Shareholder.id)
    everyone = dict(db.execute(select(Shareholder.batch_no, count).group_by(Shareholder.batch_no)).all())
    active = dict(
        db.execute(select(Shareholder.batch_no, count).where(Shareholder.is_active.is_(True)).group_by(Shareholder.batch_no)).all()
    )
    return {
        "batch_count": general_settings(db).batch_count,
        "total": sum(everyone.values()),
        "active": sum(active.values()),
        "groups": [{"batch_no": g, "total": everyone[g], "active": active.get(g, 0)} for g in sorted(everyone)],
    }


@router.get("/shareholders/sample")
def sample() -> Response:
    return Response(
        shareholder_import.sample_workbook(),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="sample_shareholders.xlsx"'},
    )


@router.post("/shareholders/import")
def import_shareholders(file: UploadFile = File(...), replace: bool = Form(False), db: Session = Depends(get_db)) -> dict:
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "حجم فایل بیش از ۱۵ مگابایت است.")
    try:
        report = shareholder_import.import_file(db, file.filename or "", data, general_settings(db).batch_count, replace)
    except shareholder_import.ImportFileError as exc:
        raise HTTPException(422, str(exc)) from None
    return vars(report)


@router.post("/shareholders/regroup")
def regroup(body: RegroupIn, db: Session = Depends(get_db)) -> dict:
    count = shareholder_import.regroup(db, body.count, body.size)
    settings = general_settings(db)
    settings.batch_count = min(max(body.count or count, 1), 200)
    save_section(db, "general", settings)
    return groups(db)


@router.post("/shareholders", status_code=status.HTTP_201_CREATED)
def add_shareholder(body: ShareholderIn, db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(Shareholder.id).where(Shareholder.mobile == body.mobile)) is not None:
        raise HTTPException(409, "این شماره موبایل قبلاً در فهرست سهامداران ثبت شده است.")
    batch_no = body.batch_no or shareholder_import.smallest_group(db, general_settings(db).batch_count)
    row = Shareholder(full_name=body.full_name, mobile=body.mobile, batch_no=batch_no, is_active=body.is_active)
    db.add(row)
    db.commit()
    return shareholder_out(row)


@router.put("/shareholders/{shareholder_id}")
def update_shareholder(shareholder_id: int, body: ShareholderIn, db: Session = Depends(get_db)) -> dict:
    row = get_or_404(db, Shareholder, shareholder_id, "سهامدار")
    clash = db.scalar(select(Shareholder.id).where(Shareholder.mobile == body.mobile, Shareholder.id != row.id))
    if clash is not None:
        raise HTTPException(409, "این شماره موبایل قبلاً در فهرست سهامداران ثبت شده است.")
    row.full_name, row.mobile, row.is_active = body.full_name, body.mobile, body.is_active
    row.batch_no = body.batch_no or row.batch_no
    db.commit()
    return shareholder_out(row)


@router.delete("/shareholders/{shareholder_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def delete_shareholder(shareholder_id: int, db: Session = Depends(get_db)) -> None:
    db.delete(get_or_404(db, Shareholder, shareholder_id, "سهامدار"))
    db.commit()


# --- VIPs ---------------------------------------------------------------------------------------


def _followed(db: Session) -> dict[int, list[int]]:
    followed: dict[int, list[int]] = {}
    for link in db.scalars(select(VipSymbol)).all():
        followed.setdefault(link.vip_id, []).append(link.symbol_id)
    return followed


def _save_vip(db: Session, row: Vip, body: VipIn) -> dict:
    clash = db.scalars(select(Vip).where(Vip.mobile == body.mobile)).first()
    if clash is not None and clash.id != row.id:
        raise HTTPException(409, f"این شماره موبایل قبلاً برای «{clash.full_name}» ثبت شده است.")
    for name in ("full_name", "role", "mobile", "is_active", "all_symbols"):
        setattr(row, name, getattr(body, name))
    db.add(row)
    db.flush()
    db.execute(delete(VipSymbol).where(VipSymbol.vip_id == row.id))
    known = set(db.scalars(select(Symbol.id)).all())
    symbol_ids = [] if body.all_symbols else sorted(known & set(body.symbol_ids))
    db.add_all([VipSymbol(vip_id=row.id, symbol_id=symbol_id) for symbol_id in symbol_ids])
    db.commit()
    return vip_out(row, symbol_ids)


@router.get("/vips")
def list_vips(db: Session = Depends(get_db)) -> list[dict]:
    followed = _followed(db)
    return [vip_out(row, followed.get(row.id, [])) for row in db.scalars(select(Vip).order_by(Vip.id)).all()]


@router.post("/vips", status_code=status.HTTP_201_CREATED)
def create_vip(body: VipIn, db: Session = Depends(get_db)) -> dict:
    return _save_vip(db, Vip(), body)


@router.put("/vips/{vip_id}")
def update_vip(vip_id: int, body: VipIn, db: Session = Depends(get_db)) -> dict:
    return _save_vip(db, get_or_404(db, Vip, vip_id, "فرد"), body)


@router.delete("/vips/{vip_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def delete_vip(vip_id: int, db: Session = Depends(get_db)) -> None:
    row = get_or_404(db, Vip, vip_id, "فرد")
    db.execute(delete(VipSymbol).where(VipSymbol.vip_id == row.id))
    db.delete(row)
    db.commit()
```

---

## FILE: codal-sms-hub/backend/app/api/auth.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/api/codal.py

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Symbol, SyncRun
from ..schemas import SyncIn
from ..serializers import run_out
from ..services.codal_client import CodalClient, CodalError
from ..services.pipeline import SyncBusy, start_sync
from ..timeutils import jalali_today
from .helpers import get_or_404

router = APIRouter(prefix="/codal", tags=["codal"])


@router.post("/sync", status_code=status.HTTP_202_ACCEPTED)
def sync(body: SyncIn, db: Session = Depends(get_db)) -> dict:
    """Starts a check in the background; poll /codal/runs/{id} for progress."""
    if body.symbol_id is not None:
        get_or_404(db, Symbol, body.symbol_id, "نماد")
    elif db.scalar(select(Symbol.id).where(Symbol.is_active.is_(True)).limit(1)) is None:
        raise HTTPException(409, "هیچ نماد فعالی وجود ندارد؛ ابتدا در بخش مدیریت نمادها یک نماد فعال کنید.")
    try:
        run = start_sync(db, body.symbol_id, body.from_date, body.to_date)
    except SyncBusy as exc:
        raise HTTPException(409, str(exc)) from None
    db.refresh(run)
    return run_out(run)


@router.get("/runs/latest")
def latest_run(db: Session = Depends(get_db)) -> dict | None:
    run = db.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(1)).first()
    return run_out(run) if run else None


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)) -> dict:
    return run_out(get_or_404(db, SyncRun, run_id, "بررسی"))


@router.post("/test")
def test_codal(db: Session = Depends(get_db)) -> dict:
    """One cheap search, to see whether this server can reach Codal at all."""
    symbol = db.scalars(select(Symbol).order_by(Symbol.id).limit(1)).first()
    name = symbol.symbol if symbol else "وثخوز"
    try:
        with CodalClient(min_interval=0) as client:
            total = client.ping(name, jalali_today())
    except CodalError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"اتصال به کدال برقرار است؛ برای نماد «{name}» {total} اطلاعیه ثبت شده است."}
```

---

## FILE: codal-sms-hub/backend/app/api/dashboard.py

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..constants import AnnouncementStatus, Channel, LogStatus
from ..database import get_db
from ..models import Announcement, Dispatch, MessageLog, Shareholder, Symbol, SyncRun, Vip
from ..serializers import announcement_out, dispatch_out, run_out
from ..services.scheduler import auto_sync
from ..settings_store import scheduler_settings, sms_settings
from ..textutils import sms_info
from ..timeutils import TEHRAN, jalali_today, to_jalali, today_start_utc, utcnow

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(db: Session = Depends(get_db)) -> dict:
    def count(model, *where) -> int:
        return db.scalar(select(func.count(model.id)).where(*where)) or 0

    accepted = MessageLog.status.in_(LogStatus.OK)
    today = MessageLog.sent_at >= today_start_utc()
    last = db.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(1)).first()
    finished = db.scalars(select(SyncRun).where(SyncRun.status.in_(["done", "partial"])).order_by(SyncRun.id.desc()).limit(1)).first()
    sms, schedule = sms_settings(db), scheduler_settings(db)
    next_run = auto_sync.next_run()
    return {
        "active_symbols": count(Symbol, Symbol.is_active.is_(True)),
        "pending": count(Announcement, Announcement.status.in_([AnnouncementStatus.PENDING, AnnouncementStatus.PARTIAL])),
        "needs_review": count(Announcement, Announcement.status == AnnouncementStatus.REVIEW),
        "vip_sent_today": count(MessageLog, MessageLog.channel == Channel.VIP, accepted, today),
        "shareholder_sent_today": count(MessageLog, MessageLog.channel == Channel.SHAREHOLDER, accepted, today),
        "shareholder_sent_total": count(MessageLog, MessageLog.channel == Channel.SHAREHOLDER, accepted),
        "shareholders": count(Shareholder, Shareholder.is_active.is_(True)),
        "vips": count(Vip, Vip.is_active.is_(True)),
        "last_sync_at": to_jalali(finished.finished_at) if finished else None,
        "last_run": run_out(last) if last else None,
        "sandbox": sms.sandbox,
        "auto_sync": schedule.enabled,
        "auto_sync_minutes": schedule.interval_minutes,
        "next_sync_at": f"{next_run.astimezone(TEHRAN):%H:%M}" if next_run else None,
        "today": jalali_today(),
    }


@router.get("/feed")
def feed(limit: int = Query(default=30, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    """SMS going out right now or already sent, and the drafts waiting for approval."""
    dispatches = db.scalars(
        select(Dispatch).options(joinedload(Dispatch.announcement)).order_by(Dispatch.id.desc()).limit(limit)
    ).all()
    waiting = db.scalars(
        select(Announcement)
        .where(Announcement.status.in_([AnnouncementStatus.PENDING, AnnouncementStatus.REVIEW, AnnouncementStatus.PARTIAL]))
        .order_by(Announcement.publish_datetime.desc())
        .limit(limit)
    ).all()
    return {
        "sent": [dispatch_out(row) for row in dispatches],
        "ready": [
            announcement_out(row) | {"text": row.shareholder_text, "pages": sms_info(row.shareholder_text)["pages"]}
            for row in waiting
        ],
        "refreshed_at": to_jalali(utcnow()),
    }
```

---

## FILE: codal-sms-hub/backend/app/api/helpers.py

```python
"""Small helpers shared by the routers."""
from __future__ import annotations

from typing import Any, TypeVar

from fastapi import HTTPException
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from ..timeutils import normalize_jalali

T = TypeVar("T")


def get_or_404(db: Session, model: type[T], row_id: int, name: str) -> T:
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(404, f"{name} پیدا نشد.")
    return row


def paginate(db: Session, query: Select[Any], order_by: Any, page: int, size: int) -> tuple[list[Any], int]:
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(order_by).offset((page - 1) * size).limit(size)).all()
    return list(rows), total


def jalali_param(value: str | None) -> str | None:
    if not value:
        return None
    day = normalize_jalali(value)
    if day is None:
        raise HTTPException(422, "تاریخ شمسی معتبر نیست؛ نمونه‌ی درست: 1405/09/25")
    return day
```

---

## FILE: codal-sms-hub/backend/app/api/history.py

```python
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import Dispatch, MessageLog
from ..serializers import dispatch_out, log_out
from ..services import dispatcher
from ..services.dispatcher import DispatchError
from ..textutils import clean_text, to_en_digits
from ..timeutils import jalali_day_bounds_utc
from .helpers import get_or_404, jalali_param, paginate

router = APIRouter(tags=["history"])


def _filtered(
    query: Select, model: Any, symbol: str | None, channel: str | None, batch_no: int | None, status: str | None,
    from_date: str | None, to_date: str | None,
) -> Select:
    for column, value in ((model.symbol, symbol), (model.channel, channel), (model.batch_no, batch_no), (model.status, status)):
        if value:
            query = query.where(column == value)
    start, end = jalali_day_bounds_utc(jalali_param(from_date), jalali_param(to_date))
    if start:
        query = query.where(model.created_at >= start)
    if end:
        query = query.where(model.created_at < end)
    return query


@router.get("/dispatches")
def list_dispatches(
    symbol: str | None = None,
    channel: str | None = None,
    batch_no: int | None = None,
    status: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Dispatch).options(joinedload(Dispatch.announcement))
    query = _filtered(query, Dispatch, symbol, channel, batch_no, status, from_date, to_date)
    rows, total = paginate(db, query, Dispatch.id.desc(), page, size)
    return {"items": [dispatch_out(row) for row in rows], "total": total, "page": page, "size": size}


@router.get("/logs")
def list_logs(
    symbol: str | None = None,
    channel: str | None = None,
    batch_no: int | None = None,
    status: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    dispatch_id: int | None = None,
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    query = select(MessageLog).options(joinedload(MessageLog.dispatch))
    query = _filtered(query, MessageLog, symbol, channel, batch_no, status, from_date, to_date)
    if dispatch_id:
        query = query.where(MessageLog.dispatch_id == dispatch_id)
    if q and q.strip():
        term = clean_text(q)
        query = query.where(
            MessageLog.recipient_name.contains(term, autoescape=True) | MessageLog.recipient.contains(to_en_digits(term), autoescape=True)
        )
    rows, total = paginate(db, query, MessageLog.id.desc(), page, size)
    return {"items": [log_out(row) for row in rows], "total": total, "page": page, "size": size}


def _act(db: Session, dispatch_id: int, action: Any) -> tuple[Dispatch, Any]:
    row = get_or_404(db, Dispatch, dispatch_id, "ارسال")
    try:
        result = action(row)
    except DispatchError as exc:
        raise HTTPException(409, str(exc)) from None
    db.refresh(row)
    return row, result


@router.post("/dispatches/{dispatch_id}/retry")
def retry(dispatch_id: int, include_unknown: bool = False, db: Session = Depends(get_db)) -> dict:
    row, count = _act(db, dispatch_id, lambda d: dispatcher.retry_dispatch(db, d, include_unknown))
    return dispatch_out(row) | {"count": count}


@router.post("/dispatches/{dispatch_id}/cancel")
def cancel(dispatch_id: int, db: Session = Depends(get_db)) -> dict:
    row, _ = _act(db, dispatch_id, lambda d: dispatcher.cancel_dispatch(db, d))
    return dispatch_out(row)


@router.post("/dispatches/{dispatch_id}/delivery")
def delivery(dispatch_id: int, db: Session = Depends(get_db)) -> dict:
    row, count = _act(db, dispatch_id, lambda d: dispatcher.refresh_delivery(db, d))
    return dispatch_out(row) | {"count": count}
```

---

## FILE: codal-sms-hub/backend/app/api/settings.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/api/symbols.py

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Symbol
from ..schemas import SymbolIn
from ..serializers import symbol_out
from ..textutils import symbol_key
from .helpers import get_or_404

router = APIRouter(prefix="/symbols", tags=["symbols"])


def _apply(db: Session, row: Symbol, body: SymbolIn) -> None:
    key = symbol_key(body.symbol)
    for other in db.scalars(select(Symbol)).all():
        if other.id != row.id and symbol_key(other.symbol) == key:
            raise HTTPException(409, f"نماد «{other.symbol}» قبلاً اضافه شده است.")
    for name, value in body.model_dump().items():
        setattr(row, name, value)


@router.get("")
def list_symbols(db: Session = Depends(get_db)) -> list[dict]:
    return [symbol_out(row) for row in db.scalars(select(Symbol).order_by(Symbol.id)).all()]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_symbol(body: SymbolIn, db: Session = Depends(get_db)) -> dict:
    row = Symbol()
    _apply(db, row, body)
    db.add(row)
    db.commit()
    return symbol_out(row)


@router.put("/{symbol_id}")
def update_symbol(symbol_id: int, body: SymbolIn, db: Session = Depends(get_db)) -> dict:
    row = get_or_404(db, Symbol, symbol_id, "نماد")
    _apply(db, row, body)
    db.commit()
    return symbol_out(row)


@router.delete("/{symbol_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def delete_symbol(symbol_id: int, db: Session = Depends(get_db)) -> None:
    """Collected letters and logs of the symbol stay in the archive."""
    db.delete(get_or_404(db, Symbol, symbol_id, "نماد"))
    db.commit()
```

---

## FILE: codal-sms-hub/backend/app/config.py

```python
"""Environment configuration. Everything that can change at runtime lives in the DB instead
(see settings_store.py); this file only holds what is needed to boot."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _str(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None or not value.strip() else value.strip()


def _bool(name: str, default: bool) -> bool:
    value = _str(name)
    return default if not value else value.lower() in {"1", "true", "yes", "on"}


def _number(name: str, default: float) -> float:
    try:
        return float(_str(name) or default)
    except ValueError:
        return default


def _database_url(data_dir: Path) -> str:
    url = _str("DATABASE_URL") or f"sqlite:///{(data_dir / 'codal_sms.db').as_posix()}"
    # Some hosts hand out the pre-SQLAlchemy-1.4 scheme.
    return url.replace("postgres://", "postgresql://", 1) if url.startswith("postgres://") else url


@dataclass(frozen=True)
class Config:
    data_dir: Path
    database_url: str
    sqlite_journal_mode: str
    frontend_dist: Path
    admin_username: str
    admin_password: str
    jwt_secret_key: str
    jwt_expire_hours: float
    cors_origins: tuple[str, ...]
    enable_docs: bool
    log_level: str
    jobs_inline: bool
    codal_search_url: str
    codal_site_url: str
    codal_timeout: float
    codal_retries: int
    codal_min_interval: float
    codal_verify_ssl: bool
    codal_proxy: str
    farazsms_base_url: str
    ippanel_base_url: str
    initial_sms_provider: str
    initial_sms_username: str
    initial_sms_api_key: str
    initial_sms_sender: str
    initial_telegram_token: str
    initial_telegram_chat_id: str
    telegram_api_base: str
    telegram_proxy: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str


def load_config() -> Config:
    data_dir = Path(_str("DATA_DIR", str(BACKEND_DIR.parent / "data"))).resolve()
    return Config(
        data_dir=data_dir,
        database_url=_database_url(data_dir),
        sqlite_journal_mode=_str("SQLITE_JOURNAL_MODE", "WAL").upper(),
        frontend_dist=Path(_str("FRONTEND_DIST", str(BACKEND_DIR.parent / "frontend" / "dist"))).resolve(),
        admin_username=_str("ADMIN_USERNAME", "admin"),
        admin_password=_str("ADMIN_PASSWORD"),
        jwt_secret_key=_str("JWT_SECRET_KEY"),
        jwt_expire_hours=_number("JWT_EXPIRE_HOURS", 12),
        cors_origins=tuple(o.strip() for o in _str("CORS_ORIGINS").split(",") if o.strip()),
        enable_docs=_bool("ENABLE_DOCS", False),
        log_level=_str("LOG_LEVEL", "INFO").upper(),
        jobs_inline=_bool("JOBS_INLINE", False),
        codal_search_url=_str("CODAL_SEARCH_URL", "https://search.codal.ir/api/search/v2/q"),
        codal_site_url=_str("CODAL_SITE_URL", "https://www.codal.ir/").rstrip("/") + "/",
        codal_timeout=_number("CODAL_TIMEOUT", 30),
        codal_retries=int(_number("CODAL_RETRIES", 3)),
        codal_min_interval=_number("CODAL_MIN_INTERVAL", 1.5),
        codal_verify_ssl=_bool("CODAL_VERIFY_SSL", True),
        codal_proxy=_str("CODAL_PROXY"),
        farazsms_base_url=_str("FARAZSMS_BASE_URL", "https://api.iranpayamak.com").rstrip("/"),
        ippanel_base_url=_str("IPPANEL_BASE_URL", "https://edge.ippanel.com/v1").rstrip("/"),
        initial_sms_provider=_str("SMS_PROVIDER", "farazsms").lower(),
        initial_sms_username=_str("SMS_USERNAME"),
        initial_sms_api_key=_str("SMS_API_KEY"),
        initial_sms_sender=_str("SMS_SENDER"),
        initial_telegram_token=_str("TELEGRAM_BOT_TOKEN"),
        initial_telegram_chat_id=_str("TELEGRAM_CHAT_ID"),
        telegram_api_base=_str("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/"),
        telegram_proxy=_str("TELEGRAM_PROXY"),
        llm_base_url=_str("LLM_BASE_URL").rstrip("/"),
        llm_api_key=_str("LLM_API_KEY"),
        llm_model=_str("LLM_MODEL"),
    )


config = load_config()
```

---

## FILE: codal-sms-hub/backend/app/constants.py

```python
"""Codes stored in the DB and the Persian labels that belong to them."""
from typing import Literal

SmsProviderName = Literal["farazsms", "ippanel", "kavenegar", "smsir", "melipayamak"]

CATEGORIES = {
    "assembly": "مجمع عمومی",
    "dps": "سود تقسیمی (DPS)",
    "capital": "افزایش سرمایه",
    "financial": "صورت‌های مالی و گزارش ماهانه",
    "disclosure": "شفاف‌سازی، قرارداد و تغییر هیئت‌مدیره",
    "other": "سایر اطلاعیه‌ها",
}

# Shorter labels for SMS, where every 67 characters cost one more page.
CATEGORY_SMS = {
    "assembly": "مجمع عمومی",
    "dps": "سود سهام",
    "capital": "افزایش سرمایه",
    "financial": "گزارش مالی",
    "disclosure": "افشا و شفاف‌سازی",
    "other": "اطلاعیه",
}


class AnnouncementStatus:
    ARCHIVED = "archived"  # not meant for shareholders (CEO-only symbols)
    PENDING = "pending_approval"
    REVIEW = "needs_review"
    SENDING = "sending"
    PARTIAL = "partially_sent"
    SENT = "sent"
    REJECTED = "rejected"

    QUEUE = (PENDING, REVIEW, PARTIAL, SENDING)
    APPROVABLE = (PENDING, REVIEW, PARTIAL)


class Channel:
    VIP = "vip"
    SHAREHOLDER = "shareholder"
    TELEGRAM = "telegram"
    TEST = "test"


class DispatchStatus:
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"

    ACTIVE = (QUEUED, RUNNING)


class LogStatus:
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    BLACKLIST = "blacklist"
    UNKNOWN = "unknown"  # timed out: the gateway may or may not have accepted it
    CANCELLED = "cancelled"

    OK = (SENT, DELIVERED)
```

---

## FILE: codal-sms-hub/backend/app/database.py

```python
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import config

logger = logging.getLogger(__name__)

IS_SQLITE = config.database_url.startswith("sqlite")

engine = create_engine(
    config.database_url,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 30} if IS_SQLITE else {},
)


if IS_SQLITE:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(connection, _record) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            mode = "WAL" if config.sqlite_journal_mode == "WAL" else "DELETE"
            try:
                cursor.execute(f"PRAGMA journal_mode={mode}")
                cursor.fetchone()
            except Exception:  # some network disks cannot map the WAL index
                cursor.execute("PRAGMA journal_mode=DELETE")
                cursor.fetchone()
        finally:
            cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Session for background jobs."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (registers the tables)

    config.data_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
```

---

## FILE: codal-sms-hub/backend/app/main.py

```python
"""FastAPI application: JSON API under /api, the React build everywhere else."""
from __future__ import annotations

import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select

from .api import announcements, audiences, auth, codal, dashboard, history, settings, symbols
from .config import config
from .database import init_db, session_scope
from .models import Symbol
from .security import admin_auth, require_admin
from .seed import seed
from .services.dispatcher import resume_interrupted
from .services.jobs import send_worker, sync_worker
from .services.pipeline import close_interrupted_runs
from .services.scheduler import auto_sync
from .settings_store import scheduler_settings

logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs full URLs at INFO, and a Telegram URL contains the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    with session_scope() as db:
        admin_auth.setup(db)
        seed(db)
        schedule = scheduler_settings(db)
    close_interrupted_runs()
    sync_worker.start()
    send_worker.start()
    resume_interrupted()
    auto_sync.start(schedule)
    logger.info("ready")
    yield
    auto_sync.stop()
    sync_worker.stop()
    send_worker.stop()


app = FastAPI(
    title="Codal SMS Hub",
    lifespan=lifespan,
    docs_url="/api/docs" if config.enable_docs else None,
    openapi_url="/api/openapi.json" if config.enable_docs else None,
    redoc_url=None,
)

if config.cors_origins:  # only needed when the frontend runs on another origin
    app.add_middleware(CORSMiddleware, allow_origins=list(config.cors_origins), allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# --- Errors, always as {"detail": "<Persian text>"} ----------------------------------------------

_FIELD_NAMES = {
    "username": "نام کاربری", "sender": "شماره خط فرستنده", "provider": "پنل پیامک", "api_key": "کلید API",
    "chat_id": "شناسه کانال", "password": "رمز عبور", "symbol": "نماد", "full_name": "نام", "mobile": "شماره موبایل",
    "text": "متن", "from_date": "از تاریخ", "to_date": "تا تاریخ", "interval_minutes": "فاصله‌ی بررسی خودکار",
    "batch_count": "تعداد گروه‌ها", "batch_no": "شماره گروه", "count": "تعداد گروه‌ها", "size": "اندازه‌ی گروه",
    "chunk_size": "تعداد در هر درخواست", "chunk_delay": "فاصله‌ی بین درخواست‌ها", "file": "فایل",
    "vip_max_age_hours": "حداکثر سن اطلاعیه", "lookback_days": "بازه‌ی پیش‌فرض بررسی", "vip": "قالب مدیران",
    "shareholder": "قالب سهامداران", "telegram": "قالب تلگرام", "vip_pattern_vars": "متغیرهای پترن مدیران",
    "shareholder_pattern_vars": "متغیرهای پترن سهامداران",
}


def _persian_error(error: dict) -> str:
    kind, context = error.get("type", ""), error.get("ctx") or {}
    if kind == "value_error":
        return str(error.get("msg", "")).removeprefix("Value error, ")
    field = next((str(part) for part in reversed(error.get("loc", ())) if isinstance(part, str)), "")
    name = _FIELD_NAMES.get(field, "ورودی")
    if kind == "missing":
        return f"«{name}» وارد نشده است."
    if kind == "greater_than_equal":
        return f"«{name}» نباید کمتر از {context.get('ge')} باشد."
    if kind == "less_than_equal":
        return f"«{name}» نباید بیشتر از {context.get('le')} باشد."
    if kind == "string_too_long":
        return f"«{name}» بیش از حد طولانی است."
    return f"مقدار «{name}» درست نیست."


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    messages = dict.fromkeys(_persian_error(error) for error in exc.errors())
    return JSONResponse({"detail": " ".join(messages)}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "خطای داخلی سرور؛ جزئیات در لاگ برنامه ثبت شد."}, status_code=500)


# --- Routes -------------------------------------------------------------------------------------

api = APIRouter(prefix="/api")


@api.get("/health", tags=["health"])
def health() -> dict:
    """Used by the hosting platform; touches the database so a missing disk shows up."""
    with session_scope() as db:
        db.scalar(select(Symbol.id).limit(1))
    return {"status": "ok"}


api.include_router(auth.router)
for module in (dashboard, codal, symbols, announcements, audiences, history, settings):
    api.include_router(module.router, dependencies=[Depends(require_admin)])


@api.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str) -> None:
    raise HTTPException(404, "این نشانی در API وجود ندارد.")


app.include_router(api)


def _static(file: Path, cache: str) -> Response:
    media_type = _MEDIA_TYPES.get(file.suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    return Response(file.read_bytes(), media_type=media_type, headers={"Cache-Control": cache})


# Slim images have no /etc/mime.types, and a script served with a wrong type does not run.
_MEDIA_TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".html": "text/html"}


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str) -> Response:
    """Static files of the React build; any other path is a page of the single-page app."""
    root = config.frontend_dist
    index = root / "index.html"
    if path:
        file = (root / path).resolve()
        if file.is_relative_to(root) and file.is_file():
            # Vite puts a content hash in the names under /assets.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return _static(file, cache)
        if path.startswith("assets/"):
            raise HTTPException(404, "فایل پیدا نشد.")
    if not index.is_file():
        raise HTTPException(503, "فایل‌های رابط کاربری ساخته نشده‌اند؛ در پوشه‌ی frontend دستور npm run build را اجرا کنید.")
    return _static(index, "no-cache")
```

---

## FILE: codal-sms-hub/backend/app/models.py

```python
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .constants import AnnouncementStatus, DispatchStatus, LogStatus
from .database import Base
from .timeutils import utcnow


class Symbol(Base):
    """A watched ticker."""

    __tablename__ = "symbols"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    company_name: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    send_to_shareholders: Mapped[bool] = mapped_column(Boolean, default=False)
    send_to_vip: Mapped[bool] = mapped_column(Boolean, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Announcement(Base):
    """One Codal letter with its extracted fields and SMS drafts."""

    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tracing_no: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    symbol_id: Mapped[int | None] = mapped_column(ForeignKey("symbols.id", ondelete="SET NULL"), index=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    company_name: Mapped[str] = mapped_column(String(255), default="")
    title: Mapped[str] = mapped_column(Text)
    letter_code: Mapped[str] = mapped_column(String(20), default="")
    category: Mapped[str] = mapped_column(String(20), index=True, default="other")
    kind: Mapped[str] = mapped_column(String(40), default="other")
    publish_datetime: Mapped[str] = mapped_column(String(19), index=True, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime)

    codal_url: Mapped[str] = mapped_column(Text, default="")
    pdf_url: Mapped[str] = mapped_column(Text, default="")
    excel_url: Mapped[str] = mapped_column(Text, default="")
    attachment_url: Mapped[str] = mapped_column(Text, default="")

    content_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | ok | error | unreadable
    content_source: Mapped[str] = mapped_column(String(10), default="")
    content_text: Mapped[str] = mapped_column(Text, default="")
    content_error: Mapped[str | None] = mapped_column(Text)

    extracted: Mapped[dict] = mapped_column(JSON, default=dict)
    issues: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), index=True, default=AnnouncementStatus.REVIEW)

    vip_text: Mapped[str] = mapped_column(Text, default="")
    vip_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | queued | off | too_old | no_recipient
    shareholder_text: Mapped[str] = mapped_column(Text, default="")
    text_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    telegram_status: Mapped[str] = mapped_column(String(20), default="none")  # none | sent | failed
    telegram_error: Mapped[str | None] = mapped_column(Text)

    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Shareholder(Base):
    __tablename__ = "shareholders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(255), default="")
    mobile: Mapped[str] = mapped_column(String(11), unique=True, index=True)
    batch_no: Mapped[int] = mapped_column(Integer, index=True, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Vip(Base):
    __tablename__ = "vips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(255), default="")
    mobile: Mapped[str] = mapped_column(String(11), unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    all_symbols: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class VipSymbol(Base):
    """Symbols a VIP follows when all_symbols is off."""

    __tablename__ = "vip_symbols"

    vip_id: Mapped[int] = mapped_column(ForeignKey("vips.id", ondelete="CASCADE"), primary_key=True)
    symbol_id: Mapped[int] = mapped_column(ForeignKey("symbols.id", ondelete="CASCADE"), primary_key=True)


class Dispatch(Base):
    """One send job: one text, one channel, one recipient group."""

    __tablename__ = "dispatches"
    __table_args__ = (Index("ix_dispatch_ann_channel", "announcement_id", "channel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    announcement_id: Mapped[int | None] = mapped_column(ForeignKey("announcements.id", ondelete="SET NULL"))
    symbol: Mapped[str] = mapped_column(String(40), index=True, default="")
    channel: Mapped[str] = mapped_column(String(20), index=True)
    batch_no: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    pages: Mapped[int] = mapped_column(Integer, default=1)
    pattern_code: Mapped[str] = mapped_column(String(64), default="")
    pattern_vars: Mapped[dict] = mapped_column(JSON, default=dict)
    provider: Mapped[str] = mapped_column(String(20), default="sandbox")
    is_auto: Mapped[bool] = mapped_column(Boolean, default=False)
    total: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), index=True, default=DispatchStatus.QUEUED)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)

    announcement: Mapped[Announcement | None] = relationship()


class MessageLog(Base):
    """One recipient of a dispatch."""

    __tablename__ = "message_logs"
    __table_args__ = (Index("ix_log_dispatch_status", "dispatch_id", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dispatch_id: Mapped[int] = mapped_column(ForeignKey("dispatches.id", ondelete="CASCADE"))
    symbol: Mapped[str] = mapped_column(String(40), index=True, default="")
    channel: Mapped[str] = mapped_column(String(20), index=True)
    batch_no: Mapped[int | None] = mapped_column(Integer)
    recipient_name: Mapped[str] = mapped_column(String(255), default="")
    recipient: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), index=True, default=LogStatus.QUEUED)
    # Reused when a chunk is retried, so the gateway can recognise it and not charge twice.
    idempotency_key: Mapped[str | None] = mapped_column(String(80))
    provider_message_id: Mapped[str | None] = mapped_column(String(80), index=True)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)

    dispatch: Mapped[Dispatch] = relationship()


class SyncRun(Base):
    """Progress and result of one Codal check."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    is_auto: Mapped[bool] = mapped_column(Boolean, default=False)
    symbol_id: Mapped[int | None] = mapped_column(Integer)
    from_date: Mapped[str] = mapped_column(String(10))
    to_date: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | done | partial | failed
    total_symbols: Mapped[int] = mapped_column(Integer, default=0)
    done_symbols: Mapped[int] = mapped_column(Integer, default=0)
    current_symbol: Mapped[str] = mapped_column(String(40), default="")
    found: Mapped[int] = mapped_column(Integer, default=0)
    new: Mapped[int] = mapped_column(Integer, default=0)
    vip_skipped_old: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
```

---

## FILE: codal-sms-hub/backend/app/schemas.py

```python
"""Request bodies. Validation messages are Persian because the UI shows them as they are."""
from __future__ import annotations

from typing import Annotated, Literal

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


Mobile = Annotated[str, AfterValidator(_mobile)]
Required = Annotated[str, AfterValidator(_required)]
Clean = Annotated[str, AfterValidator(clean_text)]
JalaliDate = Annotated[str | None, AfterValidator(_jalali)]
Template = Annotated[str, AfterValidator(_template)]
PatternVars = Annotated[str, AfterValidator(_pattern_vars)]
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
    api_base: Clean = ""
    proxy: Clean = ""


class TemplateSettingsIn(BaseModel):
    vip: Template
    shareholder: Template
    telegram: Template


class TemplatePreviewIn(BaseModel):
    template: Annotated[str, Field(max_length=4000)]
    audience: Literal["vip", "shareholder", "telegram"]
```

---

## FILE: codal-sms-hub/backend/app/security.py

```python
"""Single-admin authentication: bcrypt-checked credentials from the environment, JWT bearer tokens."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import config
from .models import AppSetting
from .timeutils import utcnow

logger = logging.getLogger(__name__)
ALGORITHM = "HS256"


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


class AdminAuth:
    """Holds the password hash and the signing key after setup() has run at startup."""

    def __init__(self) -> None:
        self._password_hash = ""
        self._secret = ""
        self._stamp = ""

    def setup(self, db: Session) -> None:
        self._secret = config.jwt_secret_key or self._stored(db, "jwt_secret", lambda: secrets.token_urlsafe(48))
        password = config.admin_password
        if password.startswith(("$2a$", "$2b$", "$2y$")):  # already a bcrypt hash
            self._password_hash = password
        elif password:
            self._password_hash = _hash(password)
        else:
            self._password_hash = self._stored(db, "admin_password_hash", self._generate_password)
            password = self._password_hash
        # Changing the credentials invalidates tokens issued before the change.
        self._stamp = hmac.new(
            self._secret.encode(), f"{config.admin_username}:{password}".encode(), hashlib.sha256
        ).hexdigest()[:16]

    @staticmethod
    def _generate_password() -> str:
        password = secrets.token_urlsafe(12)
        logger.warning(
            "ADMIN_PASSWORD is not set. Generated password for user '%s': %s  (shown only once)",
            config.admin_username,
            password,
        )
        return _hash(password)

    @staticmethod
    def _stored(db: Session, key: str, create) -> str:
        row = db.get(AppSetting, key)
        if row is None:
            row = AppSetting(key=key, value={"value": create()})
            db.add(row)
            db.commit()
        return row.value["value"]

    def verify(self, username: str, password: str) -> bool:
        password_ok = bcrypt.checkpw(password.encode()[:72], self._password_hash.encode())
        return hmac.compare_digest(username.encode(), config.admin_username.encode()) and password_ok

    def create_token(self) -> tuple[str, int]:
        lifetime = timedelta(hours=config.jwt_expire_hours)
        payload = {"sub": config.admin_username, "stamp": self._stamp, "exp": int(time.time() + lifetime.total_seconds())}
        return jwt.encode(payload, self._secret, algorithm=ALGORITHM), int(lifetime.total_seconds())

    def username_from(self, token: str) -> str | None:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[ALGORITHM])
        except jwt.PyJWTError:
            return None
        return payload.get("sub") if payload.get("stamp") == self._stamp else None


class LoginLimiter:
    """Slows down password guessing: 5 failures per client in 5 minutes."""

    def __init__(self, limit: int = 5, window: int = 300) -> None:
        self.limit, self.window = limit, window
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, client: str) -> None:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._failures.get(client, []) if now - t < self.window]
            self._failures[client] = recent
            if len(recent) >= self.limit:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS, "تعداد تلاش‌های ناموفق زیاد است؛ چند دقیقه‌ی دیگر دوباره امتحان کنید."
                )

    def fail(self, client: str) -> None:
        with self._lock:
            self._failures.setdefault(client, []).append(time.monotonic())

    def reset(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)


admin_auth = AdminAuth()
login_limiter = LoginLimiter()
_bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    """The last X-Forwarded-For entry is the one the hosting proxy added; earlier ones are client-supplied."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def require_admin(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    username = admin_auth.username_from(credentials.credentials) if credentials else None
    if username is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "نشست شما معتبر نیست؛ دوباره وارد شوید.")
    return username
```

---

## FILE: codal-sms-hub/backend/app/seed.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/serializers.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/services/__init__.py

```python

```

---

## FILE: codal-sms-hub/backend/app/services/classifier.py

```python
"""Rule-based classification of Codal letters from the title, with LetterCode as a fallback."""
from __future__ import annotations

import re

from ..textutils import match_text

# First match wins, so the specific rules come before the general ones.
# «پیشنهاد هیئت‌مدیره به مجمع ... افزایش سرمایه» is a capital increase, not an assembly, and
# «توضیحات در خصوص صورت‌های مالی منتشر شده» is a clarification, not a financial statement.
_RULES: list[tuple[str, str, str]] = [
    (r"لغو .*دعوت|لغو مجمع", "assembly", "assembly_cancel"),
    (r"شفاف ?سازی|توضیحات در خصوص|توضیحات درباره|نوسان قیمت|کنفرانس اطلاع ?رسانی", "disclosure", "clarification"),
    (r"زمان ?بندی پرداخت سود|پرداخت سود|توزیع سود|تقسیم سود", "dps", "dps_schedule"),
    (r"مهلت استفاده از حق تقدم|پذیره نویسی", "capital", "capital_rights"),
    (r"زمان تشکیل جلسه هیات مدیره .*افزایش سرمایه", "capital", "capital_meeting"),
    (r"پیشنهاد هیات مدیره .*افزایش سرمایه", "capital", "capital_proposal"),
    (r"افزایش سرمایه|حق تقدم|کاهش سرمایه", "capital", "capital_other"),
    (r"افشای? اطلاعات|اطلاعات با ?اهمیت", "disclosure", "disclosure"),
    (r"گزارش (?:فعالیت )?هیات مدیره", "financial", "board_report"),
    (r"گزارش فعالیت ماهانه|فعالیت ماهانه", "financial", "monthly_report"),
    (r"پو?رتفوی|سبد سرمایه ?گذاری", "financial", "portfolio"),
    (r"صورت ?های مالی|صورت مالی|گزارش تفسیری|پیش ?بینی عملکرد", "financial", "financial_statement"),
    (r"ثبت .*مجمع|ثبت صورت ?جلسه", "assembly", "assembly_registration"),
    (r"(?:خلاصه )?تصمیمات مجمع|نتایج مجمع", "assembly", "assembly_decision"),
    (r"دعوت .*مجمع|آگهی .*مجمع|مجمع", "assembly", "assembly_invite"),
    (r"سود نقدی|سود سهام|سود تقسیمی", "dps", "dps_schedule"),
    (r"اعضای هیات مدیره|هیات مدیره|مدیر ?عامل|مدیریت", "disclosure", "board_change"),
    (r"قرارداد|مناقصه|مزایده|کمیته حسابرسی|کنترل ?های داخلی", "disclosure", "disclosure"),
]

# Codal letter codes: ن-۱۰ statements, ن-۱۳ dividend schedule, ن-۲۰ disclosure, ن-۳۰ monthly
# activity, ن-۵۰/۵۲/۵۶ assemblies, ن-۶۰ capital increase. Only the tens digit is used beyond ۱۳.
_LETTER_TENS = {
    "1": ("financial", "financial_statement"),
    "2": ("disclosure", "disclosure"),
    "3": ("financial", "monthly_report"),
    "4": ("disclosure", "board_change"),
    "5": ("assembly", "assembly_other"),
    "6": ("capital", "capital_other"),
}


def classify(title: str, letter_code: str = "") -> tuple[str, str]:
    """Return (category, kind). `kind` decides which fields are extracted and required."""
    text = match_text(title)
    for pattern, category, kind in _RULES:
        if re.search(pattern, text):
            return category, kind
    code = re.search(r"(\d{2})\s*$", match_text(letter_code))
    if code:
        if code.group(1) == "13":
            return "dps", "dps_schedule"
        return _LETTER_TENS.get(code.group(1)[0], ("other", "other"))
    return "other", "other"
```

---

## FILE: codal-sms-hub/backend/app/services/codal_client.py

```python
"""Client for Codal's public search API and its letter pages.

Observed behaviour this client is built around:
* results come newest first, 20 per page, and the API answers 429 when polled too fast;
* www.codal.ir shows a captcha page (HTTP 200) for a few minutes after many page views;
* PdfUrl is relative to the site root, not to /Reports/.
"""
from __future__ import annotations

import json
import logging
import random
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

import httpx

from ..config import config
from ..textutils import clean_text, symbol_key
from ..timeutils import normalize_jalali, parse_publish_datetime

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.6",
    "Referer": "https://codal.ir/",
}
PAGE_SIZE = 20
MAX_DOWNLOAD = 15 * 1024 * 1024


class CodalError(Exception):
    """Message is Persian and safe to show to the admin."""


class CodalBlocked(CodalError):
    """Rate limit or captcha: stop asking for a while."""


@dataclass(frozen=True)
class Letter:
    tracing_no: int
    symbol: str
    company_name: str
    title: str
    letter_code: str
    publish_datetime: str
    url: str
    pdf_url: str
    excel_url: str
    attachment_url: str

    @property
    def publish_date(self) -> str:
        """'1405/09/25', or '' when Codal sent no usable date."""
        return normalize_jalali(self.publish_datetime[:10]) or ""


def _absolute(value: Any) -> str:
    return urljoin(config.codal_site_url, str(value).strip()) if value else ""


def parse_letter(raw: dict[str, Any]) -> Letter | None:
    try:
        tracing_no = int(raw["TracingNo"])
    except (KeyError, TypeError, ValueError):
        return None
    return Letter(
        tracing_no=tracing_no,
        symbol=clean_text(raw.get("Symbol")),
        company_name=clean_text(raw.get("CompanyName")),
        title=clean_text(raw.get("Title")),
        letter_code=clean_text(raw.get("LetterCode")),
        publish_datetime=parse_publish_datetime(raw.get("PublishDateTime") or raw.get("SentDateTime"))[0],
        url=_absolute(raw.get("Url")),
        pdf_url=_absolute(raw.get("PdfUrl")) if raw.get("HasPdf", True) else "",
        excel_url=_absolute(raw.get("ExcelUrl")) if raw.get("HasExcel", True) else "",
        attachment_url=_absolute(raw.get("AttachmentUrl")) if raw.get("HasAttachment", True) else "",
    )


def short_link(url: str) -> str:
    """The shortest form of a letter's address that still identifies it, for SMS."""
    parts = urlsplit(url)
    serial = parse_qs(parts.query).get("LetterSerial")
    host = (parts.hostname or "").removeprefix("www.")
    return f"{host}{parts.path}?LetterSerial={quote(serial[0], safe='')}" if serial else url


def is_captcha(html: str) -> bool:
    head = html[:200_000]
    return "کد امنیتی" in head and ("تأیید کاربر" in head or "تایید کاربر" in head or "captcha" in head.lower())


class CodalClient:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        min_interval: float | None = None,
    ) -> None:
        options: dict[str, Any] = {"transport": transport} if transport else {"verify": config.codal_verify_ssl}
        if config.codal_proxy and not transport:
            options["proxy"] = config.codal_proxy
        self._http = httpx.Client(
            headers=HEADERS,
            timeout=httpx.Timeout(config.codal_timeout, connect=min(15.0, config.codal_timeout)),
            follow_redirects=True,
            **options,
        )
        self._sleep = sleep
        self._min_interval = config.codal_min_interval if min_interval is None else min_interval
        self._last_request = 0.0
        self._lock = threading.Lock()

    def __enter__(self) -> "CodalClient":
        return self

    def __exit__(self, *_exc: object) -> None:
        self._http.close()

    # --- HTTP -----------------------------------------------------------------------------------

    def _throttle(self) -> None:
        with self._lock:
            gap = self._min_interval * random.uniform(1.0, 1.4) - (time.monotonic() - self._last_request)
            if gap > 0:
                self._sleep(gap)
            self._last_request = time.monotonic()

    def _get(self, url: str, accept: str | None = None) -> tuple[bytes, str]:
        """GET with retries. Returns (body, content-type)."""
        error: CodalError = CodalError("ارتباط با کدال برقرار نشد.")
        for attempt in range(config.codal_retries + 1):
            self._throttle()
            retry_after = 0.0
            try:
                with self._http.stream("GET", url, headers={"Accept": accept} if accept else None) as response:
                    if response.status_code == 200:
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            body += chunk
                            if len(body) > MAX_DOWNLOAD:
                                raise CodalError("حجم فایل پیوست بیش از حد مجاز است.")
                        return bytes(body), response.headers.get("content-type", "")
                    status = response.status_code
                    if status == 429:
                        error = CodalBlocked("کدال تعداد درخواست‌ها را محدود کرده است؛ چند دقیقه‌ی دیگر دوباره تلاش کنید.")
                        retry_after = min(_seconds(response.headers.get("retry-after")) or 20.0, 60.0)
                    elif status >= 500:
                        error = CodalError(f"سرور کدال موقتاً پاسخ‌گو نیست (کد {status}).")
                    else:
                        raise CodalError(f"کدال درخواست را نپذیرفت (کد {status}).")
            except httpx.TimeoutException:
                error = CodalError("کدال در زمان مقرر پاسخ نداد.")
            except httpx.RequestError as exc:
                logger.warning("codal request failed: %s", type(exc).__name__)
                error = CodalError("ارتباط با کدال برقرار نشد.")
            if attempt < config.codal_retries:
                self._sleep(retry_after or (2**attempt) * 1.5 + random.uniform(0, 1))
        raise error

    # --- Search ---------------------------------------------------------------------------------

    def _search_page(self, symbol: str, from_date: str, to_date: str, page: int) -> dict[str, Any]:
        params = {
            "Audited": "true",
            "AuditorRef": "-1",
            "Category": "-1",
            "Childs": "true",
            "CompanyState": "-1",
            "CompanyType": "-1",
            "Consolidatable": "true",
            "FromDate": from_date,
            "IsNotAudited": "false",
            "Length": "-1",
            "LetterType": "-1",
            "Mains": "true",
            "NotAudited": "true",
            "NotConsolidatable": "true",
            "PageNumber": str(page),
            "Publisher": "false",
            "Symbol": symbol,
            "ToDate": to_date,
            "TracingNo": "-1",
            "search": "true",
        }
        query = urlencode({k: v for k, v in params.items() if v}, quote_via=quote)
        body, _ = self._get(f"{config.codal_search_url}?{query}", accept="application/json")
        try:
            data = json.loads(body.decode("utf-8-sig"))
        except ValueError:
            raise CodalBlocked("پاسخ جستجوی کدال قابل خواندن نبود (احتمالاً محدودیت موقت).") from None
        if not isinstance(data, dict) or not isinstance(data.get("Letters"), list):
            raise CodalError("ساختار پاسخ کدال تغییر کرده است.")
        if data.get("IsAttacker"):
            raise CodalBlocked("کدال تعداد درخواست‌ها را محدود کرده است؛ چند دقیقه‌ی دیگر دوباره تلاش کنید.")
        return data

    def letters(self, symbol: str, from_date: str, to_date: str, max_pages: int = 15) -> Iterator[Letter]:
        """All letters of one symbol published in [from_date, to_date], newest first."""
        # Codal stores Persian letters; the Arabic spelling is tried only when that finds nothing.
        variants = [symbol]
        arabic = symbol.replace("ی", "ي").replace("ک", "ك")
        if arabic != symbol:
            variants.append(arabic)
        for spelling in variants:
            found_any = False
            for page in range(1, max_pages + 1):
                data = self._search_page(spelling, from_date, to_date, page)
                letters = [letter for letter in map(parse_letter, data["Letters"]) if letter]
                found_any = found_any or bool(letters)
                for letter in letters:
                    if symbol_key(letter.symbol) != symbol_key(symbol):
                        continue
                    # Do not rely on the server alone for the range: a wrong range means wrong SMS.
                    if not letter.publish_date or from_date <= letter.publish_date <= to_date:
                        yield letter
                oldest = min((letter.publish_date for letter in letters if letter.publish_date), default="")
                if len(letters) < PAGE_SIZE or oldest < from_date or page * PAGE_SIZE >= int(data.get("Total") or 0):
                    break
            if found_any:
                return

    def ping(self, symbol: str, day: str) -> int:
        """Number of letters Codal reports for a symbol; used by the connection test."""
        return int(self._search_page(symbol, "", day, 1).get("Total") or 0)

    # --- Letter content -------------------------------------------------------------------------

    def page(self, url: str) -> str:
        body, content_type = self._get(url, accept="text/html,application/xhtml+xml")
        charset = "utf-8" if "charset=" not in content_type else content_type.split("charset=")[-1].split(";")[0].strip()
        try:
            html = body.decode(charset, errors="replace")
        except LookupError:
            html = body.decode("utf-8", errors="replace")
        if is_captcha(html):
            raise CodalBlocked("کدال برای نمایش اطلاعیه کد امنیتی خواست؛ متن بعداً دوباره خوانده می‌شود.")
        return html

    def file(self, url: str) -> bytes:
        body, content_type = self._get(url, accept="*/*")
        if "text/html" in content_type and is_captcha(body.decode("utf-8", errors="replace")):
            raise CodalBlocked("کدال برای دریافت فایل کد امنیتی خواست؛ متن بعداً دوباره خوانده می‌شود.")
        return body


def _seconds(value: str | None) -> float:
    try:
        return max(float(value or 0), 0.0)
    except ValueError:
        return 0.0
```

---

## FILE: codal-sms-hub/backend/app/services/content_reader.py

```python
"""Turns a letter's HTML page, PDF or Excel file into plain text plus tables."""
from __future__ import annotations

import io
import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import openpyxl
import pdfplumber
from bs4 import BeautifulSoup, NavigableString
from pypdf import PdfReader

from ..textutils import clean_text, persian_letter_count

logger = logging.getLogger(__name__)

MAX_TEXT = 60_000
MAX_PDF_PAGES = 40
MIN_LETTERS = 60
_BLOCKS = ["p", "div", "section", "article", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "fieldset", "legend"]


@dataclass
class Content:
    text: str = ""
    source: str = ""  # html | pdf | excel
    tables: list[list[list[str]]] = field(default_factory=list)
    second_reading: str = ""  # another library's view of the same PDF

    @property
    def readable(self) -> bool:
        return persian_letter_count(self.text) >= MIN_LETTERS


def _finish(text: str) -> str:
    lines = (re.sub(r"(?:\s*\|\s*)+$", "", line).strip(" |") for line in clean_text(text).split("\n"))
    return "\n".join(line for line in lines if line)[:MAX_TEXT]


def _rows_to_text(tables: list[list[list[str]]]) -> str:
    return "\n".join(" | ".join(cell for cell in row if cell) for table in tables for row in table)


# --- HTML ---------------------------------------------------------------------------------------


def _datasource_tables(html: str) -> list[list[list[str]]]:
    """Structured Codal reports keep the whole sheet in `var datasource = {...}` as a cell list."""
    match = re.search(r"var\s+datasource\s*=\s*", html)
    if not match:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(html, match.end())
    except ValueError:
        return []
    tables = []
    for sheet in (data.get("sheets") or []) if isinstance(data, dict) else []:
        for table in sheet.get("tables") or []:
            grid: dict[int, dict[int, str]] = {}
            for cell in table.get("cells") or []:
                position = _cell_position(cell)
                value = clean_text(str(cell.get("value") if cell.get("value") is not None else ""))
                if position and value:
                    grid.setdefault(position[0], {})[position[1]] = value
            if grid:
                width = max(max(row) for row in grid.values()) + 1
                tables.append([[grid[r].get(c, "") for c in range(width)] for r in sorted(grid)])
    return tables


def _cell_position(cell: dict[str, Any]) -> tuple[int, int] | None:
    row, column = cell.get("rowSequence"), cell.get("columnSequence")
    if isinstance(row, int) and isinstance(column, int):
        return row, column
    match = re.fullmatch(r"([A-Z]+)(\d+)", str(cell.get("address") or ""))
    if not match:
        return None
    index = 0
    for letter in match.group(1):
        index = index * 26 + ord(letter) - 64
    return int(match.group(2)), index - 1


def read_html(html: str) -> Content:
    sheet_tables = _datasource_tables(html)
    tables = list(sheet_tables)
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "template", "head", "svg", "iframe"]):
        tag.decompose()
    for tag in soup.find_all(style=re.compile(r"display\s*:\s*none", re.I)):
        if not tag.decomposed:
            tag.decompose()
    # Codal prints form values inside read-only inputs.
    for tag in soup.find_all(["input", "textarea", "select"]):
        if tag.name == "textarea":
            value = tag.get_text()
        elif tag.name == "select":
            chosen = tag.find("option", selected=True)
            value = chosen.get_text() if chosen else ""
        else:
            value = tag.get("value", "") if tag.get("type", "text").lower() == "text" else ""
        tag.replace_with(NavigableString(f" {value} "))

    for table in soup.find_all("table"):
        if table.find("table"):
            continue  # layout wrapper; its inner tables are handled on their own
        rows = []
        for row in table.find_all("tr"):
            cells = [clean_text(cell.get_text(" ")).replace("\n", " ") for cell in row.find_all(["td", "th"])]
            if any(cells):
                rows.append(cells)
            row.replace_with(NavigableString("\n" + " | ".join(c for c in cells if c) + "\n"))
        if rows:
            tables.append(rows)

    for br in soup.find_all("br"):
        br.replace_with(NavigableString("\n"))
    for tag in soup.find_all(_BLOCKS):
        tag.insert_before(NavigableString("\n"))
        tag.insert_after(NavigableString("\n"))
    text = _rows_to_text(sheet_tables) + "\n" + soup.get_text(" ")
    return Content(text=_finish(text), source="html", tables=tables)


# --- PDF ----------------------------------------------------------------------------------------

_COMMON_WORDS = ("شرکت", "سهام", "تاریخ", "مجمع", "سرمایه", "هیئت", "مدیره", "ریال", "عمومی", "محترم", "سال", "است")


def _fix_visual_order(text: str) -> str:
    """Some PDFs yield each line in left-to-right visual order, i.e. Persian words reversed."""
    forward = sum(text.count(word) for word in _COMMON_WORDS)
    backward = sum(text.count(word[::-1]) for word in _COMMON_WORDS)
    if backward <= forward:
        return text
    # Reverse the line, then turn numbers and Latin words back round.
    return "\n".join(
        re.sub(r"[0-9۰-۹A-Za-z][0-9۰-۹A-Za-z/:.,٫٬%٪-]*[0-9۰-۹A-Za-z]", lambda m: m.group(0)[::-1], line[::-1])
        for line in text.split("\n")
    )


def read_pdf(data: bytes) -> Content:
    """Empty text means the file is scanned, encrypted or damaged.

    pdfplumber reads glyphs by position, so numbers come out the way they look on the page. pypdf
    follows the drawing order and often returns Persian numbers backwards («۱۲۵۰» as «۰۵۲۱»); its text
    is only kept as a second reading that extracted figures are compared with."""
    readings = []
    for extract in (_pdfplumber_text, _pypdf_text):
        try:
            text = extract(data)
        except Exception as exc:  # malformed PDFs raise all sorts of errors
            logger.info("%s could not read a PDF: %s", extract.__name__, type(exc).__name__)
            text = ""
        readings.append(_finish(_fix_visual_order(unicodedata.normalize("NFKC", text))))
    main, second = readings
    if persian_letter_count(main) < MIN_LETTERS:
        return Content(source="pdf")
    return Content(text=main, source="pdf", second_reading=second)


def _pypdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    return "\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PDF_PAGES])


def _pdfplumber_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages[:MAX_PDF_PAGES])


# --- Excel --------------------------------------------------------------------------------------


def read_excel(data: bytes) -> Content:
    """Codal serves both real .xlsx files and HTML tables with an Excel content type."""
    head = data[:512].lstrip()
    if head.startswith(b"PK"):
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        tables = []
        for sheet in book.worksheets:
            rows = [
                [clean_text("" if value is None else str(value)) for value in row]
                for row in sheet.iter_rows(max_row=2000, values_only=True)
            ]
            rows = [row for row in rows if any(row)]
            if rows:
                tables.append(rows)
        book.close()
        return Content(text=_finish(_rows_to_text(tables)), source="excel", tables=tables)
    if head.startswith(b"<") or b"<table" in data[:4096].lower() or b"<html" in data[:4096].lower():
        content = read_html(data.decode("utf-8", errors="replace"))
        content.source = "excel"
        return content
    return Content(source="excel")
```

---

## FILE: codal-sms-hub/backend/app/services/dispatcher.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/services/extraction.py

```python
"""Deterministic extraction of the facts an SMS may state, and the guardrail that checks them.

Nothing here computes, converts or infers a figure. Each value is cut out of the letter by a pattern
anchored on its label; when the label is missing, or two different values fit, the field stays empty
and the letter goes to manual review.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..textutils import URL_RE, match_text
from ..timeutils import jalali_to_gregorian
from .content_reader import Content

MONTHS = "فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند".split()
# A whole figure, never a slice of one: «1/500» or «1.500» must not be read as 1 or 500.
_NUM = r"(?<![\d,./])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?![\d]|[,./]\d)"
_PERCENT = rf"(?:{_NUM}|(?<![\d,./])\d+/\d{{1,2}}(?![\d,./]))"  # «12/5 درصد» is twelve and a half
_MONEY_UNIT = r"(?:هزار |میلیون |میلیارد )?(?:ریال|تومان)"

_DATE = re.compile(
    r"(?<![\d/])(?P<y>1[34]\d{2})\s?[/\-.]\s?(?P<m>\d{1,2})\s?[/\-.]\s?(?P<d>\d{1,2})(?![\d/])"
    r"|(?<![\d/])(?P<d2>\d{1,2})\s?/\s?(?P<m2>\d{1,2})\s?/\s?(?P<y2>1[34]\d{2})(?![\d/])"
    rf"|(?<!\d)(?P<d3>\d{{1,2}})\s?(?:ام )?(?P<m3>{'|'.join(MONTHS)})(?: ماه)?(?: سال)? (?P<y3>1[34]\d{{2}})(?!\d)"
)
_ANY_DATE = re.sub(r"\(\?P<\w+>", "(?:", _DATE.pattern)  # same pattern without group names, for embedding
_TIME = re.compile(
    r"ساعت\s*[:|]?\s*(?P<h>[01]?\d|2[0-3])(?:\s*:\s*(?P<min>[0-5]\d))?(?![\d/])(?:\s*(?P<part>صبح|ظهر|بعد ?از ?ظهر|عصر))?"
)
_PLACE = re.compile(
    r"(?:محل|مکان|به نشانی|نشانی|به آدرس|آدرس)(?: برگزاری| تشکیل)?(?: مجمع| جلسه)?\s*[:|]?\s*"
    r"(?P<place>[^\n|]{6,140}?)"
    r"(?=\s*(?:\||\n|$|؛|\. |\.$|(?:تشکیل|برگزار|منعقد) (?:می|خواهد|گرد|شد)|حضور به ?هم|از کلیه|دستور جلسه|جهت|تاریخ|ساعت|مورخ))"
)

# How strongly the words around a date say "this is when the event takes place".
_DATE_HINTS = [
    (r"تاریخ (?:برگزاری|تشکیل|مجمع|جلسه)", 7),
    (r"مورخه?", 4),
    (r"در تاریخ", 3),
    (r"(?:شنبه|جمعه)", 2),
    (r"ساعت", 3),
    (r"تشکیل|برگزار|منعقد", 2),
    (r"منتهی به|سال مالی|دوره مالی|پایان دوره", -14),
    (r"تاریخ (?:انتشار|ثبت|تایید|ارسال|درج|صدور)|شماره ثبت|روزنامه|نامه شماره|مصوب", -9),
    (r"(?:برگه|کارت) ورود|دریافت|مراجعه", -7),
]
DATE_MARGIN = 4


@dataclass
class Fact:
    value: str
    evidence: str


@dataclass
class Extraction:
    fields: dict[str, Any] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)


# --- Building blocks ----------------------------------------------------------------------------


def _date_value(match: re.Match[str]) -> str | None:
    g = match.groupdict()
    if g["y"]:
        parts = g["y"], g["m"], g["d"]
    elif g["y2"]:
        parts = g["y2"], g["m2"], g["d2"]
    else:
        parts = g["y3"], str(MONTHS.index(g["m3"]) + 1), g["d3"]
    text = f"{parts[0]}/{int(parts[1]):02d}/{int(parts[2]):02d}"
    return text if jalali_to_gregorian(text) else None


def find_dates(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), value) for m in _DATE.finditer(text) if (value := _date_value(m))]


def _snippet(text: str, start: int, end: int, margin: int = 60) -> str:
    return " ".join(text[max(0, start - margin) : end + margin].split())


def _event_date(text: str, accept: Callable[[str], bool]) -> tuple[Fact | None, bool, int]:
    """Best-scoring date that passes `accept`. Returns (fact, ambiguous, position)."""
    dates = find_dates(text)
    scored: list[tuple[int, int, str]] = []
    for index, (start, end, value) in enumerate(dates):
        # Hints belong to the nearest date, so the window stops at the neighbouring dates.
        left_edge = max(start - 55, dates[index - 1][1] if index else 0)
        right_edge = min(end + 55, dates[index + 1][0] if index + 1 < len(dates) else len(text))
        left, right = text[left_edge:start], text[end:right_edge].split("\n")[0]
        score = sum(weight for pattern, weight in _DATE_HINTS if re.search(pattern, left))
        score += sum(weight for pattern, weight in _DATE_HINTS if weight > 0 and re.search(pattern, right))
        if score > 0 and accept(value):
            scored.append((score, start, value))
    if not scored:
        return None, False, -1
    best, start, value = max(scored, key=lambda item: item[0])
    # A close runner-up means the wording does not settle which date it is.
    ambiguous = any(other != value and score > best - DATE_MARGIN for score, _, other in scored)
    return Fact(value, _snippet(text, start, start + 10)), ambiguous, start


def _range_start(text: str) -> tuple[Fact | None, Fact | None]:
    """«از تاریخ X تا/لغایت Y» in payment schedules and rights issues."""
    match = re.search(
        rf"(?:از تاریخ|از مورخ|شروع پرداخت|تاریخ پرداخت|تاریخ شروع|از روز \S+ مورخ|از)\s*[:|]?\s*(?P<a>{_ANY_DATE})"
        rf"(?:.{{0,40}}?(?:تا|لغایت|الی)(?: تاریخ| مورخ| پایان| روز)*\s*[:|]?\s*(?P<b>{_ANY_DATE}))?",
        text,
    )
    if not match:
        return None, None
    evidence = _snippet(text, match.start(), match.end())
    start = find_dates(match.group("a"))
    end = find_dates(match.group("b")) if match.group("b") else []
    return (Fact(start[0][2], evidence) if start else None, Fact(end[0][2], evidence) if end else None)


def _dps(text: str) -> tuple[Fact | None, bool]:
    """Cash dividend per share. EPS labels («سود خالص هر سهم») never match."""
    patterns = [
        rf"سود (?:نقدی|تقسیمی|سهام)(?: مصوب)?(?: به ازای| ناخالص)? هر سهم\s*[-–]?\s*[()]?\s*(?P<u1>ریال|تومان)?\s*[()]?\s*[:|]?\s*(?:مبلغ|معادل)?\s*(?P<n1>{_NUM})(?:\s*(?P<u2>ریال|تومان))?(?P<rest>[^\n]*)",
        rf"(?P<n1>{_NUM})\s*(?P<u1>ریال|تومان)\s*(?:(?:به عنوان )?سود(?: نقدی| سهام)?\s*)?(?:به ازای|بابت|برای|به)\s*هر سهم(?P<u2>)(?P<rest>)",
        rf"(?:به ازای|بابت|برای|به) هر سهم\s*(?:مبلغ|معادل)?\s*(?P<n1>{_NUM})\s*(?P<u1>ریال|تومان)(?: سود)(?P<u2>)(?P<rest>)",
    ]
    found: dict[str, Fact] = {}
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            unit = match["u2"] or match["u1"]
            if not unit:
                continue
            value = f"{match['n1']} {unit}"
            found.setdefault(value.replace(",", ""), Fact(value, _snippet(text, match.start(), match.end("n1"))))
            # A table row with one column per year cannot be resolved from the label alone.
            other = re.match(rf"\s*\|\s*({_NUM})(?=\s*(?:\||$))", match["rest"] or "")
            if other and other.group(1).replace(",", "") != match["n1"].replace(",", ""):
                extra = f"{other.group(1)} {unit}"
                found.setdefault(extra.replace(",", ""), Fact(extra, ""))
    values = list(found.values())
    return (values[0] if values else None), len(values) > 1


def _capital(text: str) -> tuple[Fact | None, str, bool]:
    """Capital increase as a percentage, else as «از X به Y». Returns (fact, label, ambiguous)."""
    percents: dict[str, Fact] = {}
    for pattern in (
        rf"درصد افزایش(?: سرمایه)?\s*[:|]?\s*(?P<n>{_PERCENT})",
        rf"افزایش سرمایه[^\n]{{0,60}}?(?P<n>{_PERCENT})\s*(?:درصد|%)",
        rf"(?P<n>{_PERCENT})\s*(?:درصد|%)\s*افزایش سرمایه",
    ):
        for match in re.finditer(pattern, text):
            # «... به میزان 60 درصد و از محل مطالبات 40 درصد»: a share of the increase, not its size.
            rest = text[match.end() :].split("\n", 1)[0]
            for number in [match["n"], *re.findall(rf"({_PERCENT})\s*(?:درصد|%)", rest)]:
                percents.setdefault(number, Fact(f"{number} درصد", _snippet(text, match.start(), match.end())))
    if len(percents) == 1:
        return next(iter(percents.values())), "درصد افزایش سرمایه", False

    amounts: dict[tuple[str, str], Fact] = {}
    for match in re.finditer(
        rf"از\s*(?:مبلغ\s*)?(?P<a>{_NUM})\s*(?P<ua>{_MONEY_UNIT})?\s*به\s*(?:مبلغ\s*)?(?P<b>{_NUM})\s*(?P<ub>{_MONEY_UNIT})", text
    ):
        value = f"از {match['a']} {match['ua'] or match['ub']} به {match['b']} {match['ub']}"
        amounts.setdefault((match["a"], match["b"]), Fact(value, _snippet(text, match.start(), match.end())))
    if len(amounts) == 1:
        return next(iter(amounts.values())), "افزایش سرمایه", False
    return None, "", len(percents) > 1 or len(amounts) > 1


def _eps(content: Content, period_end: str) -> Fact | None:
    """EPS from the income statement: the cell where the EPS row meets the column of this period."""
    for table in content.tables:
        column = None
        for row in table:
            cells = [match_text(cell) for cell in row]
            if column is None:
                # The first matching header is the current period; later ones are comparatives.
                hits = [i for i, cell in enumerate(cells) if i and any(value == period_end for _, _, value in find_dates(cell))]
                column = hits[0] if hits else None
                continue
            label = next((cell for cell in cells if cell), "")
            if re.match(r"سود ?\(زیان\) ?(?:خالص|پایه) هر سهم", label) and column < len(cells):
                raw = cells[column].strip()
                if re.fullmatch(rf"\(?-?(?:{_NUM})\)?", raw):
                    number = raw.strip("()-")
                    negative = raw.startswith(("(", "-"))
                    return Fact(f"{'زیان' if negative else 'سود'} هر سهم: {number} ریال", f"{label} | {raw}")
    return None


# --- Title --------------------------------------------------------------------------------------


def _title_facts(title: str) -> dict[str, Any]:
    text = match_text(title)
    facts: dict[str, Any] = {"is_correction": "اصلاحیه" in text}
    period = re.search(rf"(?:دوره (\d{{1,2}}) ماهه )?(?:سال مالی )?منتهی به (?:سال مالی )?({_ANY_DATE})", text)
    if period:
        dates = find_dates(period.group(2))
        facts["period_end"] = dates[0][2] if dates else ""
        facts["period_months"] = period.group(1) or ""
    if "حسابرسی نشده" in text:
        facts["audit"] = "حسابرسی نشده"
    elif "حسابرسی شده" in text:
        facts["audit"] = "حسابرسی شده"
    subsidiary = re.search(r"\((شرکت [^()]+)\)\s*(?:\(اصلاحیه\))?\s*$", text)
    facts["subsidiary"] = subsidiary.group(1).strip() if subsidiary else ""
    topic = re.search(r"با ?اهمیت\s*[-–]\s*\((.+?)\)(?=\s|$)", text)
    if topic:
        parts = [p.strip() for p in re.split(r"\s*[-–]\s*", topic.group(1))]
        parts = [p for p in parts if p and not re.fullmatch(r"گروه [الفبج]+|سایر اطلاعات با ?اهمیت", p)]
        facts["topic"] = " - ".join(parts)
    assembly = re.search(r"مجمع (?:عمومی )?(?:عادی سالیانه|عادی ب(?:ه )?طور فوق ?العاده|عادی سالانه|فوق ?العاده|موسس)?", text)
    if assembly:
        facts["assembly"] = " ".join(assembly.group(0).split())
        if "نوبت دوم" in text:
            facts["assembly"] += " نوبت دوم"
    return facts


def _simple_event(kind: str, title: str, facts: dict[str, Any]) -> str:
    """The event in plain words, for shareholders who do not know Codal's vocabulary."""
    assembly = facts.get("assembly", "مجمع عمومی")
    period = f"منتهی به {facts['period_end']}" if facts.get("period_end") else ""
    months = f"{facts['period_months']} ماهه " if facts.get("period_months") else ""
    audit = f" ({facts['audit']})" if facts.get("audit") else ""
    text = {
        "assembly_invite": f"دعوت به {assembly}",
        "assembly_cancel": f"دعوت به {assembly} لغو شد",
        "assembly_decision": f"تصمیمات {assembly} اعلام شد",
        "assembly_registration": f"آگهی ثبت تصمیمات {assembly} منتشر شد",
        "dps_schedule": "زمان پرداخت سود سهام اعلام شد",
        "capital_rights": "مهلت استفاده از حق تقدم خرید سهام اعلام شد" if "مهلت" in title else "",
        "capital_proposal": "هیئت مدیره پیشنهاد افزایش سرمایه داد",
        "financial_statement": f"صورت های مالی {months}{period}{audit} منتشر شد",
        "monthly_report": f"گزارش فعالیت ماهانه {period} منتشر شد",
        "portfolio": f"گزارش ماهانه سرمایه گذاری های شرکت {period} منتشر شد",
        "disclosure": f"خبر مهم شرکت: {facts['topic']}" if facts.get("topic") else "",
        "board_change": "معرفی یا تغییر اعضای هیئت مدیره شرکت" if "اعضا" in title else "",
    }.get(kind, "")
    text = " ".join((text or title).split())
    if facts.get("subsidiary") and facts["subsidiary"] not in text:
        text += f" ({facts['subsidiary']})"
    if facts["is_correction"] and "اصلاحیه" not in text:
        text += " (اصلاحیه)"
    return text


# --- Entry points -------------------------------------------------------------------------------


def extract(kind: str, title: str, content: Content, publish_date: str) -> Extraction:
    """Extract the facts for one letter. `issues` holds the Persian reasons for manual review."""
    text = match_text(content.text)
    facts = _title_facts(title)
    issues: list[str] = []
    out: dict[str, Any] = {
        "event_date": "",
        "event_end_date": "",
        "event_time": "",
        "event_location": "",
        "amount_or_percent": "",
        "amount_label": "",
        "evidence": {},
    }

    def keep(name: str, fact: Fact | None) -> None:
        if fact:
            out[name] = fact.value
            out["evidence"][name] = fact.evidence

    if kind in {"assembly_invite", "assembly_decision", "capital_meeting"}:
        # An invitation is for a later day, a decision reports an earlier one.
        future = kind != "assembly_decision"
        fact, ambiguous, position = _event_date(
            text, lambda day: not publish_date or (day >= publish_date if future else day <= publish_date)
        )
        if ambiguous:
            issues.append("چند تاریخ متفاوت برای رویداد در متن هست و تاریخ درست باید دستی انتخاب شود.")
        else:
            keep("event_date", fact)
        if kind == "assembly_invite":
            # Time and place are read from the sentence or table around the event date.
            area = text[max(0, position - 200) : position + 400] if position >= 0 else text
            clocks = {_clock(m): m.group(0) for m in _TIME.finditer(area)}
            if len(clocks) == 1:
                keep("event_time", Fact(*next(iter(clocks.items()))))
            elif clocks:
                issues.append("چند ساعت متفاوت برای جلسه در متن هست.")
            place = _PLACE.search(area)
            if place:
                keep("event_location", Fact(place["place"].strip(" ،,:-."), _snippet(area, *place.span())))
            if not out["event_date"] and not ambiguous:
                issues.append("تاریخ برگزاری مجمع در متن اطلاعیه پیدا نشد.")
            if not out["event_time"] and not out["event_location"]:
                issues.append("ساعت و محل برگزاری در متن اطلاعیه پیدا نشد.")
        elif kind == "capital_meeting" and not out["event_date"] and not ambiguous:
            issues.append("تاریخ جلسه‌ی هیئت‌مدیره در متن اطلاعیه پیدا نشد.")

    if kind in {"dps_schedule", "capital_rights"}:
        start, end = _range_start(text)
        keep("event_date", start)
        keep("event_end_date", end)
        if not start:
            issues.append("تاریخ شروع در متن اطلاعیه پیدا نشد.")

    if kind in {"assembly_decision", "dps_schedule"}:
        fact, ambiguous = _dps(text)
        if ambiguous:
            issues.append("چند مبلغ متفاوت برای سود هر سهم در متن هست.")
        elif fact:
            keep("amount_or_percent", fact)
            out["amount_label"] = "سود نقدی هر سهم"
        elif kind == "assembly_decision" and re.search("سالیانه|سالانه", facts.get("assembly", "")):
            issues.append("مبلغ سود نقدی هر سهم در متن تصمیمات مجمع پیدا نشد.")

    if kind.startswith("capital_") and kind not in {"capital_meeting", "capital_rights"}:
        fact, label, ambiguous = _capital(text)
        if ambiguous:
            issues.append("چند مبلغ یا درصد متفاوت برای افزایش سرمایه در متن هست.")
        elif fact:
            keep("amount_or_percent", fact)
            out["amount_label"] = label
        elif kind == "capital_proposal":
            issues.append("مبلغ یا درصد افزایش سرمایه در متن پیدا نشد.")

    if kind in {"financial_statement", "monthly_report", "portfolio"} and not facts.get("period_end"):
        issues.append("دوره‌ی گزارش در عنوان اطلاعیه مشخص نیست.")
    if kind == "financial_statement" and facts.get("period_end") and not facts["subsidiary"]:
        eps = _eps(content, facts["period_end"])
        if eps:
            out["eps"] = eps.value
            out["evidence"]["eps"] = eps.evidence

    out["event"] = _simple_event(kind, match_text(title), facts)
    out.update({k: facts.get(k, "") for k in ("period_end", "period_months", "audit", "subsidiary", "topic", "is_correction")})
    return Extraction(derive(out), issues)


def derive(fields: dict[str, Any]) -> dict[str, Any]:
    """Fields put together from the basic ones."""
    time_place = [f"ساعت {fields['event_time']}" if fields.get("event_time") else "", fields.get("event_location", "")]
    value, label = fields.get("amount_or_percent", ""), fields.get("amount_label", "")
    if value:
        key_fact = f"{label} {value}" if value.startswith("از ") else f"{label}: {value}" if label else value
    else:
        key_fact = fields.get("eps") or fields.get("topic") or ""
    return {**fields, "event_time_location": "، ".join(part for part in time_place if part), "key_fact": key_fact}


# --- Guardrail ----------------------------------------------------------------------------------


def _numbers(text: str) -> set[str]:
    return {re.sub(r"\.0+$", "", n.replace(",", "")) for n in re.findall(rf"{_PERCENT}", text)}


def _in_source(value: str, source: str) -> bool:
    """Every figure of `value` stands in `source` as a complete number, written the same way."""
    figures = re.findall(r"\d[\d,./]*\d|\d", value)
    return bool(figures) and all(re.search(rf"(?<![\d,./]){re.escape(f)}(?!\d|[,./]\d)", source) for f in figures)


def _clock(match: re.Match[str]) -> str:
    part = f" {match['part']}" if match["part"] else ""
    return f"{int(match['h'])}:{match['min'] or '00'}{part}"


def _strip_dates(text: str) -> str:
    return _DATE.sub(" ", text)


def _confirmed_by(second: str, value: str) -> bool:
    """`second` may hold a number backwards, but it must hold it."""
    figures = re.findall(r"\d[\d,./]*\d|\d", match_text(value))
    return all(figure in second or figure[::-1] in second for figure in figures)


def verify(fields: dict[str, Any], source: str, second_reading: str = "") -> dict[str, str]:
    """Independent second look: every date and figure must literally be in the letter.

    `second_reading` is the text of the same PDF from another library; a figure the two disagree on
    is rejected. Returns {field name: Persian problem}; the caller blanks those fields."""
    text = match_text(source)
    dates = {value for _, _, value in find_dates(text)}
    problems = {}
    for name, label in (("event_date", "تاریخ رویداد"), ("event_end_date", "تاریخ پایان"), ("period_end", "تاریخ دوره")):
        if fields.get(name) and fields[name] not in dates:
            problems[name] = f"{label} ({fields[name]}) در متن اطلاعیه تأیید نشد."
    for name, label in (("amount_or_percent", "مبلغ یا درصد"), ("eps", "سود هر سهم")):
        if fields.get(name) and not _in_source(match_text(fields[name]), text):
            problems[name] = f"{label} ({fields[name]}) در متن اطلاعیه تأیید نشد."
    if fields.get("event_time") and fields["event_time"] not in {_clock(m) for m in _TIME.finditer(text)}:
        problems["event_time"] = "ساعت برگزاری در متن اطلاعیه تأیید نشد."
    if fields.get("event_location") and match_text(fields["event_location"]) not in text:
        problems["event_location"] = "محل برگزاری در متن اطلاعیه تأیید نشد."
    if second_reading:
        second = match_text(second_reading)
        for name, label in (("event_date", "تاریخ رویداد"), ("event_end_date", "تاریخ پایان"), ("amount_or_percent", "مبلغ یا درصد")):
            if fields.get(name) and name not in problems and not _confirmed_by(second, fields[name]):
                problems[name] = f"{label} ({fields[name]}) در بازخوانی فایل PDF تأیید نشد."
    return problems


def unverified_values(sms: str, source: str, allowed: str = "") -> list[str]:
    """Dates and numbers in an (edited) SMS that appear neither in the letter nor in `allowed`."""
    body = match_text(URL_RE.sub(" ", sms))
    known = match_text(f"{source}\n{allowed}")
    known_dates = {value for _, _, value in find_dates(known)}
    # Parts of known dates and times count as known, so «۲۵ تیر ساعت ۱۰» passes.
    known_numbers = _numbers(_strip_dates(known)) | {part.lstrip("0") or "0" for part in re.findall(r"\d+", known)}
    unknown = [value for _, _, value in find_dates(body) if value not in known_dates]
    for number in sorted(_numbers(_strip_dates(body))):
        if number not in known_numbers and (number.lstrip("0") or "0") not in known_numbers:
            unknown.append(number)
    return unknown
```

---

## FILE: codal-sms-hub/backend/app/services/jobs.py

```python
"""Two background threads: one for Codal checks, one for sending, so neither blocks the other."""
from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from typing import Any

from ..config import config

logger = logging.getLogger(__name__)


class Worker:
    """Runs submitted functions one after another."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._queue: queue.Queue[tuple[Callable[..., Any], tuple[Any, ...]] | None] = queue.Queue()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None and not config.jobs_inline:
            self._thread = threading.Thread(target=self._loop, name=self._name, daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5) -> None:
        if self._thread:
            self._queue.put(None)
            self._thread.join(timeout)
            self._thread = None

    def submit(self, function: Callable[..., Any], *args: Any) -> None:
        if config.jobs_inline:
            self._run(function, args)
        else:
            self._queue.put((function, args))

    def _loop(self) -> None:
        while (job := self._queue.get()) is not None:
            self._run(*job)

    def _run(self, function: Callable[..., Any], args: tuple[Any, ...]) -> None:
        try:
            function(*args)
        except Exception:
            logger.exception("job %s failed", getattr(function, "__name__", function))


sync_worker = Worker("codal-sync")
send_worker = Worker("sms-send")
```

---

## FILE: codal-sms-hub/backend/app/services/llm_hook.py

```python
"""Optional helper for fields the rules could not find. Off unless LLM_BASE_URL and LLM_MODEL are set.

It talks to any OpenAI-compatible /chat/completions endpoint. Its answers are only suggestions: a value
that is not literally in the letter is dropped, and the letter still goes to manual review.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from ..config import config
from .extraction import verify

logger = logging.getLogger(__name__)
FIELDS = ("event_date", "event_time", "event_location", "amount_or_percent")

_PROMPT = """از متن اطلاعیه‌ی زیر فقط این کلیدها را در یک شیء JSON برگردان: event_date (تاریخ برگزاری یا شروع به شکل 1405/01/31)،
event_time، event_location، amount_or_percent (سود هر سهم یا مبلغ/درصد افزایش سرمایه همراه با واحد، دقیقاً همان‌طور که نوشته شده).
هر مقداری که صریح در متن نیست را رشته‌ی خالی بگذار. هیچ چیز را حساب یا حدس نزن."""


def suggest(title: str, text: str, fields: dict[str, Any]) -> dict[str, str]:
    """Verified suggestions for the empty fields; {} on any failure."""
    missing = [name for name in FIELDS if not fields.get(name)]
    if not (config.llm_base_url and config.llm_model and missing and text):
        return {}
    try:
        response = httpx.post(
            f"{config.llm_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {config.llm_api_key}"},
            json={
                "model": config.llm_model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": _PROMPT},
                    {"role": "user", "content": f"{title}\n\n{text[:12000]}"},
                ],
            },
            timeout=60,
        )
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"]
        data = json.loads(re.search(r"\{.*\}", answer, re.S).group(0))
    except Exception as exc:  # the hook must never break the pipeline
        logger.warning("LLM hook failed: %s", type(exc).__name__)
        return {}
    source = f"{title}\n{text}"
    return {
        name: str(data[name]).strip()
        for name in missing
        if data.get(name) and not verify({name: str(data[name]).strip()}, source)
    }
```

---

## FILE: codal-sms-hub/backend/app/services/pipeline.py

```python
"""Codal check: collect new letters, read them, extract facts, draft both SMS, alert VIPs."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..constants import AnnouncementStatus
from ..database import session_scope
from ..models import Announcement, Symbol, SyncRun
from ..settings_store import general_settings, sms_settings, template_settings
from ..timeutils import jalali_today, parse_publish_datetime, utcnow
from . import llm_hook
from .classifier import classify
from .codal_client import CodalBlocked, CodalClient, CodalError, Letter
from .content_reader import Content, read_excel, read_html, read_pdf
from .dispatcher import DispatchError, create_vip_dispatch
from .extraction import derive, extract, verify
from .jobs import sync_worker
from .templates import render_sms

logger = logging.getLogger(__name__)
_start_lock = threading.Lock()
RETRY_UNREAD_LIMIT = 10


class SyncBusy(Exception):
    pass


# --- One letter ---------------------------------------------------------------------------------


def _store(db: Session, symbol: Symbol, letter: Letter) -> Announcement | None:
    """Insert a letter; None when its TracingNo is already known."""
    if db.scalar(select(Announcement.id).where(Announcement.tracing_no == letter.tracing_no)) is not None:
        return None
    category, kind = classify(letter.title, letter.letter_code)
    announcement = Announcement(
        tracing_no=letter.tracing_no,
        symbol_id=symbol.id,
        symbol=symbol.symbol,
        company_name=letter.company_name or symbol.company_name,
        title=letter.title,
        letter_code=letter.letter_code,
        category=category,
        kind=kind,
        publish_datetime=letter.publish_datetime,
        published_at=parse_publish_datetime(letter.publish_datetime)[1],
        codal_url=letter.url,
        pdf_url=letter.pdf_url,
        excel_url=letter.excel_url,
        attachment_url=letter.attachment_url,
        extracted={},
        issues=[],
        status=AnnouncementStatus.REVIEW if symbol.send_to_shareholders else AnnouncementStatus.ARCHIVED,
    )
    db.add(announcement)
    try:
        db.commit()
    except IntegrityError:  # another check stored it a moment ago
        db.rollback()
        return None
    return announcement


def _read(client: CodalClient, announcement: Announcement) -> tuple[Content, list[str]]:
    """Read the letter: HTML first, then PDF and Excel when the page alone is not enough."""

    def lacks_facts(content: Content) -> bool:
        return bool(extract(announcement.kind, announcement.title, content, announcement.publish_datetime[:10]).issues)

    notes: list[str] = []
    content = Content()
    if announcement.codal_url:
        content = read_html(client.page(announcement.codal_url))
        if announcement.kind == "financial_statement" and content.readable:
            # The landing sheet is often the auditor's opinion; sheet 1 is the income statement.
            separator = "&" if "?" in announcement.codal_url else "?"
            try:
                sheet = read_html(client.page(f"{announcement.codal_url}{separator}sheetId=1"))
                content.text = f"{content.text}\n{sheet.text}"
                content.tables += sheet.tables
            except CodalBlocked:
                raise
            except CodalError:
                logger.info("income statement of %s not available", announcement.tracing_no)
    if announcement.pdf_url and (not content.readable or lacks_facts(content)):
        pdf = read_pdf(client.file(announcement.pdf_url))
        if pdf.text:
            # Figures already on the HTML page need no confirmation from the PDF.
            second = f"{pdf.second_reading}\n{content.text}" if pdf.second_reading else ""
            content = Content(f"{content.text}\n{pdf.text}".strip(), "pdf", content.tables, second)
        else:
            notes.append("فایل PDF اسکن‌شده است و متن قابل خواندن ندارد.")
    if not content.readable and announcement.excel_url:
        sheet = read_excel(client.file(announcement.excel_url))
        if sheet.readable:
            content, notes = sheet, []
    if not content.readable:
        notes = notes or ["متن قابل خواندنی در اطلاعیه پیدا نشد."]
    return content, notes


def prepare(db: Session, announcement: Announcement, client: CodalClient) -> bool:
    """Read, extract, verify and draft. Returns False when Codal is blocking us."""
    blocked = False
    try:
        content, notes = _read(client, announcement)
        announcement.content_status = "ok" if content.readable else "unreadable"
        announcement.content_error = None
    except CodalError as exc:
        content, notes = Content(), [f"متن اطلاعیه خوانده نشد: {exc}"]
        announcement.content_status = "error"
        announcement.content_error = str(exc)
        blocked = isinstance(exc, CodalBlocked)
    announcement.content_source = content.source
    announcement.content_text = content.text
    apply_extraction(db, announcement, content, notes)
    db.commit()
    return not blocked


def apply_extraction(db: Session, announcement: Announcement, content: Content, notes: list[str]) -> None:
    """Fill extracted fields, issues, status and both SMS drafts from already-read content."""
    source = f"{announcement.title}\n{content.text}"
    extraction = extract(announcement.kind, announcement.title, content, announcement.publish_datetime[:10])
    fields = extraction.fields
    problems = verify(fields, source, content.second_reading)
    if problems:
        fields = derive({**fields, **{name: "" for name in problems}})
    # Missing facts are moot when the text could not be read at all.
    issues = [*notes, *(extraction.issues if content.readable else []), *problems.values()]

    templates, sms = template_settings(db), sms_settings(db)
    if not announcement.text_edited:
        announcement.vip_text = render_sms(templates.vip, announcement, "vip", sms.digits, fields)
    if issues:
        suggestions = llm_hook.suggest(announcement.title, content.text, fields)
        if suggestions:  # shareholder draft only, and always behind manual review
            fields = derive({**fields, **suggestions})
            issues.append("این موارد را هوش مصنوعی از متن پیدا کرده و باید بررسی شوند: " + "، ".join(suggestions.values()))
    if not announcement.text_edited:
        announcement.shareholder_text = render_sms(templates.shareholder, announcement, "shareholder", sms.digits, fields)

    announcement.extracted = {
        "symbol": announcement.symbol,
        "company_name": announcement.company_name,
        "category": announcement.category,
        "title": announcement.title,
        "publish_datetime": announcement.publish_datetime,
        **fields,
        "tracking_no": announcement.tracing_no,
        "codal_url": announcement.codal_url,
    }
    announcement.issues = issues
    if announcement.status in (AnnouncementStatus.PENDING, AnnouncementStatus.REVIEW):
        announcement.status = AnnouncementStatus.REVIEW if issues else AnnouncementStatus.PENDING


def alert_vips(db: Session, announcement: Announcement, symbol: Symbol | None) -> str:
    """Send the VIP SMS once per letter, right after it was collected."""
    if announcement.vip_status != "pending":
        return announcement.vip_status
    max_age = general_settings(db).vip_max_age_hours
    if symbol is None or not symbol.send_to_vip:
        announcement.vip_status = "off"
    elif max_age and (announcement.published_at is None or utcnow() - announcement.published_at > timedelta(hours=max_age)):
        # Loading last month's letters must not flood the managers with old news.
        announcement.vip_status = "too_old"
    else:
        try:
            # Marked first: after a crash a missing alert is better than a repeated one.
            announcement.vip_status = "created"
            create_vip_dispatch(db, announcement, is_auto=True)
        except DispatchError as exc:
            logger.info("no VIP alert for %s: %s", announcement.tracing_no, exc)
            announcement.vip_status = "no_recipient"
    db.commit()
    return announcement.vip_status


# --- One check ----------------------------------------------------------------------------------


def start_sync(
    db: Session, symbol_id: int | None = None, from_date: str | None = None, to_date: str | None = None, is_auto: bool = False
) -> SyncRun:
    """Create a run and hand it to the background worker. Dates are 'YYYY/MM/DD' Jalali."""
    with _start_lock:
        if db.scalar(select(SyncRun.id).where(SyncRun.status == "running").limit(1)) is not None:
            raise SyncBusy("بررسی کدال همین الان در حال انجام است.")
        lookback = 1 if is_auto else general_settings(db).lookback_days
        run = SyncRun(
            is_auto=is_auto,
            symbol_id=symbol_id,
            from_date=from_date or jalali_today(-lookback),
            to_date=to_date or jalali_today(),
            status="running",
            errors=[],
        )
        db.add(run)
        db.commit()
    sync_worker.submit(run_sync, run.id)
    return run


def run_sync(run_id: int) -> None:
    with session_scope() as db:
        run = db.get(SyncRun, run_id)
        if run is None:
            return
        try:
            with CodalClient() as client:
                _run_sync(db, run, client)
        except Exception:
            logger.exception("sync %s crashed", run_id)
            db.rollback()
            run.status = "failed"
            run.errors = [*run.errors, "خطای پیش‌بینی‌نشده هنگام بررسی کدال؛ جزئیات در لاگ برنامه است."]
        run.current_symbol = ""
        run.finished_at = utcnow()
        db.commit()


def _run_sync(db: Session, run: SyncRun, client: CodalClient) -> None:
    query = select(Symbol).where(Symbol.is_active.is_(True)).order_by(Symbol.id)
    if run.symbol_id:
        query = select(Symbol).where(Symbol.id == run.symbol_id)
    symbols = db.scalars(query).all()
    run.total_symbols = len(symbols)
    db.commit()

    can_read = True  # turns off when Codal starts asking for a captcha
    for symbol in symbols:
        run.current_symbol = symbol.symbol
        db.commit()
        try:
            letters = list(client.letters(symbol.symbol, run.from_date, run.to_date))
        except CodalError as exc:
            symbol.last_error = str(exc)
            run.errors = [*run.errors, f"{symbol.symbol}: {exc}"]
            db.commit()
            if isinstance(exc, CodalBlocked):
                break
            continue
        run.found += len(letters)
        for letter in reversed(letters):  # oldest first, so SMS go out in order
            announcement = _store(db, symbol, letter)
            if announcement is None:
                continue
            if not symbol.company_name and letter.company_name:
                symbol.company_name = letter.company_name
            if can_read:
                can_read = prepare(db, announcement, client)
            else:
                announcement.content_status = "error"
                announcement.content_error = "کدال موقتاً کد امنیتی می‌خواهد."
                apply_extraction(db, announcement, Content(), ["متن اطلاعیه هنوز خوانده نشده است؛ در بررسی بعدی دوباره تلاش می‌شود."])
            if alert_vips(db, announcement, symbol) == "too_old":
                run.vip_skipped_old += 1
            run.new += 1
            db.commit()
        symbol.last_synced_at = utcnow()
        symbol.last_error = None
        run.done_symbols += 1
        db.commit()

    if can_read:
        _retry_unread(db, client, started_before=run.started_at)
    if not run.errors:
        run.status = "done"
    else:
        run.status = "partial" if run.done_symbols else "failed"


def _retry_unread(db: Session, client: CodalClient, started_before: datetime) -> None:
    """Letters an earlier check stored but could not read (captcha, timeout, restart)."""
    letters = db.scalars(
        select(Announcement)
        .where(
            Announcement.content_status.in_(["pending", "error"]),
            Announcement.created_at < started_before,
            Announcement.created_at > utcnow() - timedelta(days=3),
        )
        .order_by(Announcement.id)
        .limit(RETRY_UNREAD_LIMIT)
    ).all()
    for announcement in letters:
        readable = prepare(db, announcement, client)
        alert_vips(db, announcement, db.get(Symbol, announcement.symbol_id) if announcement.symbol_id else None)
        if not readable:
            return


def close_interrupted_runs() -> None:
    """Called at startup: a run left 'running' by a restart would block every later check."""
    with session_scope() as db:
        db.execute(
            update(SyncRun)
            .where(SyncRun.status == "running")
            .values(status="failed", errors=["بررسی با راه‌اندازی دوباره‌ی برنامه متوقف شد."], finished_at=utcnow())
        )
        db.commit()
```

---

## FILE: codal-sms-hub/backend/app/services/scheduler.py

```python
"""Optional periodic Codal check. Off by default."""
from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from ..database import session_scope
from ..settings_store import SchedulerSettings
from .pipeline import SyncBusy, start_sync

logger = logging.getLogger(__name__)
JOB_ID = "codal-sync"


def _auto_sync() -> None:
    with session_scope() as db:
        try:
            start_sync(db, is_auto=True)
        except SyncBusy:
            logger.info("skipping the scheduled check: another one is running")


class AutoSync:
    def __init__(self) -> None:
        self._scheduler: BackgroundScheduler | None = None

    def start(self, settings: SchedulerSettings) -> None:
        self._scheduler = BackgroundScheduler(timezone="Asia/Tehran")
        self._scheduler.start()
        self.apply(settings)

    def stop(self) -> None:
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None

    def apply(self, settings: SchedulerSettings) -> None:
        if self._scheduler is None:
            return
        if self._scheduler.get_job(JOB_ID):
            self._scheduler.remove_job(JOB_ID)
        if settings.enabled:
            self._scheduler.add_job(
                _auto_sync, "interval", minutes=settings.interval_minutes, id=JOB_ID, max_instances=1, coalesce=True
            )

    def next_run(self) -> datetime | None:
        job = self._scheduler.get_job(JOB_ID) if self._scheduler else None
        return job.next_run_time if job else None


auto_sync = AutoSync()
```

---

## FILE: codal-sms-hub/backend/app/services/shareholder_import.py

```python
"""Shareholder list: Excel/CSV import, the sample workbook, and splitting into groups."""
from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass, field

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Shareholder
from ..textutils import clean_text, match_text, normalize_mobile, to_en_digits

MAX_ROWS = 100_000
SAMPLE_MOBILES = {"09120000000", "09350000000"}
_MOBILE_HEADERS = ("موبایل", "همراه", "تلفن", "شماره تماس", "mobile", "phone", "cell")
_FAMILY_HEADERS = ("نام خانوادگی", "فامیل")
_NAME_HEADERS = ("نام", "سهامدار", "name")
_GROUP_HEADERS = ("گروه", "group", "batch")


class ImportFileError(Exception):
    """Message is Persian and safe to show."""


@dataclass
class ImportReport:
    total: int = 0
    inserted: int = 0
    updated: int = 0
    duplicates: int = 0
    invalid: int = 0
    invalid_rows: list[dict[str, object]] = field(default_factory=list)


def _rows(filename: str, data: bytes) -> Iterator[tuple[object, ...]]:
    if data[:2] == b"PK":
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except (InvalidFileException, KeyError, ValueError, OSError):
            raise ImportFileError("فایل اکسل خراب است یا قالب آن xlsx نیست.") from None
        yield from book.worksheets[0].iter_rows(max_row=MAX_ROWS, values_only=True)
        return
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise ImportFileError("این فایل اکسل قدیمی (xls) است؛ آن را در اکسل با قالب xlsx ذخیره کنید.")
    if not filename.lower().endswith((".csv", ".txt")):
        raise ImportFileError("فقط فایل‌های xlsx و csv پذیرفته می‌شوند.")
    for encoding in ("utf-8-sig", "cp1256"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportFileError("کدگذاری فایل CSV شناخته نشد؛ آن را با UTF-8 ذخیره کنید.")
    first_line = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=first_line.count)
    yield from (tuple(row) for row in csv.reader(io.StringIO(text), delimiter=delimiter))


def _header(row: tuple[object, ...]) -> dict[str, int]:
    """Column positions when `row` is a header row, else {}."""
    columns: dict[str, int] = {}
    for index, value in enumerate(row):
        text = match_text(str(value)).lower() if isinstance(value, str) else ""
        if not text or any(ch.isdigit() for ch in text):
            continue
        for name, words in (("mobile", _MOBILE_HEADERS), ("family", _FAMILY_HEADERS), ("group", _GROUP_HEADERS), ("name", _NAME_HEADERS)):
            if name not in columns and any(word in text for word in words):
                # «نام و نام خانوادگی» is one full-name column.
                columns["name" if name == "family" and "نام و" in text else name] = index
                break
    return columns if "mobile" in columns else {}


def _guess_columns(row: tuple[object, ...]) -> dict[str, int]:
    """For files without a header: the first mobile number and the first text cell."""
    mobile = next((i for i, value in enumerate(row) if normalize_mobile(value)), None)
    if mobile is None:
        return {}
    name = next((i for i, v in enumerate(row) if i != mobile and isinstance(v, str) and v.strip() and not to_en_digits(v).strip().isdigit()), None)
    return {"mobile": mobile} | ({"name": name} if name is not None else {})


def _cell(row: tuple[object, ...], index: int | None) -> object:
    return row[index] if index is not None and index < len(row) else None


def import_file(db: Session, filename: str, data: bytes, group_count: int, replace: bool = False) -> ImportReport:
    """Add the file's people. Numbers already listed keep their group; `replace` drops everyone
    who is not in the file."""
    report = ImportReport()
    columns: dict[str, int] = {}
    people: dict[str, tuple[str, int | None]] = {}
    for number, row in enumerate(_rows(filename, data), start=1):
        if not any(value not in (None, "") for value in row):
            continue
        if not columns:
            columns = _header(row)
            if columns:
                continue
            columns = _guess_columns(row)
            if not columns:
                if number > 20:
                    raise ImportFileError("ستون شماره موبایل در فایل پیدا نشد.")
                continue
        raw = _cell(row, columns["mobile"])
        mobile = normalize_mobile(raw)
        name = clean_text(" ".join(str(v) for v in (_cell(row, columns.get("name")), _cell(row, columns.get("family"))) if v not in (None, "")))
        if mobile in SAMPLE_MOBILES:
            continue
        report.total += 1
        if mobile is None:
            report.invalid += 1
            if len(report.invalid_rows) < 200:
                reason = "شماره موبایل خالی است" if raw in (None, "") else "شماره موبایل معتبر نیست"
                report.invalid_rows.append({"row": number, "name": name, "value": str(raw or ""), "reason": reason})
            continue
        if mobile in people:
            report.duplicates += 1
            continue
        group = to_en_digits(str(_cell(row, columns.get("group")) or "")).strip().removesuffix(".0")
        people[mobile] = (name, int(group) if group.isdigit() and 1 <= int(group) <= group_count else None)
    if not columns:
        raise ImportFileError("ستون شماره موبایل در فایل پیدا نشد.")

    known = {person.mobile: person for person in db.scalars(select(Shareholder)).all()}
    if replace and people:
        for mobile, person in known.items():
            if mobile not in people:
                db.delete(person)
        db.flush()
    sizes = {group: 0 for group in range(1, group_count + 1)}
    for mobile, person in known.items():
        if person.batch_no in sizes and (mobile in people or not replace):
            sizes[person.batch_no] += 1
    for mobile, (name, group) in people.items():
        person = known.get(mobile)
        if person:
            if (name and name != person.full_name) or (group and group != person.batch_no):
                person.full_name = name or person.full_name
                person.batch_no = group or person.batch_no
                report.updated += 1
            else:
                report.duplicates += 1
            continue
        group = group or min(sizes, key=lambda g: (sizes[g], g))
        sizes[group] += 1
        db.add(Shareholder(full_name=name, mobile=mobile, batch_no=group))
        report.inserted += 1
    db.commit()
    return report


def smallest_group(db: Session, group_count: int) -> int:
    counts = dict(db.execute(select(Shareholder.batch_no, func.count(Shareholder.id)).group_by(Shareholder.batch_no)).all())
    return min(range(1, group_count + 1), key=lambda group: (counts.get(group, 0), group))


def regroup(db: Session, group_count: int | None = None, group_size: int | None = None) -> int:
    """Split all shareholders, in list order, into equal groups. Returns the number of groups."""
    people = db.scalars(select(Shareholder).order_by(Shareholder.id)).all()
    if not people:
        return 0
    if group_size:
        group_count = -(-len(people) // group_size)
    count = min(group_count or 1, len(people))
    for index, person in enumerate(people):
        person.batch_no = (index // group_size if group_size else index * count // len(people)) + 1
    db.commit()
    return count


def sample_workbook() -> bytes:
    """A right-to-left template with example rows (skipped on import) and a short guide."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "سهامداران"
    sheet.sheet_view.rightToLeft = True
    font = "Tahoma"
    headers = ["نام و نام خانوادگی", "شماره موبایل", "گروه (اختیاری)"]
    examples = [["نمونه: علی احمدی", "09120000000", 1], ["نمونه: مریم رضایی", "09350000000", None]]
    sheet.append(headers)
    for example in examples:
        sheet.append(example)
    for cell in sheet[1]:
        cell.font = Font(name=font, bold=True, color="FFFFFF", size=11)
        cell.fill = PatternFill("solid", fgColor="0F3D5E")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in sheet.iter_rows(min_row=2, max_row=1000, max_col=3):
        for cell in row:
            italic = cell.row <= 1 + len(examples)
            cell.font = Font(name=font, size=11, italic=italic, color="7F7F7F" if italic else "000000")
            cell.alignment = Alignment(horizontal="right" if cell.column == 1 else "center")
        # Text format keeps Excel from dropping the leading zero of mobile numbers.
        row[1].number_format = "@"
    for column, width in (("A", 34), ("B", 22), ("C", 18)):
        sheet.column_dimensions[column].width = width
    sheet.row_dimensions[1].height = 26
    sheet.freeze_panes = "A2"

    guide = book.create_sheet("راهنما")
    guide.sheet_view.rightToLeft = True
    lines = [
        "راهنمای تکمیل فایل",
        "۱. از سطر ۲ به بعد، نام هر سهامدار را در ستون A و شماره موبایل را در ستون B بنویسید.",
        "۲. شماره موبایل به هر یک از این شکل‌ها پذیرفته می‌شود: 09121234567 یا 9121234567 یا +989121234567 (رقم فارسی هم درست است).",
        "۳. ستون «گروه» اختیاری است؛ اگر خالی بماند، برنامه افراد را خودکار و مساوی بین گروه‌ها پخش می‌کند.",
        "۴. دو سطر نمونه‌ی خاکستری هنگام ورود نادیده گرفته می‌شوند؛ می‌توانید پاکشان کنید.",
        "۵. شماره‌های تکراری و نامعتبر خودکار کنار گذاشته می‌شوند و در گزارش ورود دیده می‌شوند.",
    ]
    for index, line in enumerate(lines, start=1):
        cell = guide.cell(row=index, column=1, value=line)
        cell.font = Font(name=font, size=13 if index == 1 else 11, bold=index == 1)
        cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
        guide.row_dimensions[index].height = 30
    guide.column_dimensions["A"].width = 95
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()
```

---

## FILE: codal-sms-hub/backend/app/services/sms/__init__.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/services/sms/base.py

```python
"""The interface every SMS gateway implements."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from ...constants import LogStatus

logger = logging.getLogger(__name__)
RETRIES = 3


@dataclass(frozen=True)
class Receipt:
    """What a gateway said about one recipient of a request."""

    message_id: str = ""
    status: str = LogStatus.SENT
    error: str = ""


@dataclass(frozen=True)
class SendResult:
    ok: bool
    message_id: str = ""
    error: str = ""
    # Filled by gateways that answer per recipient; overrides message_id for those numbers.
    receipts: dict[str, Receipt] = field(default_factory=dict)
    # The request may have been accepted although no answer arrived. Never resent automatically.
    uncertain: bool = False


@dataclass(frozen=True)
class Pattern:
    """A pre-approved template, needed for service lines (خط خدماتی)."""

    code: str
    variables: dict[str, str] = field(default_factory=dict)


class SMSProvider(ABC):
    name: str
    label: str = ""
    # Shown in the settings form of this gateway.
    key_label = "کلید API"
    needs_username = False
    help = ""
    pattern_help = ""
    max_recipients = 1000
    supports_delivery = True
    # True when repeating a request with the same key cannot send or charge twice.
    idempotent = False

    @abstractmethod
    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        """One text to many numbers in a single request."""

    @abstractmethod
    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        """An approved pattern to one number."""

    @abstractmethod
    def balance(self) -> str:
        """Human-readable credit; raises SMSError when the credentials do not work."""

    @abstractmethod
    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        """{mobile: message id} of earlier sends -> {mobile: latest LogStatus}."""

    def send_single(self, mobile: str, text: str, key: str, pattern: Pattern | None = None) -> SendResult:
        return self.send_pattern(mobile, pattern, key) if pattern else self.send_bulk([mobile], text, key)


class SMSError(Exception):
    """Message is Persian and safe to show."""


class HTTPProvider(SMSProvider):
    """Shared request/retry logic of the HTTP gateways."""

    def __init__(
        self,
        base_url: str,
        headers: dict[str, str],
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Accept": "application/json", **headers},
            timeout=httpx.Timeout(30, connect=10),
            transport=transport,
        )
        self._sleep = sleep

    def _post(
        self, path: str, payload: dict[str, Any], headers: dict[str, str] | None = None, form: bool = False
    ) -> httpx.Response | SendResult:
        """POST with retries; returns the response, or a failed SendResult when there was none."""
        error, uncertain = "ارتباط با سامانه‌ی پیامک برقرار نشد.", False
        for attempt in range(RETRIES):
            if attempt:
                self._sleep(2.0**attempt)
            try:
                response = self._http.post(path, headers=headers, **{"data" if form else "json": payload})
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue  # nothing was sent, so trying again is safe
            except httpx.RequestError as exc:
                logger.warning("%s request failed: %s", self.name, type(exc).__name__)
                error, uncertain = "پاسخ سامانه‌ی پیامک نرسید؛ نتیجه‌ی ارسال نامشخص است.", True
            else:
                if response.status_code == 429:
                    error = "سامانه‌ی پیامک تعداد درخواست‌ها را محدود کرده است."
                    continue
                if response.status_code < 500:
                    return response
                error, uncertain = f"خطای سرور سامانه‌ی پیامک (کد {response.status_code}).", True
            if not self.idempotent:
                break  # the message may already be on its way; repeating could send it twice
        return SendResult(False, error=error, uncertain=uncertain)

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = self._http.get(path, params=params)
        except httpx.RequestError:
            raise SMSError("ارتباط با سامانه‌ی پیامک برقرار نشد.") from None
        if response.status_code in (401, 403):
            raise SMSError("کلید API پذیرفته نشد.")
        data = json_object(response)
        if response.status_code >= 400:
            raise SMSError(self._message(data) or f"سامانه‌ی پیامک با کد {response.status_code} پاسخ داد.")
        return data

    @staticmethod
    @abstractmethod
    def _message(data: dict[str, Any]) -> str:
        """The gateway's own error text."""


def json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def flatten_errors(value: Any) -> str:
    """{'text': ['too short']} or nested lists -> 'too short'."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return " ".join(filter(None, (flatten_errors(item) for item in value)))
    return str(value) if value not in (None, "") else ""
```

---

## FILE: codal-sms-hub/backend/app/services/sms/farazsms.py

```python
"""Faraz SMS web service (api.iranpayamak.com).

Contract: https://docs.farazsms.com/openapi.json. Faraz SMS runs its own API today; accounts on an
IPPanel-based panel use ippanel.py instead.
"""
from __future__ import annotations

from typing import Any

import httpx

from ...config import config
from ...constants import LogStatus
from ...textutils import normalize_mobile
from .base import HTTPProvider, Pattern, SendResult, SMSError, flatten_errors, json_object

_REJECTED = {
    "insufficient-balance": "اعتبار پنل پیامک کافی نیست.",
    "rejected": "سامانه‌ی پیامک این پیام را رد کرد.",
    "cancelled": "ارسال در سامانه‌ی پیامک لغو شد.",
}
_DELIVERY = {
    "sent": LogStatus.SENT,
    "delivered": LogStatus.DELIVERED,
    "send-failure": LogStatus.FAILED,
    "delivery-failure": LogStatus.FAILED,
    "system-error": LogStatus.FAILED,
    "blacklist": LogStatus.BLACKLIST,
}


class FarazSMS(HTTPProvider):
    name = "farazsms"
    label = "فراز اس‌ام‌اس"
    help = "کلید را از پنل فراز اس‌ام‌اس، بخش «وب‌سرویس» بگیرید. شماره‌ی خط را همان‌طور که در پنل نوشته شده وارد کنید."
    pattern_help = "نام هر متغیر باید همان نامی باشد که بین دو علامت % در متن پترن نوشته‌اید."
    idempotent = True  # the Idempotency-Key header is honoured for 24 hours

    def __init__(self, api_key: str, sender: str, digits: str = "fa", **options: Any) -> None:
        super().__init__(config.farazsms_base_url, {"Api-Key": api_key}, **options)
        self._sender = "".join(ch for ch in sender if ch.isdigit())
        self._digits = digits

    def _number_format(self, text: str) -> str:
        # The gateway rewrites every digit of the message, so name the digits the text already has.
        return "persian" if any("۰" <= ch <= "۹" for ch in text) else "english"

    def _send(self, path: str, payload: dict[str, Any], key: str) -> SendResult:
        payload["line_number"] = self._sender
        response = self._post(path, payload, {"Idempotency-Key": key})
        if isinstance(response, SendResult):
            return response
        return self._parse(response)

    def _parse(self, response: httpx.Response) -> SendResult:
        data = json_object(response)
        if response.status_code in (401, 403):
            return SendResult(False, error="کلید API فراز اس‌ام‌اس پذیرفته نشد.")
        if response.status_code >= 400 or data.get("status") != "success":
            return SendResult(False, error=self._message(data) or f"فراز اس‌ام‌اس با کد {response.status_code} پاسخ داد.")
        body = data.get("data") if isinstance(data.get("data"), dict) else {}
        if body.get("status") in _REJECTED:
            return SendResult(False, message_id=str(body.get("id") or ""), error=_REJECTED[body["status"]])
        return SendResult(True, message_id=str(body.get("id") or ""))

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {"text": text, "recipients": mobiles, "number_format": self._number_format(text)}
        return self._send("/ws/v1/sms/simple", payload, key)

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        payload = {
            "code": pattern.code,
            "attributes": pattern.variables,
            "recipient": mobile,
            "number_format": "persian" if self._digits == "fa" else "english",
        }
        return self._send("/ws/v1/sms/pattern", payload, key)

    def balance(self) -> str:
        body = self._get_json("/ws/v1/account/balance").get("data") or {}
        if "balanceAmount" not in body:
            raise SMSError("پاسخ موجودی فراز اس‌ام‌اس قابل خواندن نبود.")
        return f"{int(body['balanceAmount']):,} تومان (حدود {int(body.get('balanceCount') or 0):,} پیامک)"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for message_id in dict.fromkeys(messages.values()):
            statuses |= self._request_items(message_id)
        return statuses

    def _request_items(self, message_id: str) -> dict[str, str]:
        statuses: dict[str, str] = {}
        page = last = 1
        while page <= last and page <= 50:
            body = self._get_json(f"/ws/v1/send_request/{message_id}/items", {"page": page, "limit": 100}).get("data") or {}
            for item in body.get("data") or []:
                mobile = normalize_mobile(item.get("destination"))
                if mobile and item.get("status") in _DELIVERY:
                    statuses[mobile] = _DELIVERY[item["status"]]
            last = int(body.get("last_page") or 1)
            page += 1
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        details = flatten_errors(data.get("data")) if isinstance(data.get("data"), (dict, list)) else ""
        return " ".join(part for part in (flatten_errors(data.get("message")), details) if part)[:300]
```

---

## FILE: codal-sms-hub/backend/app/services/sms/ippanel.py

```python
"""IPPanel Edge API (edge.ippanel.com/v1), used by the IPPanel family of panels.

Contract: https://ippanelcom.github.io/Edge-Document/docs/send/
"""
from __future__ import annotations

from typing import Any

import httpx

from ...config import config
from ...constants import LogStatus
from ...textutils import normalize_mobile, to_en_digits
from .base import HTTPProvider, Pattern, SendResult, SMSError, flatten_errors, json_object

_DELIVERY = {1: LogStatus.SENT, 2: LogStatus.DELIVERED, 3: LogStatus.FAILED, 4: LogStatus.BLACKLIST}


def _e164(number: str) -> str:
    digits = "".join(ch for ch in to_en_digits(number) if ch.isdigit()).removeprefix("00")
    if digits.startswith("98") and len(digits) > 6:
        return f"+{digits}"
    return f"+98{digits.removeprefix('0')}"


class IPPanel(HTTPProvider):
    name = "ippanel"
    label = "IPPanel و پنل‌های هم‌خانواده"
    help = "کلید را از پنل کاربری، بخش «توسعه‌دهندگان» و سپس «کلیدهای دسترسی» بگیرید."
    pattern_help = "نام هر متغیر باید با نام متغیر در متن پترن یکی باشد."

    def __init__(self, api_key: str, sender: str, **options: Any) -> None:
        super().__init__(config.ippanel_base_url, {"Authorization": api_key}, **options)
        self._sender = _e164(sender)

    def _send(self, payload: dict[str, Any]) -> SendResult:
        response = self._post("/api/send", {"from_number": self._sender, **payload})
        if isinstance(response, SendResult):
            return response
        return self._parse(response)

    def _parse(self, response: httpx.Response) -> SendResult:
        data = json_object(response)
        if response.status_code in (401, 403):
            return SendResult(False, error="کلید API پنل IPPanel پذیرفته نشد.")
        if response.status_code >= 400 or not (data.get("meta") or {}).get("status"):
            return SendResult(False, error=self._message(data) or f"IPPanel با کد {response.status_code} پاسخ داد.")
        ids = (data.get("data") or {}).get("message_outbox_ids") or []
        return SendResult(True, message_id=str(ids[0]) if ids else "")

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        return self._send(
            {"sending_type": "webservice", "message": text, "params": {"recipients": [_e164(m) for m in mobiles]}}
        )

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        return self._send(
            {"sending_type": "pattern", "code": pattern.code, "recipients": [_e164(mobile)], "params": pattern.variables}
        )

    def balance(self) -> str:
        body = self._get_json("/api/payment/credit/mine").get("data") or {}
        if "credit" not in body:
            raise SMSError("پاسخ موجودی IPPanel قابل خواندن نبود.")
        return f"{float(body['credit']):,.0f} (واحد طبق پنل شما)"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for message_id in dict.fromkeys(messages.values()):
            statuses |= self._recipients(message_id)
        return statuses

    def _recipients(self, message_id: str) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for page in range(1, 51):
            data = self._get_json("/api/report/recipients", {"bulk_id": message_id, "page": page, "per_page": 100}).get("data")
            items = data if isinstance(data, list) else next((v for v in (data or {}).values() if isinstance(v, list)), [])
            for item in items:
                if not isinstance(item, dict):
                    continue
                mobile = next(filter(None, (normalize_mobile(v) for k, v in item.items() if "id" not in k.lower())), None)
                status = _DELIVERY.get(item.get("message_status"))
                if mobile and status:
                    statuses[mobile] = status
            if len(items) < 100:
                break
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        meta = data.get("meta") or {}
        return " ".join(part for part in (flatten_errors(meta.get("message")), flatten_errors(meta.get("errors"))) if part)[:300]
```

---

## FILE: codal-sms-hub/backend/app/services/sms/kavenegar.py

```python
"""Kavenegar REST API (api.kavenegar.com/v1/{key}). Contract: https://kavenegar.com/rest.html"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from ...constants import LogStatus
from ...textutils import normalize_mobile
from .base import HTTPProvider, Pattern, Receipt, SendResult, SMSError, flatten_errors, json_object

_STATUS = {
    4: LogStatus.SENT,
    5: LogStatus.SENT,
    6: LogStatus.FAILED,
    10: LogStatus.DELIVERED,
    11: LogStatus.FAILED,
    13: LogStatus.CANCELLED,
    14: LogStatus.BLACKLIST,
}
_REFUSED = (LogStatus.FAILED, LogStatus.BLACKLIST, LogStatus.CANCELLED)


class Kavenegar(HTTPProvider):
    name = "kavenegar"
    label = "کاوه‌نگار"
    help = "کلید API را از پنل کاوه‌نگار، بخش «تنظیمات حساب» بگیرید."
    pattern_help = (
        "نام متغیرها فقط token، token2، token3، token10 و token20 است. "
        "مقدار token تا token3 نباید فاصله داشته باشد؛ برای متن چندکلمه‌ای token10 یا token20 را بگذارید."
    )
    max_recipients = 200

    def __init__(self, api_key: str, sender: str, **options: Any) -> None:
        super().__init__(f"https://api.kavenegar.com/v1/{quote(api_key, safe='')}", {}, **options)
        self._sender = sender

    def _parse(self, response: httpx.Response | SendResult) -> SendResult:
        if isinstance(response, SendResult):
            return response
        data = json_object(response)
        if (data.get("return") or {}).get("status") != 200:
            if response.status_code in (401, 403):
                return SendResult(False, error="کلید API کاوه‌نگار پذیرفته نشد.")
            return SendResult(False, error=self._message(data) or f"کاوه‌نگار با کد {response.status_code} پاسخ داد.")
        entries = data.get("entries") or []
        receipts = {}
        for entry in entries if isinstance(entries, list) else [entries]:
            mobile = normalize_mobile(entry.get("receptor"))
            if mobile:
                status = _STATUS.get(entry.get("status"), LogStatus.SENT)
                error = str(entry.get("statustext") or "") if status in _REFUSED else ""
                receipts[mobile] = Receipt(str(entry.get("messageid") or ""), status, error)
        return SendResult(True, receipts=receipts)

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {"receptor": ",".join(mobiles), "message": text, "sender": self._sender}
        return self._parse(self._post("/sms/send.json", payload, form=True))

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        payload = {"receptor": mobile, "template": pattern.code, **pattern.variables}
        return self._parse(self._post("/verify/lookup.json", payload, form=True))

    def balance(self) -> str:
        entry = self._get_json("/account/info.json").get("entries") or {}
        if "remaincredit" not in entry:
            raise SMSError("پاسخ موجودی کاوه‌نگار قابل خواندن نبود.")
        return f"{int(entry['remaincredit']):,} ریال"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        mobiles = {message_id: mobile for mobile, message_id in messages.items()}
        ids, statuses = list(mobiles), {}
        for start in range(0, len(ids), 200):
            data = self._get_json("/sms/status.json", {"messageid": ",".join(ids[start : start + 200])})
            for entry in data.get("entries") or []:
                mobile, status = mobiles.get(str(entry.get("messageid"))), _STATUS.get(entry.get("status"))
                if mobile and status:
                    statuses[mobile] = status
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        return flatten_errors((data.get("return") or {}).get("message"))[:300]
```

---

## FILE: codal-sms-hub/backend/app/services/sms/melipayamak.py

```python
"""Melipayamak REST API (rest.payamak-panel.com), also used by Farapayamak panels.

Contract: https://github.com/Melipayamak/melipayamak-python/blob/master/melipayamak/sms/rest.py
"""
from __future__ import annotations

from typing import Any

import httpx

from .base import HTTPProvider, Pattern, SendResult, SMSError, flatten_errors, json_object

_ERRORS = {
    "0": "نام کاربری یا رمز پنل پیامک درست نیست.",
    "2": "اعتبار پنل پیامک کافی نیست.",
    "3": "محدودیت ارسال روزانه‌ی پنل پیامک پر شده است.",
    "4": "محدودیت حجم ارسال پنل پیامک پر شده است.",
    "5": "شماره‌ی خط فرستنده معتبر نیست.",
    "6": "پنل پیامک در حال به‌روزرسانی است.",
    "7": "متن پیامک کلمه‌ی فیلترشده دارد.",
    "9": "با خط عمومی نمی‌توان از وب‌سرویس ارسال کرد.",
    "10": "حساب پنل پیامک غیرفعال است.",
    "12": "مدارک حساب پنل پیامک کامل نیست.",
}


class MeliPayamak(HTTPProvider):
    name = "melipayamak"
    label = "ملی‌پیامک / فراپیامک"
    key_label = "رمز پنل یا کلید API"
    needs_username = True
    help = "نام کاربری و رمز همان پنل پیامک است. گزارش تحویل را در خود پنل ببینید."
    pattern_help = "کد پترن همان «کد متن» خط خدماتی است و مقدارها به همان ترتیبی که اینجا نوشته‌اید جای {0} و {1} و ... می‌نشینند."
    max_recipients = 100
    supports_delivery = False

    def __init__(self, api_key: str, sender: str, username: str = "", **options: Any) -> None:
        super().__init__("https://rest.payamak-panel.com/api/SendSMS", {}, **options)
        self._sender = sender
        self._login = {"username": username, "password": api_key}

    def _parse(self, response: httpx.Response | SendResult) -> SendResult:
        if isinstance(response, SendResult):
            return response
        data = json_object(response)
        value, state = str(data.get("Value") or "").strip(), str(data.get("RetStatus") or "0")
        # Success is RetStatus 1 with a long message id; a short number is an error code.
        if response.status_code < 400 and state == "1" and len(value) > 5:
            return SendResult(True, message_id=value[:80])
        code = state if state != "1" else value
        return SendResult(False, error=_ERRORS.get(code) or self._message(data) or f"ملی‌پیامک پیام را نپذیرفت (کد {code}).")

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {**self._login, "to": ",".join(mobiles), "from": self._sender, "text": text, "isFlash": "false"}
        return self._parse(self._post("/SendSMS", payload, form=True))

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        values = ";".join(value.replace(";", " ") for value in pattern.variables.values())
        payload = {**self._login, "to": mobile, "text": values, "bodyId": pattern.code}
        return self._parse(self._post("/BaseServiceNumber", payload, form=True))

    def balance(self) -> str:
        response = self._post("/GetCredit", dict(self._login), form=True)
        if isinstance(response, SendResult):
            raise SMSError(response.error)
        data = json_object(response)
        try:
            if str(data.get("RetStatus")) != "1":
                raise ValueError
            return f"{float(data['Value']):,.0f} (واحد طبق پنل شما)"
        except (KeyError, TypeError, ValueError):
            raise SMSError(_ERRORS["0"]) from None

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        return {}

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        return flatten_errors(data.get("StrRetStatus"))[:300]
```

---

## FILE: codal-sms-hub/backend/app/services/sms/sandbox.py

```python
from __future__ import annotations

import itertools
import time

from .base import Pattern, SendResult, SMSProvider

_counter = itertools.count(1)


class SandboxSMS(SMSProvider):
    """Accepts everything and sends nothing, so the whole flow can be tried without credit."""

    name = "sandbox"
    label = "حالت تست"
    idempotent = True
    supports_delivery = False

    def _accept(self) -> SendResult:
        return SendResult(True, message_id=f"TEST-{int(time.time())}-{next(_counter)}")

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        return self._accept()

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        return self._accept()

    def balance(self) -> str:
        return "حالت تست (بدون مصرف شارژ)"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        return {}
```

---

## FILE: codal-sms-hub/backend/app/services/sms/smsir.py

```python
"""SMS.ir REST API v1. Contract: https://sms.ir/rest-api/"""
from __future__ import annotations

from typing import Any

import httpx

from ...constants import LogStatus
from ...textutils import normalize_mobile, to_en_digits
from .base import HTTPProvider, Pattern, Receipt, SendResult, SMSError, flatten_errors, json_object

_DELIVERY = {
    1: LogStatus.DELIVERED,
    2: LogStatus.FAILED,
    3: LogStatus.SENT,
    4: LogStatus.FAILED,
    5: LogStatus.SENT,
    6: LogStatus.FAILED,
    7: LogStatus.BLACKLIST,
}


class SMSIr(HTTPProvider):
    name = "smsir"
    label = "SMS.ir"
    help = "کلید را از پنل SMS.ir، بخش «برنامه‌نویسان» بگیرید."
    pattern_help = (
        "کد پترن همان شناسه‌ی عددی قالب است و نام هر متغیر باید با نام آن در قالب (بدون #) یکی باشد. "
        "هر مقدار حداکثر ۲۵ نویسه می‌پذیرد."
    )
    max_recipients = 100

    def __init__(self, api_key: str, sender: str, **options: Any) -> None:
        super().__init__("https://api.sms.ir/v1", {"X-API-KEY": api_key}, **options)
        self._sender = "".join(ch for ch in to_en_digits(sender) if ch.isdigit())

    def _body(self, response: httpx.Response | SendResult) -> dict[str, Any] | SendResult:
        if isinstance(response, SendResult):
            return response
        data = json_object(response)
        if response.status_code == 401:
            return SendResult(False, error="کلید API پنل SMS.ir پذیرفته نشد.")
        if response.status_code >= 400 or data.get("status") != 1:
            return SendResult(False, error=self._message(data) or f"SMS.ir با کد {response.status_code} پاسخ داد.")
        return data.get("data") if isinstance(data.get("data"), dict) else {}

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {"lineNumber": int(self._sender or 0), "messageText": text, "mobiles": mobiles, "sendDateTime": None}
        body = self._body(self._post("/send/bulk", payload))
        if isinstance(body, SendResult):
            return body
        pack = str(body.get("packId") or "")
        receipts = {}
        # Ids come in the order of the numbers: 0 is a blacklisted number, null an invalid one.
        for mobile, message_id in zip(mobiles, body.get("messageIds") or []):
            if message_id == 0:
                receipts[mobile] = Receipt(pack, LogStatus.BLACKLIST, "این شماره در لیست سیاه مخابرات است.")
            elif message_id is None:
                receipts[mobile] = Receipt(pack, LogStatus.FAILED, "پنل پیامک این شماره یا متن را نپذیرفت.")
        return SendResult(True, message_id=pack, receipts=receipts)

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        if not pattern.code.isdigit():
            return SendResult(False, error="کد پترن SMS.ir باید عددی باشد (شناسه‌ی قالب).")
        parameters = [{"name": name, "value": value} for name, value in pattern.variables.items()]
        payload = {"mobile": mobile, "templateId": int(pattern.code), "parameters": parameters}
        body = self._body(self._post("/send/verify", payload))
        return body if isinstance(body, SendResult) else SendResult(True, message_id=str(body.get("messageId") or ""))

    def balance(self) -> str:
        credit = self._get_json("/credit").get("data")
        if not isinstance(credit, (int, float)):
            raise SMSError("پاسخ موجودی SMS.ir قابل خواندن نبود.")
        return f"{credit:,.0f} پیامک"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        statuses = {}
        for message_id in dict.fromkeys(messages.values()):
            # A pack id is a GUID; a pattern send has a plain number.
            data = self._get_json(f"/send/{message_id}" if message_id.isdigit() else f"/send/pack/{message_id}").get("data")
            for item in data if isinstance(data, list) else [data or {}]:
                mobile, status = normalize_mobile(item.get("mobile")), _DELIVERY.get(item.get("deliveryState"))
                if mobile and status:
                    statuses[mobile] = status
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        return flatten_errors(data.get("message"))[:300]
```

---

## FILE: codal-sms-hub/backend/app/services/telegram.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/services/templates.py

```python
"""SMS and Telegram templates with Persian placeholders such as {نماد}."""
from __future__ import annotations

import re
from typing import Any

from ..constants import CATEGORY_SMS
from ..textutils import apply_digits, clean_text, finalize_sms
from .codal_client import short_link

PLACEHOLDERS = {
    "نماد": "نماد بورسی",
    "شرکت": "نام شرکت",
    "دسته": "دسته‌بندی کوتاه اطلاعیه",
    "عنوان": "عنوان کامل اطلاعیه در کدال",
    "رویداد": "شرح ساده‌ی رویداد (مناسب سهامداران)",
    "نکته": "مهم‌ترین داده‌ی استخراج‌شده (سود، درصد و ...)",
    "مبلغ": "مبلغ یا درصد همراه با برچسب آن",
    "تاریخ_رویداد": "تاریخ برگزاری یا شروع",
    "تاریخ_پایان": "تاریخ پایان مهلت",
    "زمان_و_مکان": "ساعت و محل برگزاری",
    "تاریخ_انتشار": "تاریخ و ساعت انتشار در کدال",
    "کد_رهگیری": "کد رهگیری کدال",
    "لینک": "لینک اطلاعیه در کدال",
}
_PLACEHOLDER = re.compile(r"\{\s*([^{}\n]+?)\s*\}")


class TemplateError(ValueError):
    pass


def validate_template(template: str) -> None:
    unknown = sorted({name for name in _PLACEHOLDER.findall(template) if name not in PLACEHOLDERS})
    if unknown:
        raise TemplateError("این متغیرها شناخته‌شده نیستند: " + "، ".join("{" + name + "}" for name in unknown))
    if not template.strip():
        raise TemplateError("قالب نمی‌تواند خالی باشد.")


def render(template: str, values: dict[str, str]) -> str:
    """Fill a template. A line whose placeholders are all empty disappears, label included."""
    lines = []
    for line in template.replace("\r\n", "\n").split("\n"):
        names = _PLACEHOLDER.findall(line)
        if names and not any(values.get(name) for name in names):
            continue
        filled = _PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), line)
        if not all(values.get(name) for name in names):  # tidy the separators around the gap
            filled = re.sub(r"(?:\s*[|،:-]\s*)+$", "", re.sub(r"\(\s*\)", "", filled))
        lines.append(filled.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def template_values(announcement: Any, fields: dict[str, Any] | None = None) -> dict[str, str]:
    """Placeholder values of one announcement."""
    data = fields if fields is not None else (announcement.extracted or {})
    amount, label = data.get("amount_or_percent") or "", data.get("amount_label") or ""
    if amount and label:
        amount = f"{label} {amount}" if amount.startswith("از ") else f"{label}: {amount}"
    values = {
        "نماد": announcement.symbol,
        "شرکت": announcement.company_name,
        "دسته": CATEGORY_SMS.get(announcement.category, CATEGORY_SMS["other"]),
        "عنوان": announcement.title,
        "رویداد": data.get("event") or announcement.title,
        "نکته": data.get("key_fact") or "",
        "مبلغ": amount,
        "تاریخ_رویداد": data.get("event_date") or "",
        "تاریخ_پایان": data.get("event_end_date") or "",
        "زمان_و_مکان": data.get("event_time_location") or "",
        "تاریخ_انتشار": (announcement.publish_datetime or "")[:16],
        "کد_رهگیری": str(announcement.tracing_no),
        "لینک": short_link(announcement.codal_url) if announcement.codal_url else "",
    }
    return {key: " ".join(clean_text(value).split()) for key, value in values.items()}


def render_sms(template: str, announcement: Any, audience: str, digits: str, fields: dict[str, Any] | None = None) -> str:
    return finalize_sms(render(template, template_values(announcement, fields)), audience, digits)


def render_telegram(template: str, announcement: Any) -> str:
    values = template_values(announcement)
    values["لینک"] = announcement.codal_url
    # Persian digits everywhere except inside the link line.
    text = render(template, values)
    return "\n".join(line if "http" in line else apply_digits(line, "fa") for line in text.split("\n"))[:4000]


def parse_pattern_vars(spec: str) -> dict[str, str]:
    """'name={نماد}' lines -> {'name': '{نماد}'}."""
    result = {}
    for line in spec.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            continue
        name, separator, template = line.partition("=")
        if not separator or not re.fullmatch(r"[\w-]+", name.strip()):
            raise TemplateError(f"این سطر متغیر پترن درست نیست: «{line.strip()}»")
        validate_template(template)
        result[name.strip()] = template.strip()
    return result


def render_pattern_vars(spec: str, announcement: Any, audience: str, digits: str) -> dict[str, str]:
    values = template_values(announcement)
    rendered = {}
    for name, template in parse_pattern_vars(spec).items():
        text = _PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), template)
        # Gateways reject empty variables.
        rendered[name] = finalize_sms(text, audience, digits) or "-"
    return rendered
```

---

## FILE: codal-sms-hub/backend/app/settings_store.py

```python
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
```

---

## FILE: codal-sms-hub/backend/app/textutils.py

```python
"""Persian text helpers: letter/digit normalisation, mobile numbers, SMS page counting."""
from __future__ import annotations

import re
import unicodedata

ZWNJ = "\u200c"
_EN = "0123456789"
_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_TO_EN = str.maketrans(_FA + _AR, _EN * 2)
_TO_FA = str.maketrans(_EN + _AR, _FA * 2)

# Invisible marks that break comparisons (ZWNJ is meaningful in Persian and is kept here).
_INVISIBLE = "\u0640\ufeff\u200b\u200d\u200e\u200f\u00ad\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
_LETTERS = str.maketrans(
    {"ي": "ی", "ى": "ی", "ك": "ک", "\u00a0": " ", "\u202f": " ", "\u2007": " ", **{c: None for c in _INVISIBLE}}
)
_DIACRITICS = re.compile("[\u064b-\u0652\u0670]")
_SPACES = re.compile(r"[^\S\n]+")
_BLANK_LINES = re.compile(r" ?\n[\n ]*")

URL_RE = re.compile(r"(?:https?://|www\.|codal\.ir/)\S+|\b[\w.-]+\.(?:ir|com|net|org|me)/\S*", re.IGNORECASE)


def to_en_digits(text: str) -> str:
    return text.translate(_TO_EN)


def to_fa_digits(text: str) -> str:
    return text.translate(_TO_FA)


def clean_text(text: str | None) -> str:
    """Canonical Persian letters, no invisible marks, single spaces. Safe for display."""
    if not text:
        return ""
    text = _SPACES.sub(" ", str(text).replace("\r\n", "\n").replace("\r", "\n").translate(_LETTERS))
    return _BLANK_LINES.sub("\n", text).strip()


def match_text(text: str | None) -> str:
    """Aggressive normalisation used only for matching: English digits, ZWNJ as a space,
    one spelling for «هیئت/هیأت/هیات» and for hamza variants."""
    text = clean_text(unicodedata.normalize("NFKC", text or ""))
    text = _DIACRITICS.sub("", text).translate(_TO_EN).replace(ZWNJ, " ")
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "ٱ": "ا", "ة": "ه", "ۀ": "ه", "ؤ": "و", "٪": "%", "٫": ".", "٬": ","}))
    text = re.sub(r"هی[ئای]ت", "هیات", text)
    text = re.sub(r"(?<=\d)،(?=\d{3}(?!\d))", ",", text)  # «۱،۵۰۰» with a Persian comma
    return _SPACES.sub(" ", text)


def symbol_key(symbol: str | None) -> str:
    """Key for comparing ticker symbols regardless of Arabic/Persian letters and spacing."""
    return re.sub(r"\s+", "", clean_text(symbol).replace(ZWNJ, ""))


def persian_letter_count(text: str) -> int:
    return len(re.findall("[\u0621-\u06cc]", text))


def normalize_mobile(value: object) -> str | None:
    """Return an Iranian mobile number as 09xxxxxxxxx, or None when it is not one."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    raw = re.sub(r"\.0+$", "", to_en_digits(str(value)).strip())
    for candidate in [raw, *re.split(r"[,،;/\\|\n]+|\s-\s", raw)]:
        match = re.fullmatch(r"(?:00)?(?:98)?0?(9\d{9})", re.sub(r"\D", "", candidate))
        if match:
            return "0" + match.group(1)
    return None


def mask_mobile(mobile: str) -> str:
    return f"{mobile[:4]}***{mobile[-4:]}" if len(mobile) >= 9 else mobile


def sms_info(text: str) -> dict[str, int]:
    """Persian SMS are UCS-2: 70 characters fit in one page, 67 per page once it is split."""
    length = len(text.encode("utf-16-le")) // 2
    if length == 0:
        return {"chars": 0, "pages": 0, "per_page": 70, "remaining": 70}
    if length <= 70:
        return {"chars": length, "pages": 1, "per_page": 70, "remaining": 70 - length}
    pages = -(-length // 67)
    return {"chars": length, "pages": pages, "per_page": 67, "remaining": pages * 67 - length}


def has_url(text: str) -> bool:
    return bool(URL_RE.search(text))


def apply_digits(text: str, digits: str) -> str:
    """Localise digits. A text holding a link always gets English digits: the SMS gateway rewrites
    digits for the whole message, and Persian digits inside a URL would break it."""
    if digits == "en" or has_url(text):
        return to_en_digits(text)
    return to_fa_digits(text)


def finalize_sms(text: str, audience: str, digits: str) -> str:
    """Last step before an SMS is stored, previewed or sent, so all three are identical."""
    text = clean_text(text)
    if audience == "shareholder":
        # Many basic phones draw ZWNJ as an empty box.
        text = _SPACES.sub(" ", text.replace(ZWNJ, " "))
    return apply_digits(text, digits)
```

---

## FILE: codal-sms-hub/backend/app/timeutils.py

```python
"""UTC storage, Tehran/Jalali display."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import jdatetime

from .textutils import to_en_digits

TEHRAN = ZoneInfo("Asia/Tehran")
_DATE = re.compile(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})")


def utcnow() -> datetime:
    """Naive UTC, which is what every DateTime column stores."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def tehran_now() -> datetime:
    return datetime.now(TEHRAN)


def to_jalali(value: datetime | None, with_time: bool = True) -> str | None:
    if value is None:
        return None
    local = value.replace(tzinfo=timezone.utc).astimezone(TEHRAN)
    day = jdatetime.date.fromgregorian(date=local.date())
    text = f"{day.year:04d}/{day.month:02d}/{day.day:02d}"
    return f"{text} {local:%H:%M}" if with_time else text


def jalali_today(offset_days: int = 0) -> str:
    day = jdatetime.date.fromgregorian(date=tehran_now().date() + timedelta(days=offset_days))
    return f"{day.year:04d}/{day.month:02d}/{day.day:02d}"


def jalali_to_gregorian(text: str) -> date | None:
    match = _DATE.fullmatch(to_en_digits(text or "").strip())
    if not match:
        return None
    try:
        return jdatetime.date(*map(int, match.groups())).togregorian()
    except ValueError:
        return None


def normalize_jalali(text: str | None) -> str | None:
    """'۱۴۰۵/۹/۵' -> '1405/09/05'; None for an empty or impossible date."""
    text = to_en_digits(text or "").strip()
    if not text or jalali_to_gregorian(text) is None:
        return None
    year, month, day = map(int, _DATE.fullmatch(text).groups())
    return f"{year:04d}/{month:02d}/{day:02d}"


def parse_publish_datetime(text: str | None) -> tuple[str, datetime | None]:
    """Codal's '۱۴۰۵/۰۷/۰۷ ۱۸:۱۷:۴۴' -> (normalised string, naive UTC)."""
    text = to_en_digits(text or "").strip()
    day_text, _, time_text = text.partition(" ")
    day = normalize_jalali(day_text)
    if day is None:
        return text, None
    parts = [int(p) for p in re.findall(r"\d+", time_text)[:3]] + [0, 0, 0]
    try:
        clock = time(parts[0], parts[1], parts[2])
    except ValueError:
        clock = time(0, 0)
    local = datetime.combine(jalali_to_gregorian(day), clock, tzinfo=TEHRAN)
    return f"{day} {clock:%H:%M:%S}", local.astimezone(timezone.utc).replace(tzinfo=None)


def jalali_day_bounds_utc(from_date: str | None, to_date: str | None) -> tuple[datetime | None, datetime | None]:
    """UTC [start, end) covering whole Tehran days, for filtering stored timestamps."""

    def start_of(day: date) -> datetime:
        return datetime.combine(day, time(0), tzinfo=TEHRAN).astimezone(timezone.utc).replace(tzinfo=None)

    first = jalali_to_gregorian(from_date) if from_date else None
    last = jalali_to_gregorian(to_date) if to_date else None
    return (start_of(first) if first else None, start_of(last + timedelta(days=1)) if last else None)


def today_start_utc() -> datetime:
    today = datetime.combine(tehran_now().date(), time(0), tzinfo=TEHRAN)
    return today.astimezone(timezone.utc).replace(tzinfo=None)
```

---

## FILE: codal-sms-hub/backend/requirements.txt

```text
fastapi==0.115.11
starlette==0.46.1
uvicorn==0.32.0
python-multipart==0.0.20
pydantic==2.7.1
SQLAlchemy==2.0.40
psycopg2-binary==2.9.10
httpx[socks]==0.28.1
beautifulsoup4==4.12.3
lxml==6.1.3
pypdf==6.16.1
pdfplumber==0.11.9
openpyxl==3.1.5
jdatetime==5.2.0
APScheduler==3.11.0
PyJWT==2.14.0
bcrypt==4.1.3
python-dotenv==1.2.2
tzdata==2026.6
```