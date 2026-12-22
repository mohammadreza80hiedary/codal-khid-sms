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
