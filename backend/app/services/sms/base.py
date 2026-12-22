"""The interface every SMS gateway implements."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from ...constants import LogStatus

logger = logging.getLogger(__name__)
RETRIES = 3


@dataclass(frozen=True)
class Receipt:
    """What a gateway said about one recipient of a request."""

    message_id: str = ""
    status: str = LogStatus.SENT
    error: str = ""


@dataclass(frozen=True)
class SendResult:
    ok: bool
    message_id: str = ""
    error: str = ""
    # Filled by gateways that answer per recipient; overrides message_id for those numbers.
    receipts: dict[str, Receipt] = field(default_factory=dict)
    # The request may have been accepted although no answer arrived. Never resent automatically.
    uncertain: bool = False


@dataclass(frozen=True)
class Pattern:
    """A pre-approved template, needed for service lines (خط خدماتی)."""

    code: str
    variables: dict[str, str] = field(default_factory=dict)


class SMSProvider(ABC):
    name: str
    label: str = ""
    # Shown in the settings form of this gateway.
    key_label = "کلید API"
    needs_username = False
    help = ""
    pattern_help = ""
    max_recipients = 1000
    supports_delivery = True
    # True when repeating a request with the same key cannot send or charge twice.
    idempotent = False

    @abstractmethod
    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        """One text to many numbers in a single request."""

    @abstractmethod
    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        """An approved pattern to one number."""

    @abstractmethod
    def balance(self) -> str:
        """Human-readable credit; raises SMSError when the credentials do not work."""

    @abstractmethod
    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        """{mobile: message id} of earlier sends -> {mobile: latest LogStatus}."""

    def send_single(self, mobile: str, text: str, key: str, pattern: Pattern | None = None) -> SendResult:
        return self.send_pattern(mobile, pattern, key) if pattern else self.send_bulk([mobile], text, key)


class SMSError(Exception):
    """Message is Persian and safe to show."""


class HTTPProvider(SMSProvider):
    """Shared request/retry logic of the HTTP gateways."""

    def __init__(
        self,
        base_url: str,
        headers: dict[str, str],
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Accept": "application/json", **headers},
            timeout=httpx.Timeout(30, connect=10),
            transport=transport,
        )
        self._sleep = sleep

    def _post(
        self, path: str, payload: dict[str, Any], headers: dict[str, str] | None = None, form: bool = False
    ) -> httpx.Response | SendResult:
        """POST with retries; returns the response, or a failed SendResult when there was none."""
        error, uncertain = "ارتباط با سامانه‌ی پیامک برقرار نشد.", False
        for attempt in range(RETRIES):
            if attempt:
                self._sleep(2.0**attempt)
            try:
                response = self._http.post(path, headers=headers, **{"data" if form else "json": payload})
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue  # nothing was sent, so trying again is safe
            except httpx.RequestError as exc:
                logger.warning("%s request failed: %s", self.name, type(exc).__name__)
                error, uncertain = "پاسخ سامانه‌ی پیامک نرسید؛ نتیجه‌ی ارسال نامشخص است.", True
            else:
                if response.status_code == 429:
                    error = "سامانه‌ی پیامک تعداد درخواست‌ها را محدود کرده است."
                    continue
                if response.status_code < 500:
                    return response
                error, uncertain = f"خطای سرور سامانه‌ی پیامک (کد {response.status_code}).", True
            if not self.idempotent:
                break  # the message may already be on its way; repeating could send it twice
        return SendResult(False, error=error, uncertain=uncertain)

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = self._http.get(path, params=params)
        except httpx.RequestError:
            raise SMSError("ارتباط با سامانه‌ی پیامک برقرار نشد.") from None
        if response.status_code in (401, 403):
            raise SMSError("کلید API پذیرفته نشد.")
        data = json_object(response)
        if response.status_code >= 400:
            raise SMSError(self._message(data) or f"سامانه‌ی پیامک با کد {response.status_code} پاسخ داد.")
        return data

    @staticmethod
    @abstractmethod
    def _message(data: dict[str, Any]) -> str:
        """The gateway's own error text."""


def json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def flatten_errors(value: Any) -> str:
    """{'text': ['too short']} or nested lists -> 'too short'."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return " ".join(filter(None, (flatten_errors(item) for item in value)))
    return str(value) if value not in (None, "") else ""
