# 01_config_and_tests.md

## FILE: codal-sms-hub/.dockerignore

```
.git
.env
data
**/__pycache__
**/.pytest_cache
**/node_modules
**/dist
backend/tests
backend/requirements-dev.txt
README-FA.md
sample_shareholders.xlsx
```

---

## FILE: codal-sms-hub/.env.example

```dotenv
# ---------------------------------------------------------------------------
# این فایل را برای اجرای محلی با نام .env کپی کنید.
# در لیارا همین متغیرها را در بخش «تنظیمات > متغیرهای محیطی» برنامه وارد کنید.
# ---------------------------------------------------------------------------

# --- ورود به پنل (ضروری) ---
ADMIN_USERNAME=admin
# رمز ساده یا هش bcrypt (رشته‌ای که با $2b$ شروع می‌شود). برنامه رمز ساده را فقط به شکل هش در حافظه نگه می‌دارد.
# اگر خالی بماند، در اولین اجرا یک رمز تصادفی ساخته و فقط یک بار در لاگ نوشته می‌شود.
ADMIN_PASSWORD=
# حداقل ۳۲ نویسه‌ی تصادفی؛ مثلاً خروجی: openssl rand -hex 32
JWT_SECRET_KEY=
# مدت اعتبار ورود (ساعت)
JWT_EXPIRE_HOURS=12

# --- پایگاه داده ---
# خالی = SQLite در /app/data/codal_sms.db (روی دیسک لیارا)
# نمونه PostgreSQL: postgresql://user:password@host:5432/dbname
DATABASE_URL=
# WAL یا DELETE؛ اگر روی دیسک خطای locking دیدید DELETE بگذارید
SQLITE_JOURNAL_MODE=WAL

# --- پنل پیامک (اختیاری؛ همه را از صفحه‌ی تنظیمات هم می‌شود وارد کرد) ---
# این مقدارها فقط در اولین اجرا خوانده می‌شوند و بعد از آن صفحه‌ی تنظیمات ملاک است.
# farazsms | ippanel | kavenegar | smsir | melipayamak
SMS_PROVIDER=farazsms
# فقط برای ملی‌پیامک
SMS_USERNAME=
SMS_API_KEY=
SMS_SENDER=
# نشانی وب‌سرویس، اگر پنل شما نشانی دیگری دارد
FARAZSMS_BASE_URL=https://api.iranpayamak.com
IPPANEL_BASE_URL=https://edge.ippanel.com/v1

# --- تلگرام (اختیاری) ---
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
# سرور داخل ایران معمولاً به api.telegram.org دسترسی ندارد؛ نشانی واسط یا پروکسی بدهید
TELEGRAM_API_BASE=https://api.telegram.org
TELEGRAM_PROXY=

# --- کدال ---
CODAL_SEARCH_URL=https://search.codal.ir/api/search/v2/q
CODAL_SITE_URL=https://www.codal.ir/
# مهلت پاسخ (ثانیه)، تعداد تلاش دوباره، حداقل فاصله‌ی دو درخواست (ثانیه)
CODAL_TIMEOUT=30
CODAL_RETRIES=3
CODAL_MIN_INTERVAL=1.5
CODAL_VERIFY_SSL=true
CODAL_PROXY=

# --- هوش مصنوعی (اختیاری؛ خالی = خاموش) ---
# هر سرویس سازگار با /chat/completions. فقط برای فیلدهای خالی پیشنهاد می‌دهد و مقداری که
# عیناً در متن اطلاعیه نباشد دور ریخته می‌شود؛ اطلاعیه هم همچنان نیاز به بررسی دستی دارد.
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=

# --- سایر ---
# فقط اگر رابط کاربری روی دامنه‌ی دیگری اجرا می‌شود (با ویرگول جدا کنید)
CORS_ORIGINS=
# true = مستندات API در ‎/api/docs
ENABLE_DOCS=false
LOG_LEVEL=INFO
```

---

## FILE: codal-sms-hub/.gitignore

```
.env
data/
__pycache__/
.pytest_cache/
node_modules/
dist/
```

---

## FILE: codal-sms-hub/backend/requirements-dev.txt

```text
-r requirements.txt
pytest==9.0.3
```

---

## FILE: codal-sms-hub/backend/tests/__init__.py

```python

```

---

## FILE: codal-sms-hub/backend/tests/conftest.py

```python
"""Test setup: a throwaway data directory, jobs run inline, and a fake Codal behind httpx."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.update(
    DATA_DIR=tempfile.mkdtemp(prefix="codal-test-"),
    DATABASE_URL="",
    JOBS_INLINE="1",
    ADMIN_USERNAME="admin",
    ADMIN_PASSWORD="test-password",
    JWT_SECRET_KEY="test-secret-key-that-is-long-enough-0123",
    CODAL_MIN_INTERVAL="0",
    CODAL_RETRIES="1",
    SMS_API_KEY="",
    TELEGRAM_BOT_TOKEN="",
    LLM_BASE_URL="",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AppSetting  # noqa: E402
from app.security import login_limiter  # noqa: E402
from app.services import codal_client, pipeline  # noqa: E402
from tests.fake_codal import FakeCodal  # noqa: E402


@pytest.fixture()
def db():
    with session_scope() as session:
        yield session


@pytest.fixture()
def codal(monkeypatch):
    """Replaces the network behind CodalClient."""
    fake = FakeCodal()
    original = codal_client.CodalClient

    def client(**_options):
        return original(transport=fake.transport, sleep=lambda _s: None, min_interval=0)

    monkeypatch.setattr(pipeline, "CodalClient", client)
    monkeypatch.setattr("app.api.announcements.CodalClient", client)
    monkeypatch.setattr("app.api.codal.CodalClient", client)
    return fake


@pytest.fixture()
def api(codal):
    """Logged-in client on an empty, freshly seeded database."""
    with TestClient(app) as client:
        login_limiter.__init__()
        with session_scope() as session:
            for model in reversed(list(_models())):
                for row in session.scalars(_select(model)).all():
                    session.delete(row)
                session.commit()
            assert session.get(AppSetting, "seeded") is None
            from app.seed import seed

            seed(session)
        token = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client


def _models():
    from app import models

    names = ["Symbol", "Vip", "VipSymbol", "Shareholder", "Announcement", "Dispatch", "MessageLog", "SyncRun", "AppSetting"]
    return [getattr(models, name) for name in names]


def _select(model):
    from sqlalchemy import select

    return select(model)


__all__ = ["Base", "engine"]
```

---

## FILE: codal-sms-hub/backend/tests/fake_codal.py

```python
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
```

---

## FILE: codal-sms-hub/backend/tests/test_api.py

