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
