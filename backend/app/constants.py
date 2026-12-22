"""Codes stored in the DB and the Persian labels that belong to them."""
from typing import Literal

SmsProviderName = Literal["farazsms", "ippanel", "kavenegar", "smsir", "melipayamak"]

CATEGORIES = {
    "assembly": "مجمع عمومی",
    "dps": "سود تقسیمی (DPS)",
    "capital": "افزایش سرمایه",
    "financial": "صورت‌های مالی و گزارش ماهانه",
    "disclosure": "شفاف‌سازی، قرارداد و تغییر هیئت‌مدیره",
    "other": "سایر اطلاعیه‌ها",
}

# Shorter labels for SMS, where every 67 characters cost one more page.
CATEGORY_SMS = {
    "assembly": "مجمع عمومی",
    "dps": "سود سهام",
    "capital": "افزایش سرمایه",
    "financial": "گزارش مالی",
    "disclosure": "افشا و شفاف‌سازی",
    "other": "اطلاعیه",
}


class AnnouncementStatus:
    ARCHIVED = "archived"  # not meant for shareholders (CEO-only symbols)
    PENDING = "pending_approval"
    REVIEW = "needs_review"
    SENDING = "sending"
    PARTIAL = "partially_sent"
    SENT = "sent"
    REJECTED = "rejected"

    QUEUE = (PENDING, REVIEW, PARTIAL, SENDING)
    APPROVABLE = (PENDING, REVIEW, PARTIAL)


class Channel:
    VIP = "vip"
    SHAREHOLDER = "shareholder"
    TELEGRAM = "telegram"
    TEST = "test"


class DispatchStatus:
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"

    ACTIVE = (QUEUED, RUNNING)


class LogStatus:
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    BLACKLIST = "blacklist"
    UNKNOWN = "unknown"  # timed out: the gateway may or may not have accepted it
    CANCELLED = "cancelled"

    OK = (SENT, DELIVERED)