```python
"""End-to-end through the HTTP API with a fake Codal and the sandbox SMS gateway."""
from __future__ import annotations

import io

import httpx
import openpyxl
import pytest

from app.models import Dispatch, MessageLog
from app.services import dispatcher
from app.services.sms.base import SendResult, SMSProvider
from app.timeutils import jalali_today
from tests import fake_codal

TODAY = jalali_today()
SOON = jalali_today(15)
INVITE = "آگهی دعوت به مجمع عمومی عادی سالیانه دوره ۱۲ ماهه منتهی به ۱۴۰۴/۱۲/۲۹"


def add_vip(api, name="مدیر عامل", mobile="09121111111", **extra):
    return api.post("/api/vips", json={"full_name": name, "role": "مدیرعامل", "mobile": mobile, **extra})


def add_shareholders(api, count=10):
    book = openpyxl.Workbook()
    book.active.append(["نام و نام خانوادگی", "شماره موبایل"])
    for number in range(count):
        book.active.append([f"سهامدار {number}", 9120001000 + number])
    output = io.BytesIO()
    book.save(output)
    return api.post("/api/shareholders/import", files={"file": ("list.xlsx", output.getvalue())}, data={"replace": "false"})


def sync(api, **body):
    response = api.post("/api/codal/sync", json=body)
    assert response.status_code == 202, response.text
    return response.json()


def invite(api, codal, tracing_no=5001):
    codal.add(tracing_no, INVITE, fake_codal.invitation(SOON), code="ن-۵۰")
    sync(api)
    return api.get("/api/announcements").json()["items"][0]["id"]


# --- Authentication -----------------------------------------------------------------------------


def test_everything_but_login_and_health_needs_a_token(api):
    token = api.headers.pop("Authorization")
    for path in ("/api/symbols", "/api/dashboard/summary", "/api/shareholders", "/api/settings", "/api/logs", "/api/vips"):
        assert api.get(path).status_code == 401
    assert api.get("/api/health").status_code == 200
    assert api.get("/api/symbols", headers={"Authorization": token + "x"}).status_code == 401


def test_login_is_rate_limited(api):
    wrong = {"username": "admin", "password": "wrong"}
    assert [api.post("/api/auth/login", json=wrong).status_code for _ in range(6)] == [401] * 5 + [429]


# --- Symbols ------------------------------------------------------------------------------------


def test_seed_and_symbol_crud(api):
    seeded = api.get("/api/symbols").json()
    assert [(s["symbol"], s["send_to_shareholders"], s["send_to_vip"]) for s in seeded] == [("وثخوز", True, True)]
    created = api.post("/api/symbols", json={"symbol": "كگل"}).json()
    assert created["symbol"] == "کگل" and not created["send_to_shareholders"] and created["send_to_vip"]
    assert api.post("/api/symbols", json={"symbol": "کگل"}).status_code == 409
    assert api.delete(f"/api/symbols/{created['id']}").status_code == 204
    assert api.post("/api/symbols", json={"symbol": ""}).json()["detail"] == "این فیلد نمی‌تواند خالی باشد."


# --- Codal check --------------------------------------------------------------------------------


def test_check_drafts_queues_and_alerts_vips(api, codal):
    add_vip(api)
    codal.add(5001, INVITE, fake_codal.invitation(SOON), code="ن-۵۰")
    run = sync(api)
    assert (run["status"], run["found"], run["new"], run["errors"]) == ("done", 1, 1, [])

    item = api.get("/api/announcements/queue").json()[0]
    assert item["status"] == "pending_approval" and item["issues"] == [] and item["category_label"] == "مجمع عمومی"
    detail = api.get(f"/api/announcements/{item['id']}").json()
    wanted = {"symbol", "company_name", "category", "title", "publish_datetime", "event_date", "event_time_location",
              "amount_or_percent", "key_fact", "tracking_no", "codal_url"}
    assert wanted <= set(detail["extracted"])
    text = detail["shareholder_text"]
    assert "وثخوز" in text and "دعوت به مجمع عمومی عادی سالیانه" in text and "۵۰۰۱" in text and "اهواز" in text
    assert "codal" not in text and "\u200c" not in text

    feed = api.get("/api/dashboard/feed").json()
    assert [(d["channel"], d["status"], d["sent"], d["is_auto"], d["sandbox"]) for d in feed["sent"]] == [("vip", "done", 1, True, True)]
    assert "codal.ir/Reports/Decision.aspx?LetterSerial=Serial5001%3D%3D" in feed["sent"][0]["text"]
    assert feed["ready"][0]["text"] == text

    again = sync(api)  # the same letter is neither stored nor announced twice
    assert (again["found"], again["new"]) == (1, 0)
    assert len(api.get("/api/dashboard/feed").json()["sent"]) == 1


def test_symbols_for_managers_only_skip_the_queue(api, codal):
    api.post("/api/symbols", json={"symbol": "فولاد"})
    fund = next(s for s in api.get("/api/symbols").json() if s["symbol"] == "فولاد")
    add_vip(api, "پیگیر فولاد", "09122222222", all_symbols=False, symbol_ids=[fund["id"]])
    add_vip(api, "پیگیر وثخوز", "09123333333", all_symbols=False, symbol_ids=[1 if fund["id"] != 1 else 2])
    codal.add(6001, "شفاف سازی در خصوص نوسان قیمت سهام", fake_codal.disclosure("نوسان قیمت"), symbol="فولاد")
    sync(api)
    assert api.get("/api/announcements/queue").json() == []
    assert api.get("/api/announcements").json()["items"][0]["status"] == "archived"
    assert [log["recipient"] for log in api.get("/api/logs").json()["items"]] == ["09122222222"]


def test_old_letters_do_not_flood_the_managers(api, codal):
    add_vip(api)
    codal.add(5001, "نامه قدیمی", fake_codal.disclosure("موضوع"), day=jalali_today(-20))
    run = sync(api, from_date=jalali_today(-30), to_date=TODAY)
    assert (run["new"], run["vip_skipped_old"]) == (1, 1)
    assert api.get("/api/dashboard/feed").json()["sent"] == []


def test_captcha_keeps_the_letter_and_reads_it_next_time(api, codal):
    add_vip(api)
    codal.add(5001, INVITE, fake_codal.invitation(SOON))
    codal.override = lambda r: httpx.Response(200, html=fake_codal.CAPTCHA) if r.url.path.startswith("/Reports") else None
    sync(api)
    item = api.get("/api/announcements/queue").json()[0]
    assert item["status"] == "needs_review" and "کد امنیتی" in item["issues"][0]
    assert api.get("/api/dashboard/feed").json()["sent"][0]["sent"] == 1  # managers still hear about it at once
    codal.override = None
    sync(api)
    item = api.get("/api/announcements/queue").json()[0]
    assert item["status"] == "pending_approval" and item["issues"] == []
    assert len(api.get("/api/dashboard/feed").json()["sent"]) == 1  # and only once


def test_scanned_pdf_needs_review(api, codal):
    codal.add(5001, INVITE, None, pdf=b"%PDF-1.4 broken")
    sync(api)
    item = api.get("/api/announcements/queue").json()[0]
    assert item["status"] == "needs_review" and "اسکن" in item["issues"][0]


def test_codal_outage_is_reported(api, codal):
    codal.override = lambda _r: httpx.Response(503)
    run = sync(api)
    assert run["status"] == "failed" and "کدال" in run["errors"][0]
    assert api.post("/api/codal/sync", json={"from_date": "1405/13/01"}).json()["detail"].startswith("تاریخ شمسی معتبر نیست")
    assert "قبل از" in api.post("/api/codal/sync", json={"from_date": "1405/02/01", "to_date": "1405/01/01"}).json()["detail"]


# --- Approval and sending -----------------------------------------------------------------------


def test_approve_group_by_group_then_the_rest(api, codal):
    report = add_shareholders(api, 10).json()
    assert report["inserted"] == 10
    sizes = {g["batch_no"]: g["active"] for g in api.get("/api/shareholders/groups").json()["groups"]}
    assert sizes == {1: 3, 2: 3, 3: 2, 4: 2}
    letter = invite(api, codal)
    text = api.get(f"/api/announcements/{letter}").json()["shareholder_text"]

    first = api.post(f"/api/announcements/{letter}/approve", json={"text": text, "groups": [2]}).json()
    assert first["recipients"] == 3 and first["status"] == "partially_sent"
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": text, "groups": [2]}).status_code == 409
    rest = api.post(f"/api/announcements/{letter}/approve", json={"text": text}).json()
    assert rest["recipients"] == 7 and rest["status"] == "sent"
    logs = api.get("/api/logs", params={"channel": "shareholder"}).json()
    assert logs["total"] == 10 and len({log["recipient"] for log in logs["items"]}) == 10
    assert api.get("/api/logs", params={"channel": "shareholder", "batch_no": 2}).json()["total"] == 3
    assert api.get("/api/logs", params={"from_date": jalali_today(1)}).json()["total"] == 0
    assert api.get("/api/dashboard/summary").json()["shareholder_sent_today"] == 10
    assert api.get("/api/announcements/queue").json() == []


def test_a_wrong_number_must_be_confirmed(api, codal):
    add_shareholders(api, 2)
    letter = invite(api, codal)
    text = "سهامدار گرامی وثخوز، سود هر سهم ۹۹۹ ریال"
    preview = api.post(f"/api/announcements/{letter}/preview", json={"text": text}).json()
    assert "۹۹۹" in preview["text"] and "999" in preview["warnings"][0]
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": text}).status_code == 409
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": text, "confirmed": True}).status_code == 200


def test_drafts_reject_and_requeue(api, codal):
    letter = invite(api, codal)
    saved = api.patch(f"/api/announcements/{letter}", json={"shareholder_text": "متن می‌شود 12"}).json()
    assert saved["shareholder_text"] == "متن می شود ۱۲"
    fresh = api.post(f"/api/announcements/{letter}/render", json={"text": "", "audience": "shareholder"}).json()["text"]
    assert "سهامدار گرامی" in fresh
    assert api.post(f"/api/announcements/{letter}/reject").json()["status"] == "rejected"
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"}).status_code == 409
    assert api.post(f"/api/announcements/{letter}/requeue").json()["status"] == "pending_approval"
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"}).json()["detail"].startswith("فهرست سهامداران خالی")


def test_test_sms_and_manual_publish(api, codal):
    add_shareholders(api, 4)
    add_vip(api)
    letter = invite(api, codal)
    sent = api.post(f"/api/announcements/{letter}/test-sms", json={"mobile": "+989125554433", "text": "آزمایش"}).json()
    assert sent["channel"] == "test" and sent["status"] == "done"
    assert "شماره موبایل" in api.post(f"/api/announcements/{letter}/test-sms", json={"mobile": "12", "text": "آ"}).json()["detail"]
    url = f"/api/announcements/{letter}/publish"
    assert api.post(url, json={"channel": "vip", "text": "خبر"}).status_code == 200
    assert api.post(url, json={"channel": "shareholder", "text": "خبر", "groups": [1]}).json()["status"] == "partially_sent"
    assert api.post(url, json={"channel": "shareholder", "text": "خبر", "groups": [1]}).status_code == 409
    assert api.post(url, json={"channel": "shareholder", "text": "خبر", "groups": [1], "force": True}).status_code == 200
    failed = api.post(url, json={"channel": "telegram", "text": "خبر"})
    assert failed.status_code == 502 and "تلگرام" in failed.json()["detail"]


class Unreliable(SMSProvider):
    """Fails or loses answers on demand and records what it was asked to do."""

    name = "farazsms"

    def __init__(self, idempotent=True):
        self.idempotent, self.calls, self.results = idempotent, [], []

    def send_bulk(self, mobiles, text, key):
        self.calls.append((key, tuple(mobiles)))
        return self.results.pop(0) if self.results else SendResult(True, message_id="1")

    def send_pattern(self, mobile, pattern, key):
        return self.send_bulk([mobile], "", key)

    def balance(self):
        return ""

    def delivery(self, messages):
        return {"09120001000": "delivered", "09120001001": "blacklist"}


@pytest.fixture()
def gateway(monkeypatch):
    provider = Unreliable()
    monkeypatch.setattr(dispatcher, "get_provider", lambda _settings, _name=None: provider)
    monkeypatch.setattr(dispatcher.time, "sleep", lambda _s: None)
    return provider


def go_live(api):
    body = {"sandbox": False, "provider": "farazsms", "api_key": "secret-key-1234", "sender": "90008361", "chunk_size": 2}
    response = api.put("/api/settings/sms", json=body)
    assert response.status_code == 200 and "secret" not in response.text


def test_retry_uses_a_new_key_for_failures_and_the_same_one_for_lost_answers(api, codal, gateway):
    add_shareholders(api, 6)
    api.post("/api/shareholders/regroup", json={"count": 1})
    go_live(api)
    letter = invite(api, codal)
    gateway.results = [SendResult(True, "1"), SendResult(False, error="رد شد"), SendResult(False, error="بی‌پاسخ", uncertain=True)]
    text = api.get(f"/api/announcements/{letter}").json()["shareholder_text"]
    dispatch = api.post(f"/api/announcements/{letter}/approve", json={"text": text}).json()["dispatches"][0]
    assert (dispatch["status"], dispatch["sent"], dispatch["failed"], dispatch["error"]) == ("partial", 2, 4, "رد شد")
    first = list(gateway.calls)
    result = api.post(f"/api/dispatches/{dispatch['id']}/retry").json()
    assert (result["count"], result["status"], result["sent"]) == (4, "done", 6)
    retried = {people: key for key, people in gateway.calls[3:]}
    assert retried[first[2][1]] == first[2][0]  # lost answer: same key, so it cannot be charged twice
    assert retried[first[1][1]] != first[1][0]  # refused: a new key, or the gateway would repeat its refusal
    report = api.post(f"/api/dispatches/{dispatch['id']}/delivery").json()
    assert (report["count"], report["sent"], report["failed"]) == (2, 5, 1)


def test_three_failures_in_a_row_stop_the_bulk_send(api, codal, gateway):
    add_shareholders(api, 20)
    api.post("/api/shareholders/regroup", json={"count": 1})
    go_live(api)
    letter = invite(api, codal)
    gateway.results = [SendResult(False, error="اعتبار کافی نیست")] * 10
    detail = api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"}).json()
    assert len(gateway.calls) == 3
    assert detail["dispatches"][0]["status"] == "failed" and detail["dispatches"][0]["failed"] == 20
    assert detail["status"] == "pending_approval"  # back in the queue


def test_rehearsal_in_test_mode_does_not_block_the_real_send(api, codal, gateway):
    add_shareholders(api, 2)
    letter = invite(api, codal)
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"}).json()["status"] == "sent"
    assert api.post(f"/api/announcements/{letter}/requeue").status_code == 409
    go_live(api)
    assert api.post(f"/api/announcements/{letter}/requeue").json()["status"] == "pending_approval"
    assert api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"}).json()["status"] == "sent"


def test_restart_continues_an_interrupted_dispatch(api, codal, gateway, db):
    add_shareholders(api, 4)
    api.post("/api/shareholders/regroup", json={"count": 1})
    go_live(api)
    letter = invite(api, codal)
    api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"})
    from sqlalchemy import select

    dispatch = db.scalars(select(Dispatch).order_by(Dispatch.id.desc()).limit(1)).first()
    rows = db.scalars(select(MessageLog).where(MessageLog.dispatch_id == dispatch.id).order_by(MessageLog.id)).all()
    # As if the process died while the second request was on its way.
    rows[2].status = rows[3].status = "sending"
    key = rows[2].idempotency_key
    dispatch.status = "running"
    db.commit()
    gateway.calls.clear()
    dispatcher.resume_interrupted()
    assert gateway.calls == [(key, (rows[2].recipient, rows[3].recipient))]
    gateway.idempotent = False
    db.refresh(dispatch)
    db.refresh(rows[3])
    rows[3].status, dispatch.status = "sending", "running"
    db.commit()
    gateway.calls.clear()
    dispatcher.resume_interrupted()
    db.refresh(rows[3])
    assert gateway.calls == [] and rows[3].status == "unknown"


# --- Audiences ----------------------------------------------------------------------------------


def test_import_report(api):
    csv = "نام,موبایل\nعلی,۰۹۱۲۱۲۳۴۵۶۷\nعلی دوم,+98 912 123 4567\nرضا,123\nمریم,\nنمونه,09120000000\nزهرا,00989351234567\n"
    report = api.post("/api/shareholders/import", files={"file": ("a.csv", csv.encode("utf-8-sig"))}, data={"replace": "false"}).json()
    assert (report["total"], report["inserted"], report["duplicates"], report["invalid"]) == (5, 2, 1, 2)
    assert [row["row"] for row in report["invalid_rows"]] == [4, 5]
    replaced = api.post("/api/shareholders/import", files={"file": ("a.csv", "09121234567\n".encode())}, data={"replace": "true"}).json()
    assert replaced["inserted"] == 0
    assert api.get("/api/shareholders").json()["total"] == 1
    bad = api.post("/api/shareholders/import", files={"file": ("a.pdf", b"%PDF")})
    assert bad.status_code == 422 and "xlsx" in bad.json()["detail"]
    assert api.post("/api/shareholders/import", files={"file": ("a.csv", "نام\nعلی\n".encode())}).status_code == 422


def test_sample_file_can_be_imported_back(api):
    sample = api.get("/api/shareholders/sample")
    assert sample.content[:2] == b"PK" and "sample_shareholders.xlsx" in sample.headers["content-disposition"]
    report = api.post("/api/shareholders/import", files={"file": ("s.xlsx", sample.content)}).json()
    assert report["total"] == 0 and report["invalid"] == 0  # the grey examples are skipped


def test_regroup_by_size(api):
    add_shareholders(api, 10)
    result = api.post("/api/shareholders/regroup", json={"size": 3}).json()
    assert [g["total"] for g in result["groups"]] == [3, 3, 3, 1] and result["batch_count"] == 4
    assert api.post("/api/shareholders/regroup", json={}).status_code == 422


def test_vip_validation(api):
    created = add_vip(api).json()
    assert add_vip(api, "تکراری").status_code == 409
    assert add_vip(api, "بی‌نماد", "09124444444", all_symbols=False).status_code == 422
    body = {"full_name": "نام تازه", "mobile": "09121111111", "all_symbols": False, "symbol_ids": [api.get("/api/symbols").json()[0]["id"], 999]}
    updated = api.put(f"/api/vips/{created['id']}", json=body).json()
    assert updated["full_name"] == "نام تازه" and len(updated["symbol_ids"]) == 1


# --- Settings -----------------------------------------------------------------------------------


def test_settings_rules(api):
    live = {"sandbox": False, "provider": "farazsms"}
    assert api.put("/api/settings/sms", json=live).status_code == 422  # no credentials yet
    api.put("/api/settings/sms", json={**live, "sandbox": True, "api_key": "abcdefgh1234", "sender": "90008361"})
    kept = api.put("/api/settings/sms", json={**live, "sender": "90008361"}).json()  # key omitted: kept
    account = kept["accounts"]["farazsms"]
    assert kept["sandbox"] is False and account["api_key_hint"] == "…1234" and "api_key" not in account
    # Every gateway keeps its own credentials, and an incomplete one cannot go live.
    refused = api.put("/api/settings/sms", json={"sandbox": False, "provider": "melipayamak", "api_key": "x", "sender": "5000"})
    assert refused.status_code == 422 and "ملی‌پیامک" in refused.json()["detail"]
    switched = api.put("/api/settings/sms", json={"sandbox": True, "provider": "kavenegar", "api_key": "kave-5678", "sender": "1000"}).json()
    assert switched["accounts"]["kavenegar"]["api_key_hint"] == "…5678"
    assert switched["accounts"]["farazsms"]["api_key_hint"] == "…1234"
    assert {p["name"] for p in switched["providers"]} == {"farazsms", "ippanel", "kavenegar", "smsir", "melipayamak"}
    assert "{ناشناس}" in api.put("/api/settings/templates", json={"vip": "{ناشناس}", "shareholder": "{نماد}", "telegram": "{نماد}"}).json()["detail"]
    assert api.put("/api/settings/telegram", json={"enabled": True}).status_code == 422
    assert api.put("/api/settings/scheduler", json={"enabled": True, "interval_minutes": 10}).status_code == 200
    summary = api.get("/api/dashboard/summary").json()
    assert summary["auto_sync"] is True and summary["next_sync_at"]
    detail = api.put("/api/settings/scheduler", json={"enabled": True, "interval_minutes": 1}).json()["detail"]
    assert detail == "«فاصله‌ی بررسی خودکار» نباید کمتر از 5 باشد."
    preview = api.post("/api/settings/template-preview", json={"template": "{نماد}: {رویداد}", "audience": "shareholder"}).json()
    assert preview["text"].startswith("وثخوز: دعوت") and preview["pages"] == 1


def test_unknown_api_path_is_json_and_not_the_spa(api):
    response = api.get("/api/nope")
    assert response.status_code == 404 and "detail" in response.json()


def test_blacklisted_numbers_do_not_count_as_sent(api, codal, gateway):
    from app.services.sms.base import Receipt

    add_shareholders(api, 2)
    api.post("/api/shareholders/regroup", json={"count": 1})
    go_live(api)
    letter = invite(api, codal)
    gateway.results = [SendResult(True, "pack", receipts={"09120001001": Receipt("pack", "blacklist", "لیست سیاه")})]
    dispatch = api.post(f"/api/announcements/{letter}/approve", json={"text": "متن"}).json()["dispatches"][0]
    assert (dispatch["sent"], dispatch["failed"], dispatch["status"], dispatch["error"]) == (1, 1, "partial", "لیست سیاه")
```

