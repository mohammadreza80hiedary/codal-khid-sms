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
