from __future__ import annotations

import itertools
import time

from .base import Pattern, SendResult, SMSProvider

_counter = itertools.count(1)


class SandboxSMS(SMSProvider):
    """Accepts everything and sends nothing, so the whole flow can be tried without credit."""

    name = "sandbox"
    label = "حالت تست"
    idempotent = True
    supports_delivery = False

    def _accept(self) -> SendResult:
        return SendResult(True, message_id=f"TEST-{int(time.time())}-{next(_counter)}")

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        return self._accept()

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        return self._accept()

    def balance(self) -> str:
        return "حالت تست (بدون مصرف شارژ)"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        return {}