---

## FILE: codal-sms-hub/backend/tests/test_clients.py

```python
"""Codal client and SMS gateways against mocked HTTP."""
from __future__ import annotations

import io
import json

import httpx
import pytest

from app.services.codal_client import CodalBlocked, CodalClient, CodalError, short_link
from app.services.content_reader import read_excel, read_pdf
from app.services.sms import Pattern
from app.services.sms.farazsms import FarazSMS
from app.services.sms.ippanel import IPPanel
from app.services.sms.kavenegar import Kavenegar
from app.services.sms.melipayamak import MeliPayamak
from app.services.sms.smsir import SMSIr
from app.textutils import to_fa_digits
from tests import fake_codal
from tests.fake_codal import FakeCodal


def codal(fake_or_handler) -> CodalClient:
    transport = fake_or_handler.transport if isinstance(fake_or_handler, FakeCodal) else httpx.MockTransport(fake_or_handler)
    return CodalClient(transport=transport, sleep=lambda _s: None, min_interval=0)


def test_search_parameters_and_paging():
    fake = FakeCodal()
    for number in range(45):
        fake.add(1000 + number, f"اطلاعیه {number}", day=f"1405/09/{number % 28 + 1:02d}")
    fake.letters.sort(key=lambda row: row["PublishDateTime"], reverse=True)
    letters = list(codal(fake).letters("وثخوز", "1405/09/01", "1405/09/30"))
    assert len(letters) == 45
    assert len({letter.tracing_no for letter in letters}) == 45
    request = fake.requests[0]
    params = dict(request.url.params)
    assert params["Symbol"] == "وثخوز" and params["Mains"] == params["Childs"] == "true"
    assert (params["FromDate"], params["ToDate"], params["PageNumber"]) == ("1405/09/01", "1405/09/30", "1")
    assert "Symbol=%D9%88%D8%AB%D8%AE%D9%88%D8%B2" in str(request.url)
    assert request.headers["referer"] == "https://codal.ir/" and "Mozilla" in request.headers["user-agent"]


def test_letters_outside_the_range_or_of_other_symbols_are_dropped():
    row = {"TracingNo": 1, "Symbol": "وثخوز", "Title": "الف", "PublishDateTime": "۱۴۰۵/۰۹/۱۰ ۱۰:۰۰:۰۰"}
    rows = [row, {**row, "TracingNo": 2, "PublishDateTime": "۱۴۰۴/۰۹/۱۰ ۱۰:۰۰:۰۰"}, {**row, "TracingNo": 3, "Symbol": "فولاد"}]
    client = codal(lambda _r: httpx.Response(200, json={"Total": 3, "Letters": rows}))
    assert [letter.tracing_no for letter in client.letters("وثخوز", "1405/09/01", "1405/09/30")] == [1]


def test_urls_are_resolved_against_the_site_root():
    fake = FakeCodal()
    fake.add(77, "عنوان", html="<html></html>", pdf=b"x", day="1405/09/10")
    letter = next(codal(fake).letters("وثخوز", "1405/09/01", "1405/09/30"))
    assert letter.pdf_url == "https://www.codal.ir/DownloadFile.aspx?hs=77&ft=1005&let=6"
    assert short_link(letter.url) == "codal.ir/Reports/Decision.aspx?LetterSerial=Serial77%3D%3D"


def test_retries_then_succeeds_and_gives_up_on_rate_limit():
    calls = []

    def flaky(_request):
        calls.append(1)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, json={"Total": 0, "Letters": []})

    assert list(codal(flaky).letters("وثخوز", "1405/09/01", "1405/09/30")) == []
    assert len(calls) == 2
    with pytest.raises(CodalBlocked):
        list(codal(lambda _r: httpx.Response(429)).letters("وثخوز", "1405/09/01", "1405/09/30"))


def test_captcha_page_is_never_taken_for_content():
    with pytest.raises(CodalBlocked):
        codal(lambda _r: httpx.Response(200, html=fake_codal.CAPTCHA)).page("https://www.codal.ir/x")
    with pytest.raises(CodalError):
        codal(lambda _r: httpx.Response(404)).page("https://www.codal.ir/x")


# --- Files --------------------------------------------------------------------------------------


def test_scanned_or_broken_pdf_yields_nothing():
    from pypdf import PdfWriter

    writer, blank = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=200, height=200)
    writer.write(blank)
    assert read_pdf(blank.getvalue()).text == ""
    assert read_pdf(b"not a pdf").text == ""


def test_excel_as_html_and_as_xlsx():
    import openpyxl

    table = "<html><table><tr><td>سود نقدی هر سهم (ریال)</td><td>۵۰۰</td></tr></table></html>"
    assert "سود نقدی هر سهم (ریال) | ۵۰۰" in read_excel(table.encode()).text
    book, output = openpyxl.Workbook(), io.BytesIO()
    book.active.append(["سود نقدی هر سهم (ریال)", 500])
    book.save(output)
    assert read_excel(output.getvalue()).text == "سود نقدی هر سهم (ریال) | 500"


# --- SMS gateways -------------------------------------------------------------------------------


class Recorder:
    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def __call__(self, request):
        self.requests.append(request)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response

    def body(self, index=-1):
        return json.loads(self.requests[index].content)


def gateway(cls, recorder, sender="90008361"):
    return cls("KEY", sender, transport=httpx.MockTransport(recorder), sleep=lambda _s: None)


FARAZ_OK = {"status": "success", "message": "", "data": {"id": 6976329, "type": "simple", "status": "in-queue"}}
IPPANEL_OK = {"data": {"message_outbox_ids": [1123544244]}, "meta": {"status": True, "message": "انجام شد"}}


def test_farazsms_simple_and_pattern_requests():
    recorder = Recorder(httpx.Response(200, json=FARAZ_OK))
    provider = gateway(FarazSMS, recorder)
    text = to_fa_digits("سود 500 ریال")
    result = provider.send_bulk(["09120000001", "09120000002"], text, "key-12345678")
    assert result.ok and result.message_id == "6976329"
    request = recorder.requests[0]
    assert str(request.url) == "https://api.iranpayamak.com/ws/v1/sms/simple"
    assert request.headers["api-key"] == "KEY" and request.headers["idempotency-key"] == "key-12345678"
    assert recorder.body() == {
        "text": text, "recipients": ["09120000001", "09120000002"], "line_number": "90008361", "number_format": "persian",
    }
    provider.send_single("09120000001", "codal.ir/a?b=1", "key-12345678")
    assert recorder.body()["number_format"] == "english"  # Persian digits would break the link
    provider.send_single("09120000001", text, "key-12345678", Pattern("abc", {"symbol": "وثخوز"}))
    assert str(recorder.requests[-1].url).endswith("/ws/v1/sms/pattern")
    assert recorder.body()["attributes"] == {"symbol": "وثخوز"} and recorder.body()["recipient"] == "09120000001"


def test_farazsms_errors():
    unauthorized = gateway(FarazSMS, Recorder(httpx.Response(401, json={"status": "error", "data": None, "message": "Unauthorized"})))
    assert "کلید API" in unauthorized.send_single("09120000001", "متن", "key-12345678").error
    poor = {"status": "success", "message": "", "data": {"id": 1, "status": "insufficient-balance"}}
    result = gateway(FarazSMS, Recorder(httpx.Response(200, json=poor))).send_single("09120000001", "متن", "key-12345678")
    assert not result.ok and "اعتبار" in result.error
    invalid = {"status": "error", "message": "", "data": {"line_number": ["خط نامعتبر است"]}}
    assert gateway(FarazSMS, Recorder(httpx.Response(422, json=invalid))).send_single("0912", "متن", "k").error == "خط نامعتبر است"


def test_farazsms_repeats_a_timeout_with_the_same_key():
    recorder = Recorder(httpx.ReadTimeout("t"), httpx.Response(200, json=FARAZ_OK))
    assert gateway(FarazSMS, recorder).send_single("09120000001", "متن", "key-12345678").ok
    assert [r.headers["idempotency-key"] for r in recorder.requests] == ["key-12345678"] * 2


def test_ippanel_requests():
    recorder = Recorder(httpx.Response(200, json=IPPANEL_OK))
    provider = gateway(IPPanel, recorder, "3000505")
    result = provider.send_bulk(["09120000001"], "متن", "k")
    assert result.ok and result.message_id == "1123544244"
    assert str(recorder.requests[0].url) == "https://edge.ippanel.com/v1/api/send"
    assert recorder.requests[0].headers["authorization"] == "KEY"
    assert recorder.body() == {
        "from_number": "+983000505", "sending_type": "webservice", "message": "متن", "params": {"recipients": ["+989120000001"]},
    }
    provider.send_single("09120000001", "متن", "k", Pattern("code1", {"a": "b"}))
    assert recorder.body() == {
        "from_number": "+983000505", "sending_type": "pattern", "code": "code1", "recipients": ["+989120000001"], "params": {"a": "b"},
    }


def test_ippanel_never_repeats_an_unanswered_request():
    recorder = Recorder(httpx.ReadTimeout("t"))
    result = gateway(IPPanel, recorder).send_single("09120000001", "متن", "k")
    assert result.uncertain and len(recorder.requests) == 1
    recorder = Recorder(httpx.ConnectError("refused"), httpx.Response(200, json=IPPANEL_OK))
    assert gateway(IPPanel, recorder).send_single("09120000001", "متن", "k").ok  # nothing had been sent


def form(request) -> dict[str, str]:
    from urllib.parse import parse_qsl

    return dict(parse_qsl(request.content.decode()))


def test_kavenegar():
    ok = {"return": {"status": 200, "message": "تایید شد"}, "entries": [
        {"messageid": 11, "status": 1, "statustext": "در صف ارسال", "receptor": "09120000001"},
        {"messageid": 12, "status": 14, "statustext": "بلاک شده", "receptor": "09120000002"}]}
    recorder = Recorder(httpx.Response(200, json=ok))
    provider = gateway(Kavenegar, recorder, "10004346")
    result = provider.send_bulk(["09120000001", "09120000002"], "سلام", "k")
    assert result.ok and result.receipts["09120000001"].message_id == "11" and result.receipts["09120000002"].status == "blacklist"
    assert str(recorder.requests[0].url) == "https://api.kavenegar.com/v1/KEY/sms/send.json"
    assert form(recorder.requests[0]) == {"receptor": "09120000001,09120000002", "message": "سلام", "sender": "10004346"}
    provider.send_single("09120000001", "سلام", "k", Pattern("tpl", {"token": "وثخوز"}))
    assert form(recorder.requests[-1]) == {"receptor": "09120000001", "template": "tpl", "token": "وثخوز"}
    status = {"return": {"status": 200}, "entries": [{"messageid": 11, "status": 10}]}
    assert gateway(Kavenegar, Recorder(httpx.Response(200, json=status))).delivery({"09120000001": "11"}) == {"09120000001": "delivered"}
    poor = {"return": {"status": 418, "message": "اعتبار حساب شما کافی نیست"}, "entries": None}
    assert "اعتبار" in gateway(Kavenegar, Recorder(httpx.Response(418, json=poor))).send_single("09120000001", "م", "k").error


def test_smsir():
    ok = {"status": 1, "message": "موفق", "data": {"packId": "2b99e63c-9bf8", "messageIds": [865, 0, None], "cost": 2.0}}
    recorder = Recorder(httpx.Response(200, json=ok))
    provider = gateway(SMSIr, recorder, "30004505000017")
    result = provider.send_bulk(["09120000001", "09120000002", "09120000003"], "سلام", "k")
    assert result.ok and result.message_id == "2b99e63c-9bf8"
    assert {m: r.status for m, r in result.receipts.items()} == {"09120000002": "blacklist", "09120000003": "failed"}
    assert recorder.requests[0].headers["x-api-key"] == "KEY" and recorder.body()["lineNumber"] == 30004505000017
    assert "عددی" in provider.send_single("09120000001", "م", "k", Pattern("abc", {})).error
    items = {"status": 1, "data": [{"messageId": 865, "mobile": 9120000001, "deliveryState": 1}]}
    recorder = Recorder(httpx.Response(200, json=items))
    assert gateway(SMSIr, recorder).delivery({"09120000001": "2b99e63c-9bf8"}) == {"09120000001": "delivered"}
    assert str(recorder.requests[0].url) == "https://api.sms.ir/v1/send/pack/2b99e63c-9bf8"
    poor = {"status": 102, "message": "اعتبار کافی نمیباشد", "data": None}
    assert "اعتبار" in gateway(SMSIr, Recorder(httpx.Response(400, json=poor))).send_bulk(["09120000001"], "م", "k").error


def test_melipayamak():
    def provider(recorder):
        transport = httpx.MockTransport(recorder)
        return MeliPayamak("PASS", "50001", "user", transport=transport, sleep=lambda _s: None)

    recorder = Recorder(httpx.Response(200, json={"Value": "4578412457", "RetStatus": 1, "StrRetStatus": "Ok"}))
    assert provider(recorder).send_bulk(["09120000001", "09120000002"], "سلام", "k").message_id == "4578412457"
    assert str(recorder.requests[0].url) == "https://rest.payamak-panel.com/api/SendSMS/SendSMS"
    assert form(recorder.requests[0]) == {
        "username": "user", "password": "PASS", "to": "09120000001,09120000002", "from": "50001", "text": "سلام", "isFlash": "false"}
    provider(recorder).send_single("09120000001", "", "k", Pattern("123", {"a": "وثخوز", "b": "۱"}))
    assert form(recorder.requests[-1])["text"] == "وثخوز;۱" and form(recorder.requests[-1])["bodyId"] == "123"
    poor = Recorder(httpx.Response(200, json={"Value": "2", "RetStatus": 1, "StrRetStatus": "Ok"}))
    assert "اعتبار" in provider(poor).send_bulk(["09120000001"], "م", "k").error


def test_delivery_reports():
    items = {"status": "success", "data": {"last_page": 1, "data": [
        {"destination": "09120000001", "status": "delivered"}, {"destination": "09120000002", "status": "blacklist"}]}}
    assert gateway(FarazSMS, Recorder(httpx.Response(200, json=items))).delivery({"09120000001": "5", "09120000002": "5"}) == {
        "09120000001": "delivered", "09120000002": "blacklist"}
    items = {"data": [{"id": 989120000009, "recipient": "+989120000001", "message_status": 4}], "meta": {"status": True}}
    assert gateway(IPPanel, Recorder(httpx.Response(200, json=items))).delivery({"09120000001": "5"}) == {"09120000001": "blacklist"}


@pytest.mark.parametrize("name", ["decision_word.pdf", "decision_browser.pdf"])
def test_persian_numbers_in_a_pdf_are_not_reversed(name):
    from pathlib import Path

    from app.services.extraction import extract, verify

    content = read_pdf((Path(__file__).parent / "fixtures" / name).read_bytes())
    title = "تصمیمات مجمع عمومی عادی سالیانه"
    fields = extract("assembly_decision", title, content, "1405/04/26").fields
    assert (fields["event_date"], fields["amount_or_percent"]) == ("1405/04/25", "1,250 ریال")
    assert verify(fields, content.text, content.second_reading) == {}
    # A figure the second library does not have at all is rejected.
    assert "amount_or_percent" in verify(fields, content.text, "متن دیگری با تاریخ ۱۴۰۵/۰۴/۲۵")


# --- Telegram and the optional LLM hook ---------------------------------------------------------


_REAL_CLIENT = httpx.Client


def patched_http(monkeypatch, handler):
    monkeypatch.setattr(httpx, "Client", lambda **_options: _REAL_CLIENT(transport=httpx.MockTransport(handler)))


def test_telegram(monkeypatch):
    from app.services import telegram
    from app.settings_store import TelegramSettings

    settings = TelegramSettings(enabled=True, bot_token="123:SECRET", chat_id="@channel")
    answers = {
        "getMe": {"ok": True, "result": {"id": 5, "username": "hub_bot"}},
        "getChat": {"ok": True, "result": {"title": "کانال"}},
        "getChatMember": {"ok": True, "result": {"status": "administrator"}},
        "sendMessage": {"ok": True, "result": {"message_id": 42}},
    }
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=answers[request.url.path.rsplit("/", 1)[1]])

    patched_http(monkeypatch, handler)
    assert telegram.publish(settings, "سلام") == (True, "42")
    assert json.loads(requests[0].content)["chat_id"] == "@channel"
    ok, message = telegram.test_connection(settings)
    assert ok and "hub_bot" in message
    answers["getChatMember"]["result"]["status"] = "member"
    assert telegram.test_connection(settings)[0] is False

    def unreachable(_request):
        raise httpx.ConnectError("https://api.telegram.org/bot123:SECRET/getMe")

    patched_http(monkeypatch, unreachable)
    ok, message = telegram.publish(settings, "سلام")
    assert not ok and "SECRET" not in message


def test_llm_suggestions_must_be_in_the_letter(monkeypatch):
    import dataclasses

    from app.services import llm_hook

    monkeypatch.setattr(llm_hook, "config", dataclasses.replace(llm_hook.config, llm_base_url="http://llm", llm_model="m"))
    answer = '{"event_date": "1405/04/25", "amount_or_percent": "999 ریال", "event_time": "", "event_location": "تهران، سالن همایش"}'
    reply = httpx.Response(
        200,
        json={"choices": [{"message": {"content": f"```json\n{answer}\n```"}}]},
        request=httpx.Request("POST", "http://llm/chat/completions"),
    )
    monkeypatch.setattr(llm_hook.httpx, "post", lambda *_args, **_options: reply)
    assert llm_hook.suggest("عنوان", "جلسه 1405/04/25 در تهران، سالن همایش، سود 500 ریال", {}) == {
        "event_date": "1405/04/25", "event_location": "تهران، سالن همایش",
    }
```

