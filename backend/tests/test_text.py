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
