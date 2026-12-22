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