---

## FILE: codal-sms-hub/backend/tests/test_extraction.py

```python
from __future__ import annotations

import pytest

from app.services.classifier import classify
from app.services.content_reader import Content, read_html
from app.services.extraction import extract, unverified_values, verify
from tests import fake_codal


@pytest.mark.parametrize(
    "title, category, kind",
    [
        ("آگهی دعوت به مجمع عمومی عادی سالیانه دوره ۱۲ ماهه منتهی به ۱۴۰۴/۱۲/۲۹", "assembly", "assembly_invite"),
        ("تصمیمات مجمع عمومی عادی سالیانه دوره ۱۲ ماهه منتهی به ۱۴۰۵/۰۲/۳۱(اصلاحیه)", "assembly", "assembly_decision"),
        ("آگهی ثبت تصمیمات مجمع عمومی عادی بطور فوق العاده دوره ۱۲ ماهه منتهی به ۱۴۰۵/۱۲/۲۹", "assembly", "assembly_registration"),
        ("لغو آگهی (اطلاعیه) دعوت به مجمع عمومی", "assembly", "assembly_cancel"),
        ("زمانبندی پرداخت سود نقدی سال مالی منتهی به ۱۴۰۴/۱۲/۲۹", "dps", "dps_schedule"),
        ("پیشنهاد هیئت مدیره به مجمع عمومی فوق العاده در خصوص افزایش سرمایه", "capital", "capital_proposal"),
        ("تصمیمات هیئت مدیره درخصوص افزایش سرمایه", "capital", "capital_other"),
        ("زمان تشکیل جلسه هیئت مدیره درخصوص افزایش سرمایه", "capital", "capital_meeting"),
        ("مهلت استفاده از حق تقدم خرید سهام", "capital", "capital_rights"),
        ("اطلاعات و صورت‌های مالی میاندوره‌ای دوره ۶ ماهه منتهی به ۱۴۰۵/۰۶/۳۱ (حسابرسی شده)", "financial", "financial_statement"),
        ("گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به ۱۴۰۵/۰۸/۳۰", "financial", "monthly_report"),
        ("صورت وضعیت پورتفوی دوره ۱ ماهه منتهی به ۱۴۰۵/۰۸/۳۰", "financial", "portfolio"),
        ("توضیحات در خصوص اطلاعات و صورت های مالی منتشر شده", "disclosure", "clarification"),
        ("شفاف سازی در خصوص نوسان قیمت سهام", "disclosure", "clarification"),
        ("افشای اطلاعات بااهمیت - (برگزاری مزایده - گروه ب) منتهی به سال مالی ۱۴۰۵/۱۲/۲۹", "disclosure", "disclosure"),
        ("معرفی/تغییر در ترکیب اعضای هیئت‌مدیره", "disclosure", "board_change"),
        ("نامه", "other", "other"),
    ],
)
def test_classification(title, category, kind):
    assert classify(title) == (category, kind)


def test_letter_code_is_the_fallback():
    assert classify("اطلاعیه", "ن-۱۳") == ("dps", "dps_schedule")
    assert classify("اطلاعیه", "ن-۳۰")[0] == "financial"


INVITE = "آگهی دعوت به مجمع عمومی عادی سالیانه دوره ۱۲ ماهه منتهی به ۱۴۰۴/۱۲/۲۹"


def run(kind, title, html, publish="1405/04/10"):
    content = read_html(html)
    result = extract(kind, title, content, publish)
    assert verify(result.fields, f"{title}\n{content.text}") == {}
    return result


def test_invitation():
    result = run("assembly_invite", INVITE, fake_codal.invitation("۱۴۰۵/۰۴/۲۵"))
    assert result.issues == []
    assert result.fields["event_date"] == "1405/04/25"  # not the fiscal year end
    assert result.fields["event_time"] == "10:00"
    assert result.fields["event_location"] == "اهواز، کیانپارس، سالن همایش شرکت"
    assert result.fields["event"] == "دعوت به مجمع عمومی عادی سالیانه"


def test_invitation_without_a_date_goes_to_review():
    html = fake_codal.page("<p>از سهامداران دعوت می شود در جلسه مجمع عمومی عادی سالیانه شرکت حضور یابند. جزئیات در پیوست است.</p>")
    result = run("assembly_invite", INVITE, html)
    assert result.fields["event_date"] == ""
    assert any("تاریخ برگزاری" in issue for issue in result.issues)


def test_two_possible_dates_are_not_guessed():
    text = "جلسه مجمع در ساعت 10:00 مورخ 1405/04/25 تشکیل می شود.\nجلسه مجمع در ساعت 10:00 مورخ 1405/04/28 تشکیل می شود."
    result = extract("assembly_invite", INVITE, Content(text=text), "1405/04/10")
    assert result.fields["event_date"] == ""
    assert any("چند تاریخ" in issue for issue in result.issues)


DECISIONS = "تصمیمات مجمع عمومی عادی سالیانه دوره ۱۲ ماهه منتهی به ۱۴۰۴/۱۲/۲۹"


def test_decisions_take_the_dividend_not_the_eps():
    result = run("assembly_decision", DECISIONS, fake_codal.decisions("۱۴۰۵/۰۴/۲۵"), "1405/04/26")
    assert result.issues == []
    assert result.fields["amount_or_percent"] == "1,250 ریال"
    assert result.fields["key_fact"] == "سود نقدی هر سهم: 1,250 ریال"
    assert result.fields["event_date"] == "1405/04/25"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("مقرر شد مبلغ 500 ریال سود به ازای هر سهم تقسیم شود", "500 ریال"),
        ("سود نقدی هر سهم (ریال) | 1،500", "1,500 ریال"),
        ("سود نقدی هر سهم (ریال) | 0", "0 ریال"),
        ("سود نقدی هر سهم (ریال) | 500 | 300", ""),  # two columns, unknown which year
        ("سود نقدی هر سهم | 500", ""),  # no unit
        ("سود نقدی هر سهم (ریال) | 1/500", ""),  # 1.5 or 1500?
        ("سود (زیان) خالص هر سهم- ریال | 500", ""),
        ("سود نقدی هر سهم (ریال) | 500\nمبلغ 700 ریال سود به ازای هر سهم", ""),
    ],
)
def test_dividend_wordings(text, expected):
    result = extract("assembly_decision", DECISIONS, Content(text=text), "1405/04/26")
    assert result.fields["amount_or_percent"] == expected
    assert bool(result.issues) == (expected == "")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("درصد افزایش سرمایه | 100", "100 درصد"),
        ("افزایش سرمایه به میزان 12/5 درصد", "12/5 درصد"),
        ("افزایش سرمایه از مبلغ 3,000,000 به 6,000,000 میلیون ریال", "از 3,000,000 میلیون ریال به 6,000,000 میلیون ریال"),
        ("افزایش سرمایه از محل سود انباشته 60 درصد و از محل مطالبات 40 درصد", ""),
    ],
)
def test_capital_increase(text, expected):
    result = extract("capital_proposal", "پیشنهاد هیئت مدیره در خصوص افزایش سرمایه", Content(text=text), "1405/04/26")
    assert result.fields["amount_or_percent"] == expected


def test_dividend_schedule_range():
    text = "سود سهامداران حقیقی از تاریخ ۱۴۰۵/۰۶/۰۱ لغایت ۱۴۰۵/۰۸/۳۰ از طریق سجام پرداخت می شود"
    result = extract("dps_schedule", "زمانبندی پرداخت سود", Content(text=text), "1405/05/20")
    assert (result.fields["event_date"], result.fields["event_end_date"]) == ("1405/06/01", "1405/08/30")


def test_statement_eps_comes_from_the_column_of_the_period():
    title = "اطلاعات و صورت‌های مالی میاندوره‌ای دوره ۶ ماهه منتهی به ۱۴۰۵/۰۶/۳۱ (حسابرسی نشده)"
    result = run("financial_statement", title, fake_codal.statement("۱۴۰۵/۰۶/۳۱"), "1405/07/30")
    assert result.fields["eps"] == "زیان هر سهم: 321 ریال"
    assert result.fields["event"] == "صورت های مالی 6 ماهه منتهی به 1405/06/31 (حسابرسی نشده) منتشر شد"


def test_disclosure_topic_and_subsidiary():
    title = "افشای اطلاعات بااهمیت - (برگزاری مزایده - گروه ب) منتهی به سال مالی ۱۴۰۵/۱۲/۲۹"
    result = extract("disclosure", title, Content(text="متن"), "1405/07/30")
    assert result.fields["event"] == "خبر مهم شرکت: برگزاری مزایده"
    title = "صورت‌های مالی سال مالی منتهی به ۱۴۰۴/۱۲/۲۹ (حسابرسی شده) (شرکت توسعه فناوری فردا)"
    fields = extract("financial_statement", title, Content(text="متن"), "1405/07/30").fields
    assert fields["subsidiary"] == "شرکت توسعه فناوری فردا"
    assert "شرکت توسعه فناوری فردا" in fields["event"]


def test_guardrail_rejects_what_is_not_in_the_letter():
    source = "سود نقدی هر سهم 1,250 ریال در تاریخ 1405/04/25"
    good = {"event_date": "1405/04/25", "amount_or_percent": "1,250 ریال"}
    assert verify(good, source) == {}
    assert set(verify({"event_date": "1405/04/26", "amount_or_percent": "250 ریال"}, source)) == {"event_date", "amount_or_percent"}


def test_edited_text_is_checked_against_the_letter():
    source = "سود نقدی هر سهم 1,250 ریال در تاریخ 1405/04/25"
    assert unverified_values("سود ۱۲۵۰ ریال، ۱۴۰۵/۰۴/۲۵، کد ۱۲۳", source, "123") == []
    assert unverified_values("سود ۱۵۲۰ ریال، ۱۴۰۵/۰۴/۲۶", source) == ["1405/04/26", "1520"]


def test_hidden_markup_and_scripts_are_ignored():
    text = read_html(fake_codal.page("<p>متن</p>", "var a = 'اسکریپت';")).text
    assert "پنهان" not in text and "اسکریپت" not in text
    assert "شرکت: سرمایه گذاری توسعه خوزستان | نماد: وثخوز" in text
```

