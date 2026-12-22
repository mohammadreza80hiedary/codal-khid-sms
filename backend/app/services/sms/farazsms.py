"""Faraz SMS web service (api.iranpayamak.com).

Contract: https://docs.farazsms.com/openapi.json. Faraz SMS runs its own API today; accounts on an
IPPanel-based panel use ippanel.py instead.
"""
from __future__ import annotations

from typing import Any

import httpx

from ...config import config
from ...constants import LogStatus
from ...textutils import normalize_mobile
from .base import HTTPProvider, Pattern, SendResult, SMSError, flatten_errors, json_object

_REJECTED = {
    "insufficient-balance": "اعتبار پنل پیامک کافی نیست.",
    "rejected": "سامانه‌ی پیامک این پیام را رد کرد.",
    "cancelled": "ارسال در سامانه‌ی پیامک لغو شد.",
}
_DELIVERY = {
    "sent": LogStatus.SENT,
    "delivered": LogStatus.DELIVERED,
    "send-failure": LogStatus.FAILED,
    "delivery-failure": LogStatus.FAILED,
    "system-error": LogStatus.FAILED,
    "blacklist": LogStatus.BLACKLIST,
}


class FarazSMS(HTTPProvider):
    name = "farazsms"
    label = "فراز اس‌ام‌اس"
    help = "کلید را از پنل فراز اس‌ام‌اس، بخش «وب‌سرویس» بگیرید. شماره‌ی خط را همان‌طور که در پنل نوشته شده وارد کنید."
    pattern_help = "نام هر متغیر باید همان نامی باشد که بین دو علامت % در متن پترن نوشته‌اید."
    idempotent = True  # the Idempotency-Key header is honoured for 24 hours

    def __init__(self, api_key: str, sender: str, digits: str = "fa", **options: Any) -> None:
        super().__init__(config.farazsms_base_url, {"Api-Key": api_key}, **options)
        self._sender = "".join(ch for ch in sender if ch.isdigit())
        self._digits = digits

    def _number_format(self, text: str) -> str:
        # The gateway rewrites every digit of the message, so name the digits the text already has.
        return "persian" if any("۰" <= ch <= "۹" for ch in text) else "english"

    def _send(self, path: str, payload: dict[str, Any], key: str) -> SendResult:
        payload["line_number"] = self._sender
        response = self._post(path, payload, {"Idempotency-Key": key})
        if isinstance(response, SendResult):
            return response
        return self._parse(response)

    def _parse(self, response: httpx.Response) -> SendResult:
        data = json_object(response)
        if response.status_code in (401, 403):
            return SendResult(False, error="کلید API فراز اس‌ام‌اس پذیرفته نشد.")
        if response.status_code >= 400 or data.get("status") != "success":
            return SendResult(False, error=self._message(data) or f"فراز اس‌ام‌اس با کد {response.status_code} پاسخ داد.")
        body = data.get("data") if isinstance(data.get("data"), dict) else {}
        if body.get("status") in _REJECTED:
            return SendResult(False, message_id=str(body.get("id") or ""), error=_REJECTED[body["status"]])
        return SendResult(True, message_id=str(body.get("id") or ""))

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {"text": text, "recipients": mobiles, "number_format": self._number_format(text)}
        return self._send("/ws/v1/sms/simple", payload, key)

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        payload = {
            "code": pattern.code,
            "attributes": pattern.variables,
            "recipient": mobile,
            "number_format": "persian" if self._digits == "fa" else "english",
        }
        return self._send("/ws/v1/sms/pattern", payload, key)

    def balance(self) -> str:
        body = self._get_json("/ws/v1/account/balance").get("data") or {}
        if "balanceAmount" not in body:
            raise SMSError("پاسخ موجودی فراز اس‌ام‌اس قابل خواندن نبود.")
        return f"{int(body['balanceAmount']):,} تومان (حدود {int(body.get('balanceCount') or 0):,} پیامک)"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for message_id in dict.fromkeys(messages.values()):
            statuses |= self._request_items(message_id)
        return statuses

    def _request_items(self, message_id: str) -> dict[str, str]:
        statuses: dict[str, str] = {}
        page = last = 1
        while page <= last and page <= 50:
            body = self._get_json(f"/ws/v1/send_request/{message_id}/items", {"page": page, "limit": 100}).get("data") or {}
            for item in body.get("data") or []:
                mobile = normalize_mobile(item.get("destination"))
                if mobile and item.get("status") in _DELIVERY:
                    statuses[mobile] = _DELIVERY[item["status"]]
            last = int(body.get("last_page") or 1)
            page += 1
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        details = flatten_errors(data.get("data")) if isinstance(data.get("data"), (dict, list)) else ""
        return " ".join(part for part in (flatten_errors(data.get("message")), details) if part)[:300]
