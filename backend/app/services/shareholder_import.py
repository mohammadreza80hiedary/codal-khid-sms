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
        try:
            yield from book.worksheets[0].iter_rows(max_row=MAX_ROWS, values_only=True)
        finally:
            book.close()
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
