"""A small in-memory Codal: search API, letter pages and files, shaped like the real ones."""
from __future__ import annotations

import json
from collections.abc import Callable

import httpx

from app.textutils import to_fa_digits
from app.timeutils import jalali_today

SITE = "https://www.codal.ir"


def page(body: str, script: str = "") -> str:
    return f"""<!DOCTYPE html><html dir="rtl"><head><title>کدال</title><style>.a{{}}</style></head><body>
<div id="header">سامانه جامع اطلاع رسانی ناشران</div>
<table><tr><td>شرکت: <span>سرمایه گذاری توسعه خوزستان</span></td><td>نماد: <span>وثخوز</span></td></tr>
<tr><td>سرمايه ثبت شده: <span>۵,۰۰۰,۰۰۰</span></td><td>وضعيت ناشر: پذيرفته شده در فرابورس ايران</td></tr></table>
{body}<div style="display:none">خطای پنهان ۹۹۹</div><script>{script}</script></body></html>"""


CAPTCHA = page("<h3>تأیید کاربر</h3><p>لطفا کد امنیتی را وارد کنید</p><img src='captcha.aspx'>")


def invitation(day: str, hour: str = "۱۰:۰۰") -> str:
    return page(
        f"""<p>آگهي دعوت به مجمع عمومي عادي ساليانه صاحبان سهام شرکت سرمایه گذاری توسعه خوزستان (سهامي عام)
ثبت شده به شماره ۱۲۳۴۵ دوره مالي منتهي به ۱۴۰۴/۱۲/۲۹</p>
<p>بدينوسيله از کليه سهامداران دعوت ميشود در جلسه مجمع عمومي عادي ساليانه که در ساعت <span>{hour}</span> روز شنبه مورخ
<span>{day}</span> در محل <span>اهواز، کیانپارس، سالن همایش شرکت</span> تشکيل ميگردد حضور به هم رسانند.</p>
<p>جهت دریافت کارت ورود به جلسه از تاریخ {day} مراجعه فرمایند.</p>
<table><tr><th>دستور جلسه</th></tr><tr><td>استماع گزارش هيئت مديره</td></tr></table>"""
    )


def decisions(day: str, dps: str = "۱,۲۵۰") -> str:
    return page(
        f"""<p>جلسه مجمع عمومي عادي ساليانه شرکت در تاريخ {day} ساعت ۰۹:۳۰ تشکيل گرديد و تصميمات زير گرفته شد.</p>
<table><tr><th>شرح</th><th>سال مالی منتهی به ۱۴۰۴/۱۲/۲۹</th></tr>
<tr><td>سود (زيان) خالص هر سهم- ريال</td><td>۲,۱۰۰</td></tr>
<tr><td>سود نقدي هر سهم (ريال)</td><td>{dps}</td></tr>
<tr><td>سرمايه</td><td>۵,۰۰۰,۰۰۰</td></tr></table>"""
    )


def statement(period: str, eps: str = "(۳۲۱)") -> str:
    """A structured report: the data sits in `var datasource`."""
    rows = [
        ["شرح", f"دوره منتهي به {period}", "دوره منتهي به ۱۴۰۴/۰۶/۳۱"],
        ["درآمد عملياتي", "۱۲,۵۰۰", "۱۱,۰۰۰"],
        ["سود (زيان) خالص هر سهم– ريال", eps, "۴۵۰"],
    ]
    cells = [
        {"address": f"{'ABC'[c]}{r + 1}", "rowSequence": r + 1, "columnSequence": c, "value": value}
        for r, row in enumerate(rows)
        for c, value in enumerate(row)
    ]
    data = {"title_Fa": "صورت سود و زیان", "sheets": [{"code": 1, "tables": [{"cells": cells}]}]}
    return page("<h2>صورت سود و زیان شرکت برای دوره شش ماهه، مبالغ به میلیون ریال</h2>", f"var datasource = {json.dumps(data, ensure_ascii=False)};\nvar x = 1;")


def disclosure(text: str) -> str:
    return page(f"<div><b>موضوع:</b> {text}</div><p>به آگاهی سهامداران محترم می رساند جزئیات این رویداد در پیوست همین اطلاعیه آمده است.</p>")


class FakeCodal:
    def __init__(self) -> None:
        self.letters: list[dict] = []
        self.pages: dict[str, str] = {}
        self.files: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []
        self.override: Callable[[httpx.Request], httpx.Response | None] | None = None
        self.transport = httpx.MockTransport(self._handle)

    def add(self, tracing_no: int, title: str, html: str | None = None, *, symbol: str = "وثخوز", day: str | None = None,
            code: str = "", pdf: bytes | None = None, clock: str = "۱۴:۳۰:۱۵") -> None:
        serial = f"Serial{tracing_no}=="
        url = f"/Reports/Decision.aspx?LetterSerial=Serial{tracing_no}%3D%3D&rt=0&let=6&ct=0&ft=-1"
        if html is not None:
            self.pages[serial] = html
        if pdf is not None:
            self.files[str(tracing_no)] = pdf
        self.letters.insert(
            0,
            {
                "TracingNo": tracing_no,
                "Symbol": symbol,
                "CompanyName": "سرمايه گذاري توسعه خوزستان",
                "Title": title,
                "LetterCode": code,
                "PublishDateTime": f"{to_fa_digits(day or jalali_today())} {clock}",
                "HasHtml": html is not None,
                "Url": url if html is not None else "",
                "HasPdf": pdf is not None,
                "PdfUrl": f"DownloadFile.aspx?hs={tracing_no}&ft=1005&let=6" if pdf is not None else "",
                "HasExcel": False,
                "ExcelUrl": "",
                "HasAttachment": False,
                "AttachmentUrl": "",
            },
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.override and (response := self.override(request)) is not None:
            return response
        params = dict(request.url.params)
        if request.url.host == "search.codal.ir":
            first, last = params.get("FromDate", "0"), params.get("ToDate", "9")
            rows = [r for r in self.letters if r["Symbol"] == params["Symbol"]]
            rows = [r for r in rows if to_fa_digits(first) <= r["PublishDateTime"][:10] <= to_fa_digits(last)]
            start = (int(params["PageNumber"]) - 1) * 20
            return httpx.Response(200, json={"Total": len(rows), "Page": 1, "Letters": rows[start : start + 20], "IsAttacker": False})
        if request.url.path == "/Reports/Decision.aspx":
            html = self.pages.get(params.get("LetterSerial", ""))
            return httpx.Response(200, html=html) if html else httpx.Response(404)
        if request.url.path == "/DownloadFile.aspx":
            return httpx.Response(200, content=self.files[params["hs"]], headers={"content-type": "application/octet-stream"})
        return httpx.Response(404)
