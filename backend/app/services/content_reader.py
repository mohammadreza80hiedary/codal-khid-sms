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
