"""SMS and Telegram templates with Persian placeholders such as {نماد}."""
from __future__ import annotations

import re
from typing import Any

from ..constants import CATEGORY_SMS
from ..textutils import apply_digits, clean_text, finalize_sms
from .codal_client import short_link

PLACEHOLDERS = {
    "نماد": "نماد بورسی",
    "شرکت": "نام شرکت",
    "دسته": "دسته‌بندی کوتاه اطلاعیه",
    "عنوان": "عنوان کامل اطلاعیه در کدال",
    "رویداد": "شرح ساده‌ی رویداد (مناسب سهامداران)",
    "نکته": "مهم‌ترین داده‌ی استخراج‌شده (سود، درصد و ...)",
    "مبلغ": "مبلغ یا درصد همراه با برچسب آن",
    "تاریخ_رویداد": "تاریخ برگزاری یا شروع",
    "تاریخ_پایان": "تاریخ پایان مهلت",
    "زمان_و_مکان": "ساعت و محل برگزاری",
    "تاریخ_انتشار": "تاریخ و ساعت انتشار در کدال",
    "کد_رهگیری": "کد رهگیری کدال",
    "لینک": "لینک اطلاعیه در کدال",
}
_PLACEHOLDER = re.compile(r"\{\s*([^{}\n]+?)\s*\}")


class TemplateError(ValueError):
    pass


def validate_template(template: str) -> None:
    unknown = sorted({name for name in _PLACEHOLDER.findall(template) if name not in PLACEHOLDERS})
    if unknown:
        raise TemplateError("این متغیرها شناخته‌شده نیستند: " + "، ".join("{" + name + "}" for name in unknown))
    if not template.strip():
        raise TemplateError("قالب نمی‌تواند خالی باشد.")


def render(template: str, values: dict[str, str]) -> str:
    """Fill a template. A line whose placeholders are all empty disappears, label included."""
    lines = []
    for line in template.replace("\r\n", "\n").split("\n"):
        names = _PLACEHOLDER.findall(line)
        if names and not any(values.get(name) for name in names):
            continue
        filled = _PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), line)
        if not all(values.get(name) for name in names):  # tidy the separators around the gap
            filled = re.sub(r"(?:\s*[|،:-]\s*)+$", "", re.sub(r"\(\s*\)", "", filled))
        lines.append(filled.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def template_values(announcement: Any, fields: dict[str, Any] | None = None) -> dict[str, str]:
    """Placeholder values of one announcement."""
    data = fields if fields is not None else (announcement.extracted or {})
    amount, label = data.get("amount_or_percent") or "", data.get("amount_label") or ""
    if amount and label:
        amount = f"{label} {amount}" if amount.startswith("از ") else f"{label}: {amount}"
    values = {
        "نماد": announcement.symbol,
        "شرکت": announcement.company_name,
        "دسته": CATEGORY_SMS.get(announcement.category, CATEGORY_SMS["other"]),
        "عنوان": announcement.title,
        "رویداد": data.get("event") or announcement.title,
        "نکته": data.get("key_fact") or "",
        "مبلغ": amount,
        "تاریخ_رویداد": data.get("event_date") or "",
        "تاریخ_پایان": data.get("event_end_date") or "",
        "زمان_و_مکان": data.get("event_time_location") or "",
        "تاریخ_انتشار": (announcement.publish_datetime or "")[:16],
        "کد_رهگیری": str(announcement.tracing_no),
        "لینک": short_link(announcement.codal_url) if announcement.codal_url else "",
    }
    return {key: " ".join(clean_text(value).split()) for key, value in values.items()}


def render_sms(template: str, announcement: Any, audience: str, digits: str, fields: dict[str, Any] | None = None) -> str:
    return finalize_sms(render(template, template_values(announcement, fields)), audience, digits)


def render_telegram(template: str, announcement: Any) -> str:
    values = template_values(announcement)
    values["لینک"] = announcement.codal_url
    # Persian digits everywhere except inside the link line.
    text = render(template, values)
    return "\n".join(line if "http" in line else apply_digits(line, "fa") for line in text.split("\n"))[:4000]


def parse_pattern_vars(spec: str) -> dict[str, str]:
    """'name={نماد}' lines -> {'name': '{نماد}'}."""
    result = {}
    for line in spec.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            continue
        name, separator, template = line.partition("=")
        if not separator or not re.fullmatch(r"[\w-]+", name.strip()):
            raise TemplateError(f"این سطر متغیر پترن درست نیست: «{line.strip()}»")
        validate_template(template)
        result[name.strip()] = template.strip()
    return result


def render_pattern_vars(spec: str, announcement: Any, audience: str, digits: str) -> dict[str, str]:
    values = template_values(announcement)
    rendered = {}
    for name, template in parse_pattern_vars(spec).items():
        text = _PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), template)
        # Gateways reject empty variables.
        rendered[name] = finalize_sms(text, audience, digits) or "-"
    return rendered
