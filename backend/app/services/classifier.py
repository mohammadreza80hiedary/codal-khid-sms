"""Rule-based classification of Codal letters from the title, with LetterCode as a fallback."""
from __future__ import annotations

import re

from ..textutils import match_text

# First match wins, so the specific rules come before the general ones.
# «پیشنهاد هیئت‌مدیره به مجمع ... افزایش سرمایه» is a capital increase, not an assembly, and
# «توضیحات در خصوص صورت‌های مالی منتشر شده» is a clarification, not a financial statement.
_RULES: list[tuple[str, str, str]] = [
    (r"لغو .*دعوت|لغو مجمع", "assembly", "assembly_cancel"),
    (r"شفاف ?سازی|توضیحات در خصوص|توضیحات درباره|نوسان قیمت|کنفرانس اطلاع ?رسانی", "disclosure", "clarification"),
    (r"زمان ?بندی پرداخت سود|پرداخت سود|توزیع سود|تقسیم سود", "dps", "dps_schedule"),
    (r"مهلت استفاده از حق تقدم|پذیره نویسی", "capital", "capital_rights"),
    (r"زمان تشکیل جلسه هیات مدیره .*افزایش سرمایه", "capital", "capital_meeting"),
    (r"پیشنهاد هیات مدیره .*افزایش سرمایه", "capital", "capital_proposal"),
    (r"افزایش سرمایه|حق تقدم|کاهش سرمایه", "capital", "capital_other"),
    (r"افشای? اطلاعات|اطلاعات با ?اهمیت", "disclosure", "disclosure"),
    (r"گزارش (?:فعالیت )?هیات مدیره", "financial", "board_report"),
    (r"گزارش فعالیت ماهانه|فعالیت ماهانه", "financial", "monthly_report"),
    (r"پو?رتفوی|سبد سرمایه ?گذاری", "financial", "portfolio"),
    (r"صورت ?های مالی|صورت مالی|گزارش تفسیری|پیش ?بینی عملکرد", "financial", "financial_statement"),
    (r"ثبت .*مجمع|ثبت صورت ?جلسه", "assembly", "assembly_registration"),
    (r"(?:خلاصه )?تصمیمات مجمع|نتایج مجمع", "assembly", "assembly_decision"),
    (r"دعوت .*مجمع|آگهی .*مجمع|مجمع", "assembly", "assembly_invite"),
    (r"سود نقدی|سود سهام|سود تقسیمی", "dps", "dps_schedule"),
    (r"اعضای هیات مدیره|هیات مدیره|مدیر ?عامل|مدیریت", "disclosure", "board_change"),
    (r"قرارداد|مناقصه|مزایده|کمیته حسابرسی|کنترل ?های داخلی", "disclosure", "disclosure"),
]

# Codal letter codes: ن-۱۰ statements, ن-۱۳ dividend schedule, ن-۲۰ disclosure, ن-۳۰ monthly
# activity, ن-۵۰/۵۲/۵۶ assemblies, ن-۶۰ capital increase. Only the tens digit is used beyond ۱۳.
_LETTER_TENS = {
    "1": ("financial", "financial_statement"),
    "2": ("disclosure", "disclosure"),
    "3": ("financial", "monthly_report"),
    "4": ("disclosure", "board_change"),
    "5": ("assembly", "assembly_other"),
    "6": ("capital", "capital_other"),
}


def classify(title: str, letter_code: str = "") -> tuple[str, str]:
    """Return (category, kind). `kind` decides which fields are extracted and required."""
    text = match_text(title)
    for pattern, category, kind in _RULES:
        if re.search(pattern, text):
            return category, kind
    code = re.search(r"(\d{2})\s*$", match_text(letter_code))
    if code:
        if code.group(1) == "13":
            return "dps", "dps_schedule"
        return _LETTER_TENS.get(code.group(1)[0], ("other", "other"))
    return "other", "other"
