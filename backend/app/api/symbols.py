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
