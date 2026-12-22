"""Melipayamak REST API (rest.payamak-panel.com), also used by Farapayamak panels.

Contract: https://github.com/Melipayamak/melipayamak-python/blob/master/melipayamak/sms/rest.py
"""
from __future__ import annotations

from typing import Any

import httpx

from .base import HTTPProvider, Pattern, SendResult, SMSError, flatten_errors, json_object

_ERRORS = {
    "0": "نام کاربری یا رمز پنل پیامک درست نیست.",
    "2": "اعتبار پنل پیامک کافی نیست.",
    "3": "محدودیت ارسال روزانه‌ی پنل پیامک پر شده است.",
    "4": "محدودیت حجم ارسال پنل پیامک پر شده است.",
    "5": "شماره‌ی خط فرستنده معتبر نیست.",
    "6": "پنل پیامک در حال به‌روزرسانی است.",
    "7": "متن پیامک کلمه‌ی فیلترشده دارد.",
    "9": "با خط عمومی نمی‌توان از وب‌سرویس ارسال کرد.",
    "10": "حساب پنل پیامک غیرفعال است.",
    "12": "مدارک حساب پنل پیامک کامل نیست.",
}


class MeliPayamak(HTTPProvider):
    name = "melipayamak"
    label = "ملی‌پیامک / فراپیامک"
    key_label = "رمز پنل یا کلید API"
    needs_username = True
    help = "نام کاربری و رمز همان پنل پیامک است. گزارش تحویل را در خود پنل ببینید."
    pattern_help = "کد پترن همان «کد متن» خط خدماتی است و مقدارها به همان ترتیبی که اینجا نوشته‌اید جای {0} و {1} و ... می‌نشینند."
    max_recipients = 100
    supports_delivery = False

    def __init__(self, api_key: str, sender: str, username: str = "", **options: Any) -> None:
        super().__init__("https://rest.payamak-panel.com/api/SendSMS", {}, **options)
        self._sender = sender
        self._login = {"username": username, "password": api_key}

    def _parse(self, response: httpx.Response | SendResult) -> SendResult:
        if isinstance(response, SendResult):
            return response
        data = json_object(response)
        value, state = str(data.get("Value") or "").strip(), str(data.get("RetStatus") or "0")
        # Success is RetStatus 1 with a long message id; a short number is an error code.
        if response.status_code < 400 and state == "1" and len(value) > 5:
            return SendResult(True, message_id=value[:80])
        code = state if state != "1" else value
        return SendResult(False, error=_ERRORS.get(code) or self._message(data) or f"ملی‌پیامک پیام را نپذیرفت (کد {code}).")

    def send_bulk(self, mobiles: list[str], text: str, key: str) -> SendResult:
        payload = {**self._login, "to": ",".join(mobiles), "from": self._sender, "text": text, "isFlash": "false"}
        return self._parse(self._post("/SendSMS", payload, form=True))

    def send_pattern(self, mobile: str, pattern: Pattern, key: str) -> SendResult:
        values = ";".join(value.replace(";", " ") for value in pattern.variables.values())
        payload = {**self._login, "to": mobile, "text": values, "bodyId": pattern.code}
        return self._parse(self._post("/BaseServiceNumber", payload, form=True))

    def balance(self) -> str:
        response = self._post("/GetCredit", dict(self._login), form=True)
        if isinstance(response, SendResult):
            raise SMSError(response.error)
        data = json_object(response)
        try:
            if str(data.get("RetStatus")) != "1":
                raise ValueError
            return f"{float(data['Value']):,.0f} (واحد طبق پنل شما)"
        except (KeyError, TypeError, ValueError):
            raise SMSError(_ERRORS["0"]) from None

    def delivery(self, messages: dict[str, str]) -> dict[str, str]:
        return {}

    @staticmethod
    def _message(data: dict[str, Any]) -> str:
        return flatten_errors(data.get("StrRetStatus"))[:300]
