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
