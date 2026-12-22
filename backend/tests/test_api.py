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
