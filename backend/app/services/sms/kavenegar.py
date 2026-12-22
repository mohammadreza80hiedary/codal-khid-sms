"""Kavenegar REST API (api.kavenegar.com/v1/{key}). Contract: https://kavenegar.com/rest.html"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from ...constants import LogStatus
from ...textutils import normalize_mobile
from .base import HTTPProvider, Pattern, Receipt, SendResult, SMSError, flatten_errors, json_object

_STATUS = {
    4: LogStatus.SENT,
    5: LogStatus.SENT,
    6: LogStatus.FAILED,
    10: LogStatus.DELIVERED,
    11: LogStatus.FAILED,
    13: LogStatus.CANCELLED,
    14: LogStatus.BLACKLIST,
}
_REFUSED = (LogStatus.FAILED, LogStatus.BLACKLIST, LogStatus.CANCELLED)


class Kavenegar(HTTPProvider):
    name = "kavenegar"
    label = "کاوه‌نگار"
    help = "کلید API را از پنل کاوه‌نگار، بخش «تنظیمات حساب» بگیرید."
    pattern_help = (
        "نام متغیرها فقط token، token2، token3، token10 و token20 است. "
        "مقدار token تا token3 نباید فاصله داشته باشد؛ برای متن چندکلمه‌ای token10 یا token20 را بگذارید."
    )
    max_recipients = 200

    def __init__(self, api_key: str, sender: str, **options: Any) -> None:
        super().__init__(f"https://api.kavenegar.com/v1/{quote(api_key, safe='')}", {}, **options)
        self._sender = sender

    def _parse(self, response: httpx.Response | SendResult) -> SendResult:
        if isinstance(response, SendResult):
            return response
        data = json_object(response)
        if (data.get("return") or {}).get("status") != 200:
            if response.status_code in (401, 403):
                return SendResult(False, error="کلید API کاوه‌نگار پذیرفته نشد.")
            return SendResult(False, error=self._message(data) or f"کاوه‌نگار با کد {response.status_code} پاسخ داد.")
        entries = data.get("entries") or []
        receipts = {}
        for entry in entries if isinstance(entries, list) else [entries]:
            mobile = normalize_mobile(entry.get("receptor"))
            if mobile:
                status = _STATUS.get(entry.get("status"), LogStatus.SENT)
                error = str(entry.get("statustext") or "") if status in _REFUSED else ""
                receipts[mobile] = Receipt(str(entry.get("messageid") or ""), status, error)
        return SendResult(True, receipts=receipts)

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {"receptor": ",".join(mobiles), "message": text, "sender": self._sender}
        return self._parse(self._post("/sms/send.json", payload, form=True))

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        payload = {"receptor": mobile, "template": pattern.code, **pattern.variables}
        return self._parse(self._post("/verify/lookup.json", payload, form=True))

    def balance(self) -> str:
        entry = self._get_json("/account/info.json").get("entries") or {}
        if "remaincredit" not in entry:
            raise SMSError("پاسخ موجودی کاوه‌نگار قابل خواندن نبود.")
        return f"{int(entry['remaincredit']):,} ریال"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        mobiles = {message_id: mobile for mobile, message_id in messages.items()}
        ids, statuses = list(mobiles), {}
        for start in range(0, len(ids), 200):
            data = self._get_json("/sms/status.json", {"messageid": ",".join(ids[start : start + 200])})
            for entry in data.get("entries") or []:
                mobile, status = mobiles.get(str(entry.get("messageid"))), _STATUS.get(entry.get("status"))
                if mobile and status:
                    statuses[mobile] = status
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        return flatten_errors((data.get("return") or {}).get("message"))[:300]
