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