---

## FILE: codal-sms-hub/backend/tests/test_text.py

```python
from __future__ import annotations

from datetime import datetime

import pytest

from app.textutils import finalize_sms, match_text, normalize_mobile, sms_info, symbol_key
from app.timeutils import jalali_to_gregorian, normalize_jalali, parse_publish_datetime, to_jalali


@pytest.mark.parametrize(
    "raw",
    ["09121234567", "9121234567", "+989121234567", "00989121234567", "989121234567", "۰۹۱۲۱۲۳۴۵۶۷", "٠٩١٢١٢٣٤٥٦٧",
     "0912 123 4567", "0912-123-4567", 9121234567, 9121234567.0, "9121234567.0", "+98 (0) 912 123 4567", "09121234567 - 02112345678"],
)
def test_mobile_forms(raw):
    assert normalize_mobile(raw) == "09121234567"


@pytest.mark.parametrize("raw", [None, "", "0912123456", "091212345678", "02112345678", "سلام", True, 912.5])
def test_bad_mobiles(raw):
    assert normalize_mobile(raw) is None


@pytest.mark.parametrize("length, pages", [(0, 0), (1, 1), (70, 1), (71, 2), (134, 2), (135, 3), (201, 3), (202, 4)])
def test_sms_pages(length, pages):
    assert sms_info("س" * length)["pages"] == pages


def test_emoji_counts_as_two_characters():
    assert sms_info("📢")["chars"] == 2


def test_shareholder_sms_has_no_zwnj_and_links_keep_english_digits():
    assert finalize_sms("می‌شود 12", "shareholder", "fa") == "می شود ۱۲"
    assert finalize_sms("کد ۱۲ codal.ir/a?x=34", "vip", "fa") == "کد 12 codal.ir/a?x=34"


def test_letters_are_unified():
    assert symbol_key("كگل") == symbol_key("کگل ")
    assert match_text("هيأت‌مديره ۱،۵۰۰ ٪") == "هیات مدیره 1,500 %"


def test_jalali():
    assert normalize_jalali("۱۴۰۵/۹/۵") == "1405/09/05"
    assert normalize_jalali("1405/12/30") is None  # 1405 is not a leap year
    assert normalize_jalali("1403/12/30") == "1403/12/30"
    assert jalali_to_gregorian("1405/10/01").isoformat() == "2026-12-22"
    text, utc = parse_publish_datetime("۱۴۰۵/۰۷/۰۷ ۱۸:۱۷:۴۴")
    assert text == "1405/07/07 18:17:44"
    assert utc == datetime(2026, 9, 29, 14, 47, 44)
    assert to_jalali(utc) == "1405/07/07 18:17"
```

