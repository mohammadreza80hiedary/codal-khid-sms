"""UTC storage, Tehran/Jalali display."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import jdatetime

from .textutils import to_en_digits

TEHRAN = ZoneInfo("Asia/Tehran")
_DATE = re.compile(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})")


def utcnow() -> datetime:
    """Naive UTC, which is what every DateTime column stores."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def tehran_now() -> datetime:
    return datetime.now(TEHRAN)


def to_jalali(value: datetime | None, with_time: bool = True) -> str | None:
    if value is None:
        return None
    local = value.replace(tzinfo=timezone.utc).astimezone(TEHRAN)
    day = jdatetime.date.fromgregorian(date=local.date())
    text = f"{day.year:04d}/{day.month:02d}/{day.day:02d}"
    return f"{text} {local:%H:%M}" if with_time else text


def jalali_today(offset_days: int = 0) -> str:
    day = jdatetime.date.fromgregorian(date=tehran_now().date() + timedelta(days=offset_days))
    return f"{day.year:04d}/{day.month:02d}/{day.day:02d}"


def jalali_to_gregorian(text: str) -> date | None:
    match = _DATE.fullmatch(to_en_digits(text or "").strip())
    if not match:
        return None
    try:
        return jdatetime.date(*map(int, match.groups())).togregorian()
    except ValueError:
        return None


def normalize_jalali(text: str | None) -> str | None:
    """'۱۴۰۵/۹/۵' -> '1405/09/05'; None for an empty or impossible date."""
    text = to_en_digits(text or "").strip()
    if not text or jalali_to_gregorian(text) is None:
        return None
    year, month, day = map(int, _DATE.fullmatch(text).groups())
    return f"{year:04d}/{month:02d}/{day:02d}"


def parse_publish_datetime(text: str | None) -> tuple[str, datetime | None]:
    """Codal's '۱۴۰۵/۰۷/۰۷ ۱۸:۱۷:۴۴' -> (normalised string, naive UTC)."""
    text = to_en_digits(text or "").strip()
    day_text, _, time_text = text.partition(" ")
    day = normalize_jalali(day_text)
    if day is None:
        return text, None
    parts = [int(p) for p in re.findall(r"\d+", time_text)[:3]] + [0, 0, 0]
    try:
        clock = time(parts[0], parts[1], parts[2])
    except ValueError:
        clock = time(0, 0)
    local = datetime.combine(jalali_to_gregorian(day), clock, tzinfo=TEHRAN)
    return f"{day} {clock:%H:%M:%S}", local.astimezone(timezone.utc).replace(tzinfo=None)


def jalali_day_bounds_utc(from_date: str | None, to_date: str | None) -> tuple[datetime | None, datetime | None]:
    """UTC [start, end) covering whole Tehran days, for filtering stored timestamps."""

    def start_of(day: date) -> datetime:
        return datetime.combine(day, time(0), tzinfo=TEHRAN).astimezone(timezone.utc).replace(tzinfo=None)

    first = jalali_to_gregorian(from_date) if from_date else None
    last = jalali_to_gregorian(to_date) if to_date else None
    return (start_of(first) if first else None, start_of(last + timedelta(days=1)) if last else None)


def today_start_utc() -> datetime:
    today = datetime.combine(tehran_now().date(), time(0), tzinfo=TEHRAN)
    return today.astimezone(timezone.utc).replace(tzinfo=None)
