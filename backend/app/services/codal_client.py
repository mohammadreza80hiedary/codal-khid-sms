"""Client for Codal's public search API and its letter pages.

Observed behaviour this client is built around:
* results come newest first, 20 per page, and the API answers 429 when polled too fast;
* www.codal.ir shows a captcha page (HTTP 200) for a few minutes after many page views;
* PdfUrl is relative to the site root, not to /Reports/.
"""
from __future__ import annotations

import json
import logging
import random
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

import httpx

from ..config import config
from ..textutils import clean_text, symbol_key
from ..timeutils import normalize_jalali, parse_publish_datetime

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.6",
    "Referer": "https://codal.ir/",
}
PAGE_SIZE = 20
MAX_DOWNLOAD = 15 * 1024 * 1024


class CodalError(Exception):
    """Message is Persian and safe to show to the admin."""


class CodalBlocked(CodalError):
    """Rate limit or captcha: stop asking for a while."""


@dataclass(frozen=True)
class Letter:
    tracing_no: int
    symbol: str
    company_name: str
    title: str
    letter_code: str
    publish_datetime: str
    url: str
    pdf_url: str
    excel_url: str
    attachment_url: str

    @property
    def publish_date(self) -> str:
        """'1405/09/25', or '' when Codal sent no usable date."""
        return normalize_jalali(self.publish_datetime[:10]) or ""


def _absolute(value: Any) -> str:
    return urljoin(config.codal_site_url, str(value).strip()) if value else ""


def parse_letter(raw: dict[str, Any]) -> Letter | None:
    try:
        tracing_no = int(raw["TracingNo"])
    except (KeyError, TypeError, ValueError):
        return None
    return Letter(
        tracing_no=tracing_no,
        symbol=clean_text(raw.get("Symbol")),
        company_name=clean_text(raw.get("CompanyName")),
        title=clean_text(raw.get("Title")),
        letter_code=clean_text(raw.get("LetterCode")),
        publish_datetime=parse_publish_datetime(raw.get("PublishDateTime") or raw.get("SentDateTime"))[0],
        url=_absolute(raw.get("Url")),
        pdf_url=_absolute(raw.get("PdfUrl")) if raw.get("HasPdf", True) else "",
        excel_url=_absolute(raw.get("ExcelUrl")) if raw.get("HasExcel", True) else "",
        attachment_url=_absolute(raw.get("AttachmentUrl")) if raw.get("HasAttachment", True) else "",
    )


def short_link(url: str) -> str:
    """The shortest form of a letter's address that still identifies it, for SMS."""
    parts = urlsplit(url)
    serial = parse_qs(parts.query).get("LetterSerial")
    host = (parts.hostname or "").removeprefix("www.")
    return f"{host}{parts.path}?LetterSerial={quote(serial[0], safe='')}" if serial else url


def is_captcha(html: str) -> bool:
    head = html[:200_000]
    return "کد امنیتی" in head and ("تأیید کاربر" in head or "تایید کاربر" in head or "captcha" in head.lower())