---

## FILE: codal-sms-hub/Dockerfile

```dockerfile
# --- Stage 1: React build ---------------------------------------------------
FROM node:20-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- Stage 2: FastAPI serving /api and the built frontend -------------------
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=frontend /frontend/dist /app/frontend/dist

# The persistent disk is mounted here (see liara.json).
RUN mkdir -p /app/data
EXPOSE 8000

# One process on purpose: the send queue and the scheduler live inside it.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
```

---

## FILE: codal-sms-hub/liara.json

```json
{
  "platform": "docker",
  "port": 8000,
  "build": {
    "location": "germany"
  },
  "disks": [
    {
      "name": "data",
      "mountTo": "/app/data"
    }
  ],
  "healthCheck": {
    "command": "CMD python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5)\" || exit 1",
    "interval": 30,
    "timeout": 15,
    "retries": 3,
    "startPeriod": 20
  }
}
```

---

## FILE: codal-sms-hub/README-FA.md

```markdown
# سامانه اطلاع‌رسانی کدال

اطلاعیه‌های کدال را برای نمادهای دلخواه جمع می‌کند، داده‌های مهم را از متن بیرون می‌کشد و پیامک می‌فرستد:
به مدیران بلافاصله، و به سهامداران پس از تایید شما. انتشار در کانال تلگرام هم اختیاری است.

- **بک‌اند:** Python 3.11، FastAPI، SQLAlchemy، SQLite
- **فرانت‌اند:** React 18، TypeScript، Vite، Tailwind CSS
- **استقرار:** یک کانتینر Docker روی پورت ۸۰۰۰

---

## ۱. استقرار روی لیارا

### الف) ساخت برنامه و دیسک
1. در [کنسول لیارا](https://console.liara.ir) یک برنامه با پلتفرم **Docker** بسازید. **موقعیت ایران** را انتخاب کنید تا کدال و پنل پیامک در دسترس باشند.
2. در بخش **دیسک‌ها**ی برنامه، دیسکی با نام دقیق `data` بسازید (۱ گیگابایت کافی است).
   فایل `liara.json` این دیسک را به مسیر `/app/data` وصل می‌کند. پایگاه داده آنجا ذخیره می‌شود؛ **بدون دیسک، با هر استقرار همه‌ی اطلاعات پاک می‌شود.**

### ب) متغیرهای محیطی
در **تنظیمات ← متغیرهای محیطی** این سه مورد را اضافه کنید:

| متغیر | مقدار |
| --- | --- |
| `ADMIN_USERNAME` | نام کاربری دلخواه |
| `ADMIN_PASSWORD` | یک رمز قوی |
| `JWT_SECRET_KEY` | رشته‌ی تصادفی حداقل ۳۲ نویسه‌ای (`openssl rand -hex 32`) |

بقیه‌ی متغیرها اختیاری‌اند و در `.env.example` توضیح داده شده‌اند.
متغیرها را در `liara.json` ننویسید، چون استقرار بعدی متغیرهای کنسول را پاک می‌کند.

### ج) ارسال کد
فایل zip را باز کنید و در پوشه‌ی `codal-sms-hub` (همان پوشه‌ای که `liara.json` در آن است) اجرا کنید:

```bash
npm install -g @liara/cli
liara login
liara deploy --app نام-برنامه-شما
```

اگر از کنسول کد را بارگذاری می‌کنید، `liara.json` و `Dockerfile` باید مستقیماً در ریشه‌ی چیزی باشند که بارگذاری می‌کنید، نه داخل یک پوشه‌ی دیگر.

ساخت برنامه روی سرور آلمان لیارا انجام می‌شود (`build.location` در `liara.json`)، چون دانلود پکیج‌ها از ایران محدودیت دارد. این فقط محل **ساخت** است و برنامه در ایران اجرا می‌شود. اگر سرور آلمان در دسترس نبود، مقدار آن را `iran` بگذارید.

### د) اولین ورود
نشانی برنامه را باز کنید و با نام کاربری و رمز بالا وارد شوید. **حالت تست روشن است** و هیچ پیامکی واقعاً ارسال نمی‌شود.

---

## ۲. راه‌اندازی در پنل

1. **تنظیمات ← بررسی خودکار ← «تست اتصال به کدال»** را بزنید تا مطمئن شوید سرور به کدال دسترسی دارد.
2. **مدیریت نمادها:** `وثخوز` از قبل هست. نمادهای مدیرعامل را اضافه کنید.
3. **مخاطبین:** فایل نمونه را دانلود، پر و وارد کنید. مدیران را در زبانه‌ی «افراد خاص» اضافه کنید.
4. **داشبورد ← «بررسی آنلاین کدال»** را بزنید. پیامک مدیران و پیش‌نویس سهامداران دیده می‌شود.
5. **صف تایید ارسال:** متن را بررسی و در حالت تست ارسال کنید.
6. وقتی مطمئن شدید، در **تنظیمات ← پنل پیامک** پنل خود را انتخاب کنید، اطلاعات آن را وارد کنید، «حالت تست» را خاموش و ذخیره کنید.
   بعد «تست اتصال و موجودی» و «ارسال پیامک آزمایشی» به شماره‌ی خودتان را بزنید.

### پنل‌های پیامک

| پنل | چه چیزی لازم است | گزارش تحویل |
| --- | --- | --- |
| فراز اس‌ام‌اس | کلید API، شماره خط | دارد |
| IPPanel و پنل‌های هم‌خانواده | کلید API، شماره خط | دارد |
| کاوه‌نگار | کلید API، شماره خط | دارد |
| SMS.ir | کلید API، شماره خط | دارد |
| ملی‌پیامک / فراپیامک | نام کاربری، رمز، شماره خط | در خود پنل |

- فراز اس‌ام‌اس امروز وب‌سرویس مستقل خودش را دارد (`api.iranpayamak.com`). اگر کلید شما مال پنلی از خانواده‌ی IPPanel است، گزینه‌ی IPPanel را انتخاب کنید.
- اطلاعات هر پنل جدا ذخیره می‌شود و می‌توانید بین آن‌ها جابه‌جا شوید.
- برای افزودن پنل تازه، یک کلاس در `backend/app/services/sms/` بنویسید و نامش را در `constants.py` و `sms/__init__.py` اضافه کنید.

---

## ۳. نکته‌های مهم

- **عددها حدس زده نمی‌شوند.** تاریخ و مبلغ فقط وقتی در پیامک می‌آید که عیناً در متن اطلاعیه باشد. اگر متن خوانا نباشد یا چند عدد متفاوت پیدا شود، اطلاعیه «نیاز به بررسی دستی» می‌گیرد.
- **پیامک مدیران بدون تایید می‌رود.** اطلاعیه‌ی قدیمی‌تر از ۷۲ ساعت خودکار ارسال نمی‌شود (قابل تغییر در تنظیمات).
- **ارسال دوباره:** اگر پاسخ پنل نرسد، وضعیت «نامشخص» می‌شود و بدون تایید شما دوباره ارسال نمی‌شود تا کسی پیامک تکراری نگیرد.
- **پترن:** اگر کد پترن وارد کنید، متن را خود پنل پیامک می‌سازد و ویرایش متن در صف تایید روی پیامک نهایی اثر ندارد.
- **تلگرام:** از سرور داخل ایران معمولاً به «نشانی واسط» یا «پروکسی» نیاز دارد (تنظیمات ← تلگرام).
- **فقط یک نمونه** از برنامه را اجرا کنید؛ صف ارسال داخل همان پردازش است.
- **پشتیبان:** از فایل `/app/data/codal_sms.db` نسخه بگیرید. کلید پنل پیامک هم در همین فایل است.

---

## ۴. اجرای محلی

با Docker:

```bash
cp .env.example .env        # رمز و کلید JWT را پر کنید
docker build -t codal-sms-hub .
docker run --env-file .env -p 8000:8000 -v "$(pwd)/data:/app/data" codal-sms-hub
```

سپس `http://localhost:8000` را باز کنید.

