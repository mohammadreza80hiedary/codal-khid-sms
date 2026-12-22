"""SMS.ir REST API v1. Contract: https://sms.ir/rest-api/"""
from __future__ import annotations

from typing import Any

import httpx

from ...constants import LogStatus
from ...textutils import normalize_mobile, to_en_digits
from .base import HTTPProvider, Pattern, Receipt, SendResult, SMSError, flatten_errors, json_object

_DELIVERY = {
    1: LogStatus.DELIVERED,
    2: LogStatus.FAILED,
    3: LogStatus.SENT,
    4: LogStatus.FAILED,
    5: LogStatus.SENT,
    6: LogStatus.FAILED,
    7: LogStatus.BLACKLIST,
}


class SMSIr(HTTPProvider):
    name = "smsir"
    label = "SMS.ir"
    help = "کلید را از پنل SMS.ir، بخش «برنامه‌نویسان» بگیرید."
    pattern_help = (
        "کد پترن همان شناسه‌ی عددی قالب است و نام هر متغیر باید با نام آن در قالب (بدون #) یکی باشد. "
        "هر مقدار حداکثر ۲۵ نویسه می‌پذیرد."
    )
    max_recipients = 100

    def __init__(self, api_key: str, sender: str, **options: Any) -> None:
        super().__init__("https://api.sms.ir/v1", {"X-API-KEY": api_key}, **options)
        self._sender = "".join(ch for ch in to_en_digits(sender) if ch.isdigit())

    def _body(self, response: httpx.Response | SendResult) -> dict[str, Any] | SendResult:
        if isinstance(response, SendResult):
            return response
        data = json_object(response)
        if response.status_code == 401:
            return SendResult(False, error="کلید API پنل SMS.ir پذیرفته نشد.")
        if response.status_code >= 400 or data.get("status") != 1:
            return SendResult(False, error=self._message(data) or f"SMS.ir با کد {response.status_code} پاسخ داد.")
        return data.get("data") if isinstance(data.get("data"), dict) else {}

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {"lineNumber": int(self._sender or 0), "messageText": text, "mobiles": mobiles, "sendDateTime": None}
        body = self._body(self._post("/send/bulk", payload))
        if isinstance(body, SendResult):
            return body
        pack = str(body.get("packId") or "")
        receipts = {}
        # Ids come in the order of the numbers: 0 is a blacklisted number, null an invalid one.
        for mobile, message_id in zip(mobiles, body.get("messageIds") or []):
            if message_id == 0:
                receipts[mobile] = Receipt(pack, LogStatus.BLACKLIST, "این شماره در لیست سیاه مخابرات است.")
            elif message_id is None:
                receipts[mobile] = Receipt(pack, LogStatus.FAILED, "پنل پیامک این شماره یا متن را نپذیرفت.")
        return SendResult(True, message_id=pack, receipts=receipts)

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        if not pattern.code.isdigit():
            return SendResult(False, error="کد پترن SMS.ir باید عددی باشد (شناسه‌ی قالب).")
        parameters = [{"name": name, "value": value} for name, value in pattern.variables.items()]
        payload = {"mobile": mobile, "templateId": int(pattern.code), "parameters": parameters}
        body = self._body(self._post("/send/verify", payload))
        return body if isinstance(body, SendResult) else SendResult(True, message_id=str(body.get("messageId") or ""))

    def balance(self) -> str:
        credit = self._get_json("/credit").get("data")
        if not isinstance(credit, (int, float)):
            raise SMSError("پاسخ موجودی SMS.ir قابل خواندن نبود.")
        return f"{credit:,.0f} پیامک"

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        statuses = {}
        for message_id in dict.fromkeys(messages.values()):
            # A pack id is a GUID; a pattern send has a plain number.
            data = self._get_json(f"/send/{message_id}" if message_id.isdigit() else f"/send/pack/{message_id}").get("data")
            for item in data if isinstance(data, list) else [data or {}]:
                mobile, status = normalize_mobile(item.get("mobile")), _DELIVERY.get(item.get("deliveryState"))
                if mobile and status:
                    statuses[mobile] = status
        return statuses

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        return flatten_errors(data.get("message"))[:300]
