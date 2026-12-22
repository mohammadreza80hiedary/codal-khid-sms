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
    vip_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | created | off | too_old | no_recipient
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