برای توسعه، بدون Docker:

```bash
# ترمینال ۱
cd backend
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# ترمینال ۲
cd frontend
npm install
npm run dev                 # http://localhost:5173
```

تست‌ها: `cd backend && python -m pytest` و بررسی نوع‌ها: `cd frontend && npm run typecheck`

---

## ۵. رفع اشکال

| نشانه | کار |
| --- | --- |
| «ارتباط با کدال برقرار نشد» | برنامه را در موقعیت ایران اجرا کنید یا `CODAL_PROXY` بدهید |
| «کدال تعداد درخواست‌ها را محدود کرده است» | چند دقیقه صبر کنید؛ `CODAL_MIN_INTERVAL` یا فاصله‌ی بررسی خودکار را بیشتر کنید |
| بعد از استقرار، اطلاعات پاک شد | دیسک `data` ساخته یا به `/app/data` وصل نشده است |
| خطای `database is locked` | `SQLITE_JOURNAL_MODE=DELETE` بگذارید |
| ساخت برنامه هنگام `npm` یا `pip` متوقف شد | دوباره مستقر کنید؛ اگر تکرار شد `build.location` را عوض کنید |
| رمز را فراموش کرده‌اید | `ADMIN_PASSWORD` را عوض و برنامه را دوباره راه‌اندازی کنید |
```