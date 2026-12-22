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