class CodalClient:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        min_interval: float | None = None,
    ) -> None:
        options: dict[str, Any] = {"transport": transport} if transport else {"verify": config.codal_verify_ssl}
        if config.codal_proxy and not transport:
            options["proxy"] = config.codal_proxy
        self._http = httpx.Client(
            headers=HEADERS,
            timeout=httpx.Timeout(config.codal_timeout, connect=min(15.0, config.codal_timeout)),
            follow_redirects=True,
            **options,
        )
        self._sleep = sleep
        self._min_interval = config.codal_min_interval if min_interval is None else min_interval
        self._last_request = 0.0
        self._lock = threading.Lock()

    def __enter__(self) -> "CodalClient":
        return self

    def __exit__(self, *_exc: object) -> None:
        self._http.close()

    # --- HTTP -----------------------------------------------------------------------------------

    def _throttle(self) -> None:
        with self._lock:
            gap = self._min_interval * random.uniform(1.0, 1.4) - (time.monotonic() - self._last_request)
            if gap > 0:
                self._sleep(gap)
            self._last_request = time.monotonic()

    def _get(self, url: str, accept: str | None = None) -> tuple[bytes, str]:
        """GET with retries. Returns (body, content-type)."""
        error: CodalError = CodalError("ارتباط با کدال برقرار نشد.")
        for attempt in range(config.codal_retries + 1):
            self._throttle()
            retry_after = 0.0
            try:
                with self._http.stream("GET", url, headers={"Accept": accept} if accept else None) as response:
                    if response.status_code == 200:
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            body += chunk
                            if len(body) > MAX_DOWNLOAD:
                                raise CodalError("حجم فایل پیوست بیش از حد مجاز است.")
                        return bytes(body), response.headers.get("content-type", "")
                    status = response.status_code
                    if status == 429:
                        error = CodalBlocked("کدال تعداد درخواست‌ها را محدود کرده است؛ چند دقیقه‌ی دیگر دوباره تلاش کنید.")
                        retry_after = min(_seconds(response.headers.get("retry-after")) or 20.0, 60.0)
                    elif status >= 500:
                        error = CodalError(f"سرور کدال موقتاً پاسخ‌گو نیست (کد {status}).")
                    else:
                        raise CodalError(f"کدال درخواست را نپذیرفت (کد {status}).")
            except httpx.TimeoutException:
                error = CodalError("کدال در زمان مقرر پاسخ نداد.")
            except httpx.RequestError as exc:
                logger.warning("codal request failed: %s", type(exc).__name__)
                error = CodalError("ارتباط با کدال برقرار نشد.")
            if attempt < config.codal_retries:
                self._sleep(retry_after or (2**attempt) * 1.5 + random.uniform(0, 1))
        raise error

    # --- Search ---------------------------------------------------------------------------------

    def _search_page(self, symbol: str, from_date: str, to_date: str, page: int) -> dict[str, Any]:
        params = {
            "Audited": "true",
            "AuditorRef": "-1",
            "Category": "-1",
            "Childs": "true",
            "CompanyState": "-1",
            "CompanyType": "-1",
            "Consolidatable": "true",
            "FromDate": from_date,
            "IsNotAudited": "false",
            "Length": "-1",
            "LetterType": "-1",
            "Mains": "true",
            "NotAudited": "true",
            "NotConsolidatable": "true",
            "PageNumber": str(page),
            "Publisher": "false",
            "Symbol": symbol,
            "ToDate": to_date,
            "TracingNo": "-1",
            "search": "true",
        }
        query = urlencode({k: v for k, v in params.items() if v}, quote_via=quote)
        body, _ = self._get(f"{config.codal_search_url}?{query}", accept="application/json")
        try:
            data = json.loads(body.decode("utf-8-sig"))
        except ValueError:
            raise CodalBlocked("پاسخ جستجوی کدال قابل خواندن نبود (احتمالاً محدودیت موقت).") from None
        if not isinstance(data, dict) or not isinstance(data.get("Letters"), list):
            raise CodalError("ساختار پاسخ کدال تغییر کرده است.")
        if data.get("IsAttacker"):
            raise CodalBlocked("کدال تعداد درخواست‌ها را محدود کرده است؛ چند دقیقه‌ی دیگر دوباره تلاش کنید.")
        return data

    def letters(self, symbol: str, from_date: str, to_date: str, max_pages: int = 15) -> Iterator[Letter]:
        """All letters of one symbol published in [from_date, to_date], newest first."""
        # Codal stores Persian letters; the Arabic spelling is tried only when that finds nothing.
        variants = [symbol]
        arabic = symbol.replace("ی", "ي").replace("ک", "ك")
        if arabic != symbol:
            variants.append(arabic)
        for spelling in variants:
            found_any = False
            for page in range(1, max_pages + 1):
                data = self._search_page(spelling, from_date, to_date, page)
                letters = [letter for letter in map(parse_letter, data["Letters"]) if letter]
                found_any = found_any or bool(letters)
                for letter in letters:
                    if symbol_key(letter.symbol) != symbol_key(symbol):
                        continue
                    # Do not rely on the server alone for the range: a wrong range means wrong SMS.
                    if not letter.publish_date or from_date <= letter.publish_date <= to_date:
                        yield letter
                oldest = min((letter.publish_date for letter in letters if letter.publish_date), default="")
                if len(letters) < PAGE_SIZE or oldest < from_date or page * PAGE_SIZE >= int(data.get("Total") or 0):
                    break
            if found_any:
                return

    def ping(self, symbol: str, day: str) -> int:
        """Number of letters Codal reports for a symbol; used by the connection test."""
        return int(self._search_page(symbol, "", day, 1).get("Total") or 0)

    # --- Letter content -------------------------------------------------------------------------

    def page(self, url: str) -> str:
        body, content_type = self._get(url, accept="text/html,application/xhtml+xml")
        charset = "utf-8" if "charset=" not in content_type else content_type.split("charset=")[-1].split(";")[0].strip()
        try:
            html = body.decode(charset, errors="replace")
        except LookupError:
            html = body.decode("utf-8", errors="replace")
        if is_captcha(html):
            raise CodalBlocked("کدال برای نمایش اطلاعیه کد امنیتی خواست؛ متن بعداً دوباره خوانده می‌شود.")
        return html

    def file(self, url: str) -> bytes:
        body, content_type = self._get(url, accept="*/*")
        if "text/html" in content_type and is_captcha(body.decode("utf-8", errors="replace")):
            raise CodalBlocked("کدال برای دریافت فایل کد امنیتی خواست؛ متن بعداً دوباره خوانده می‌شود.")
        return body


def _seconds(value: str | None) -> float:
    try:
        return max(float(value or 0), 0.0)
    except ValueError:
        return 0.0
