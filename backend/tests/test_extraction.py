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
