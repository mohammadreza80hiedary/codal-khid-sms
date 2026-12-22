"""IPPanel Edge API (edge.ippanel.com/v1), used by the IPPanel family of panels.

Contract: https://ippanelcom.github.io/Edge-Document/docs/send/
"""
from __future__ import annotations

from typing import Any

import httpx

from ...config import config
from ...constants import LogStatus
from ...textutils import normalize_mobile, to_en_digits
from .base import HTTPProvider, Pattern, SendResult, SMSError, flatten_errors, json_object

_DELIVERY = {1: LogStatus.SENT, 2: LogStatus.DELIVERED, 3: LogStatus.FAILED, 4: LogStatus.BLACKLIST}


def _e164(number: str) -> str:
    digits = "".join(ch for ch in to_en_digits(number) if ch.isdigit()).removeprefix("00")
    if digits.startswith("98") and len(digits) > 6:
        return f"+{digits}"
    return f"+98{digits.removeprefix('0')}"


class IPPanel(HTTPProvider):
    name = "ippanel"
    label = "IPPanel و پنل‌های هم‌خانواده"
    help = "کلید را از پنل کاربری، بخش «توسعه‌دهندگان» و سپس «کلیدهای دسترسی» بگیرید."
    pattern_help = "نام هر متغیر باید با نام متغیر در متن پترن یکی باشد."

    def __init__(self, api_key: str, sender: str, **options: Any) -> None:
        super().__init__(config.ippanel_base_url, {"Authorization": api_key}, **options)
        self._sender = _e164(sender)

    def _send(self, payload: dict[str, Any]) -> SendResult:
        response = self._post("/api/send", {"from_number": self._sender, **payload})
        if isinstance(response, SendResult):
            return response
        return self._parse(response)

    def _parse(self, response: httpx.Response) -> SendResult:
        data = json_object(response)
        if response.status_code in (401, 403):
            return SendResult(False, error="کلید API پنل IPPanel پذیرفته نشد.")
        if response.status_code >= 400 or not (data.get("meta") or {}).get("status"):
            return SendResult(False, error=self._message(data) or f"IPPanel با کد {response.status_code} پاسخ داد.")
        ids = (data.get("data") or {}).get("message_outbox_ids") or []
        return SendResult(True, message_id=str(ids[0]) if ids else "")

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        return self._send(
            {"sending_type": "webservice", "message": text, "params": {"recipients": [_e164(m) for m in mobiles]}}
        )

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        return self._send(
            {"sending_type": "pattern", "code": pattern.code, "recipients": [_e164(mobile)], "params": pattern.variables}
        )

    def balance(self) -> str:
        body = self._get_json("/api/payment/credit/mine").get("data") or {}
        if "credit" not in body:
            raise SMSError("پاسخ موجودی IPPanel قابل خواندن نبود.")
        return f"{float(body['credit']):,.0f} (واحد طبق پنل شما)"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for message_id in dict.fromkeys(messages.values()):
            statuses |= self._recipients(message_id)
        return statuses

    def _recipients(self, message_id: str) -> dict[str, str]:
        statuses: dict[str, str] = {}
        for page in range(1, 51):
            data = self._get_json("/api/report/recipients", {"bulk_id": message_id, "page": page, "per_page": 100}).get("data")
            items = data if isinstance(data, list) else next((v for v in (data or {}).values() if isinstance(v, list)), [])
            for item in items:
                if not isinstance(item, dict):
                    continue
                mobile = next(filter(None, (normalize_mobile(v) for k, v in item.items() if "id" not in k.lower())), None)
                status = _DELIVERY.get(item.get("message_status"))
                if mobile and status:
                    statuses[mobile] = status
            if len(items) < 100:
                break
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        meta = data.get("meta") or {}
        return " ".join(part for part in (flatten_errors(meta.get("message")), flatten_errors(meta.get("errors"))) if part)[:300]
