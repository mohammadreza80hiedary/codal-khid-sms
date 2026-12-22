"""Deterministic extraction of the facts an SMS may state, and the guardrail that checks them.

Nothing here computes, converts or infers a figure. Each value is cut out of the letter by a pattern
anchored on its label; when the label is missing, or two different values fit, the field stays empty
and the letter goes to manual review.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..textutils import URL_RE, match_text
from ..timeutils import jalali_to_gregorian
from .content_reader import Content

MONTHS = "فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند".split()
# A whole figure, never a slice of one: «1/500» or «1.500» must not be read as 1 or 500.
_NUM = r"(?<![\d,./])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?![\d]|[,./]\d)"
_PERCENT = rf"(?:{_NUM}|(?<![\d,./])\d+/\d{{1,2}}(?![\d,./]))"  # «12/5 درصد» is twelve and a half
_MONEY_UNIT = r"(?:هزار |میلیون |میلیارد )?(?:ریال|تومان)"

_DATE = re.compile(
    r"(?<![\d/])(?P<y>1[34]\d{2})\s?[/\-.]\s?(?P<m>\d{1,2})\s?[/\-.]\s?(?P<d>\d{1,2})(?![\d/])"
    r"|(?<![\d/])(?P<d2>\d{1,2})\s?/\s?(?P<m2>\d{1,2})\s?/\s?(?P<y2>1[34]\d{2})(?![\d/])"
    rf"|(?<!\d)(?P<d3>\d{{1,2}})\s?(?:ام )?(?P<m3>{'|'.join(MONTHS)})(?: ماه)?(?: سال)? (?P<y3>1[34]\d{{2}})(?!\d)"
)
_ANY_DATE = re.sub(r"\(\?P<\w+>", "(?:", _DATE.pattern)  # same pattern without group names, for embedding
_TIME = re.compile(
    r"ساعت\s*[:|]?\s*(?P<h>[01]?\d|2[0-3])(?:\s*:\s*(?P<min>[0-5]\d))?(?![\d/])(?:\s*(?P<part>صبح|ظهر|بعد ?از ?ظهر|عصر))?"
)
_PLACE = re.compile(
    r"(?:محل|مکان|به نشانی|نشانی|به آدرس|آدرس)(?: برگزاری| تشکیل)?(?: مجمع| جلسه)?\s*[:|]?\s*"
    r"(?P<place>[^\n|]{6,140}?)"
    r"(?=\s*(?:\||\n|$|؛|\. |\.$|(?:تشکیل|برگزار|منعقد) (?:می|خواهد|گرد|شد)|حضور به ?هم|از کلیه|دستور جلسه|جهت|تاریخ|ساعت|مورخ))"
)

# How strongly the words around a date say "this is when the event takes place".
_DATE_HINTS = [
    (r"تاریخ (?:برگزاری|تشکیل|مجمع|جلسه)", 7),
    (r"مورخه?", 4),
    (r"در تاریخ", 3),
    (r"(?:شنبه|جمعه)", 2),
    (r"ساعت", 3),
    (r"تشکیل|برگزار|منعقد", 2),
    (r"منتهی به|سال مالی|دوره مالی|پایان دوره", -14),
    (r"تاریخ (?:انتشار|ثبت|تایید|ارسال|درج|صدور)|شماره ثبت|روزنامه|نامه شماره|مصوب", -9),
    (r"(?:برگه|کارت) ورود|دریافت|مراجعه", -7),
]
DATE_MARGIN = 4


@dataclass
class Fact:
    value: str
    evidence: str


@dataclass
class Extraction:
    fields: dict[str, Any] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)


# --- Building blocks ----------------------------------------------------------------------------


def _date_value(match: re.Match[str]) -> str | None:
    g = match.groupdict()
    if g["y"]:
        parts = g["y"], g["m"], g["d"]
    elif g["y2"]:
        parts = g["y2"], g["m2"], g["d2"]
    else:
        parts = g["y3"], str(MONTHS.index(g["m3"]) + 1), g["d3"]
    text = f"{parts[0]}/{int(parts[1]):02d}/{int(parts[2]):02d}"
    return text if jalali_to_gregorian(text) else None


def find_dates(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), value) for m in _DATE.finditer(text) if (value := _date_value(m))]


def _snippet(text: str, start: int, end: int, margin: int = 60) -> str:
    return " ".join(text[max(0, start - margin) : end + margin].split())


def _event_date(text: str, accept: Callable[[str], bool]) -> tuple[Fact | None, bool, int]:
    """Best-scoring date that passes `accept`. Returns (fact, ambiguous, position)."""
    dates = find_dates(text)
    scored: list[tuple[int, int, str]] = []
    for index, (start, end, value) in enumerate(dates):
        # Hints belong to the nearest date, so the window stops at the neighbouring dates.
        left_edge = max(start - 55, dates[index - 1][1] if index else 0)
        right_edge = min(end + 55, dates[index + 1][0] if index + 1 < len(dates) else len(text))
        left, right = text[left_edge:start], text[end:right_edge].split("\n")[0]
        score = sum(weight for pattern, weight in _DATE_HINTS if re.search(pattern, left))
        score += sum(weight for pattern, weight in _DATE_HINTS if weight > 0 and re.search(pattern, right))
        if score > 0 and accept(value):
            scored.append((score, start, value))
    if not scored:
        return None, False, -1
    best, start, value = max(scored, key=lambda item: item[0])
    # A close runner-up means the wording does not settle which date it is.
    ambiguous = any(other != value and score > best - DATE_MARGIN for score, _, other in scored)
    return Fact(value, _snippet(text, start, start + 10)), ambiguous, start


def _range_start(text: str) -> tuple[Fact | None, Fact | None]:
    """«از تاریخ X تا/لغایت Y» in payment schedules and rights issues."""
    match = re.search(
        rf"(?:از تاریخ|از مورخ|شروع پرداخت|تاریخ پرداخت|تاریخ شروع|از روز \S+ مورخ|از)\s*[:|]?\s*(?P<a>{_ANY_DATE})"
        rf"(?:.{{0,40}}?(?:تا|لغایت|الی)(?: تاریخ| مورخ| پایان| روز)*\s*[:|]?\s*(?P<b>{_ANY_DATE}))?",
        text,
    )
    if not match:
        return None, None
    evidence = _snippet(text, match.start(), match.end())
    start = find_dates(match.group("a"))
    end = find_dates(match.group("b")) if match.group("b") else []
    return (Fact(start[0][2], evidence) if start else None, Fact(end[0][2], evidence) if end else None)


def _dps(text: str) -> tuple[Fact | None, bool]:
    """Cash dividend per share. EPS labels («سود خالص هر سهم») never match."""
    patterns = [
        rf"سود (?:نقدی|تقسیمی|سهام)(?: مصوب)?(?: به ازای| ناخالص)? هر سهم\s*[-–]?\s*[()]?\s*(?P<u1>ریال|تومان)?\s*[()]?\s*[:|]?\s*(?:مبلغ|معادل)?\s*(?P<n1>{_NUM})(?:\s*(?P<u2>ریال|تومان))?(?P<rest>[^\n]*)",
        rf"(?P<n1>{_NUM})\s*(?P<u1>ریال|تومان)\s*(?:(?:به عنوان )?سود(?: نقدی| سهام)?\s*)?(?:به ازای|بابت|برای|به)\s*هر سهم(?P<u2>)(?P<rest>)",
        rf"(?:به ازای|بابت|برای|به) هر سهم\s*(?:مبلغ|معادل)?\s*(?P<n1>{_NUM})\s*(?P<u1>ریال|تومان)(?: سود)(?P<u2>)(?P<rest>)",
    ]
    found: dict[str, Fact] = {}
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            unit = match["u2"] or match["u1"]
            if not unit:
                continue
            value = f"{match['n1']} {unit}"
            found.setdefault(value.replace(",", ""), Fact(value, _snippet(text, match.start(), match.end("n1"))))
            # A table row with one column per year cannot be resolved from the label alone.
            other = re.match(rf"\s*\|\s*({_NUM})(?=\s*(?:\||$))", match["rest"] or "")
            if other and other.group(1).replace(",", "") != match["n1"].replace(",", ""):
                extra = f"{other.group(1)} {unit}"
                found.setdefault(extra.replace(",", ""), Fact(extra, ""))
    values = list(found.values())
    return (values[0] if values else None), len(values) > 1


def _capital(text: str) -> tuple[Fact | None, str, bool]:
    """Capital increase as a percentage, else as «از X به Y». Returns (fact, label, ambiguous)."""
    percents: dict[str, Fact] = {}
    for pattern in (
        rf"درصد افزایش(?: سرمایه)?\s*[:|]?\s*(?P<n>{_PERCENT})",
        rf"افزایش سرمایه[^\n]{{0,60}}?(?P<n>{_PERCENT})\s*(?:درصد|%)",
        rf"(?P<n>{_PERCENT})\s*(?:درصد|%)\s*افزایش سرمایه",
    ):
        for match in re.finditer(pattern, text):
            # «... به میزان 60 درصد و از محل مطالبات 40 درصد»: a share of the increase, not its size.
            rest = text[match.end() :].split("\n", 1)[0]
            for number in [match["n"], *re.findall(rf"({_PERCENT})\s*(?:درصد|%)", rest)]:
                percents.setdefault(number, Fact(f"{number} درصد", _snippet(text, match.start(), match.end())))
    if len(percents) == 1:
        return next(iter(percents.values())), "درصد افزایش سرمایه", False

    amounts: dict[tuple[str, str], Fact] = {}
    for match in re.finditer(
        rf"از\s*(?:مبلغ\s*)?(?P<a>{_NUM})\s*(?P<ua>{_MONEY_UNIT})?\s*به\s*(?:مبلغ\s*)?(?P<b>{_NUM})\s*(?P<ub>{_MONEY_UNIT})", text
    ):
        value = f"از {match['a']} {match['ua'] or match['ub']} به {match['b']} {match['ub']}"
        amounts.setdefault((match["a"], match["b"]), Fact(value, _snippet(text, match.start(), match.end())))
    if len(amounts) == 1:
        return next(iter(amounts.values())), "افزایش سرمایه", False
    return None, "", len(percents) > 1 or len(amounts) > 1


def _eps(content: Content, period_end: str) -> Fact | None:
    """EPS from the income statement: the cell where the EPS row meets the column of this period."""
    for table in content.tables:
        column = None
        for row in table:
            cells = [match_text(cell) for cell in row]
            if column is None:
                # The first matching header is the current period; later ones are comparatives.
                hits = [i for i, cell in enumerate(cells) if i and any(value == period_end for _, _, value in find_dates(cell))]
                column = hits[0] if hits else None
                continue
            label = next((cell for cell in cells if cell), "")
            if re.match(r"سود ?\(زیان\) ?(?:خالص|پایه) هر سهم", label) and column < len(cells):
                raw = cells[column].strip()
                if re.fullmatch(rf"\(?-?(?:{_NUM})\)?", raw):
                    number = raw.strip("()-")
                    negative = raw.startswith(("(", "-"))
                    return Fact(f"{'زیان' if negative else 'سود'} هر سهم: {number} ریال", f"{label} | {raw}")
    return None


# --- Title --------------------------------------------------------------------------------------


def _title_facts(title: str) -> dict[str, Any]:
    text = match_text(title)
    facts: dict[str, Any] = {"is_correction": "اصلاحیه" in text}
    period = re.search(rf"(?:دوره (\d{{1,2}}) ماهه )?(?:سال مالی )?منتهی به (?:سال مالی )?({_ANY_DATE})", text)
    if period:
        dates = find_dates(period.group(2))
        facts["period_end"] = dates[0][2] if dates else ""
        facts["period_months"] = period.group(1) or ""
    if "حسابرسی نشده" in text:
        facts["audit"] = "حسابرسی نشده"
    elif "حسابرسی شده" in text:
        facts["audit"] = "حسابرسی شده"
    subsidiary = re.search(r"\((شرکت [^()]+)\)\s*(?:\(اصلاحیه\))?\s*$", text)
    facts["subsidiary"] = subsidiary.group(1).strip() if subsidiary else ""
    topic = re.search(r"با ?اهمیت\s*[-–]\s*\((.+?)\)(?=\s|$)", text)
    if topic:
        parts = [p.strip() for p in re.split(r"\s*[-–]\s*", topic.group(1))]
        parts = [p for p in parts if p and not re.fullmatch(r"گروه [الفبج]+|سایر اطلاعات با ?اهمیت", p)]
        facts["topic"] = " - ".join(parts)
    assembly = re.search(r"مجمع (?:عمومی )?(?:عادی سالیانه|عادی ب(?:ه )?طور فوق ?العاده|عادی سالانه|فوق ?العاده|موسس)?", text)
    if assembly:
        facts["assembly"] = " ".join(assembly.group(0).split())
        if "نوبت دوم" in text:
            facts["assembly"] += " نوبت دوم"
    return facts


def _simple_event(kind: str, title: str, facts: dict[str, Any]) -> str:
    """The event in plain words, for shareholders who do not know Codal's vocabulary."""
    assembly = facts.get("assembly", "مجمع عمومی")
    period = f"منتهی به {facts['period_end']}" if facts.get("period_end") else ""
    months = f"{facts['period_months']} ماهه " if facts.get("period_months") else ""
    audit = f" ({facts['audit']})" if facts.get("audit") else ""
    text = {
        "assembly_invite": f"دعوت به {assembly}",
        "assembly_cancel": f"دعوت به {assembly} لغو شد",
        "assembly_decision": f"تصمیمات {assembly} اعلام شد",
        "assembly_registration": f"آگهی ثبت تصمیمات {assembly} منتشر شد",
        "dps_schedule": "زمان پرداخت سود سهام اعلام شد",
        "capital_rights": "مهلت استفاده از حق تقدم خرید سهام اعلام شد" if "مهلت" in title else "",
        "capital_proposal": "هیئت مدیره پیشنهاد افزایش سرمایه داد",
        "financial_statement": f"صورت های مالی {months}{period}{audit} منتشر شد",
        "monthly_report": f"گزارش فعالیت ماهانه {period} منتشر شد",
        "portfolio": f"گزارش ماهانه سرمایه گذاری های شرکت {period} منتشر شد",
        "disclosure": f"خبر مهم شرکت: {facts['topic']}" if facts.get("topic") else "",
        "board_change": "معرفی یا تغییر اعضای هیئت مدیره شرکت" if "اعضا" in title else "",
    }.get(kind, "")
    text = " ".join((text or title).split())
    if facts.get("subsidiary") and facts["subsidiary"] not in text:
        text += f" ({facts['subsidiary']})"
    if facts["is_correction"] and "اصلاحیه" not in text:
        text += " (اصلاحیه)"
    return text


# --- Entry points -------------------------------------------------------------------------------


def extract(kind: str, title: str, content: Content, publish_date: str) -> Extraction:
    """Extract the facts for one letter. `issues` holds the Persian reasons for manual review."""
    text = match_text(content.text)
    facts = _title_facts(title)
    issues: list[str] = []
    out: dict[str, Any] = {
        "event_date": "",
        "event_end_date": "",
        "event_time": "",
        "event_location": "",
        "amount_or_percent": "",
        "amount_label": "",
        "evidence": {},
    }

    def keep(name: str, fact: Fact | None) -> None:
        if fact:
            out[name] = fact.value
            out["evidence"][name] = fact.evidence

    if kind in {"assembly_invite", "assembly_decision", "capital_meeting"}:
        # An invitation is for a later day, a decision reports an earlier one.
        future = kind != "assembly_decision"
        fact, ambiguous, position = _event_date(
            text, lambda day: not publish_date or (day >= publish_date if future else day <= publish_date)
        )
        if ambiguous:
            issues.append("چند تاریخ متفاوت برای رویداد در متن هست و تاریخ درست باید دستی انتخاب شود.")
        else:
            keep("event_date", fact)
        if kind == "assembly_invite":
            # Time and place are read from the sentence or table around the event date.
            area = text[max(0, position - 200) : position + 400] if position >= 0 else text
            clocks = {_clock(m): m.group(0) for m in _TIME.finditer(area)}
            if len(clocks) == 1:
                keep("event_time", Fact(*next(iter(clocks.items()))))
            elif clocks:
                issues.append("چند ساعت متفاوت برای جلسه در متن هست.")
            place = _PLACE.search(area)
            if place:
                keep("event_location", Fact(place["place"].strip(" ،,:-."), _snippet(area, *place.span())))
            if not out["event_date"] and not ambiguous:
                issues.append("تاریخ برگزاری مجمع در متن اطلاعیه پیدا نشد.")
            if not out["event_time"] and not out["event_location"]:
                issues.append("ساعت و محل برگزاری در متن اطلاعیه پیدا نشد.")
        elif kind == "capital_meeting" and not out["event_date"] and not ambiguous:
            issues.append("تاریخ جلسه‌ی هیئت‌مدیره در متن اطلاعیه پیدا نشد.")

    if kind in {"dps_schedule", "capital_rights"}:
        start, end = _range_start(text)
        keep("event_date", start)
        keep("event_end_date", end)
        if not start:
            issues.append("تاریخ شروع در متن اطلاعیه پیدا نشد.")

    if kind in {"assembly_decision", "dps_schedule"}:
        fact, ambiguous = _dps(text)
        if ambiguous:
            issues.append("چند مبلغ متفاوت برای سود هر سهم در متن هست.")
        elif fact:
            keep("amount_or_percent", fact)
            out["amount_label"] = "سود نقدی هر سهم"
        elif kind == "assembly_decision" and re.search("سالیانه|سالانه", facts.get("assembly", "")):
            issues.append("مبلغ سود نقدی هر سهم در متن تصمیمات مجمع پیدا نشد.")

    if kind.startswith("capital_") and kind not in {"capital_meeting", "capital_rights"}:
        fact, label, ambiguous = _capital(text)
        if ambiguous:
            issues.append("چند مبلغ یا درصد متفاوت برای افزایش سرمایه در متن هست.")
        elif fact:
            keep("amount_or_percent", fact)
            out["amount_label"] = label
        elif kind == "capital_proposal":
            issues.append("مبلغ یا درصد افزایش سرمایه در متن پیدا نشد.")

    if kind in {"financial_statement", "monthly_report", "portfolio"} and not facts.get("period_end"):
        issues.append("دوره‌ی گزارش در عنوان اطلاعیه مشخص نیست.")
    if kind == "financial_statement" and facts.get("period_end") and not facts["subsidiary"]:
        eps = _eps(content, facts["period_end"])
        if eps:
            out["eps"] = eps.value
            out["evidence"]["eps"] = eps.evidence

    out["event"] = _simple_event(kind, match_text(title), facts)
    out.update({k: facts.get(k, "") for k in ("period_end", "period_months", "audit", "subsidiary", "topic", "is_correction")})
    return Extraction(derive(out), issues)


def derive(fields: dict[str, Any]) -> dict[str, Any]:
    """Fields put together from the basic ones."""
    time_place = [f"ساعت {fields['event_time']}" if fields.get("event_time") else "", fields.get("event_location", "")]
    value, label = fields.get("amount_or_percent", ""), fields.get("amount_label", "")
    if value:
        key_fact = f"{label} {value}" if value.startswith("از ") else f"{label}: {value}" if label else value
    else:
        key_fact = fields.get("eps") or fields.get("topic") or ""
    return {**fields, "event_time_location": "، ".join(part for part in time_place if part), "key_fact": key_fact}


# --- Guardrail ----------------------------------------------------------------------------------


def _numbers(text: str) -> set[str]:
    return {re.sub(r"\.0+$", "", n.replace(",", "")) for n in re.findall(rf"{_PERCENT}", text)}


def _in_source(value: str, source: str) -> bool:
    """Every figure of `value` stands in `source` as a complete number, written the same way."""
    figures = re.findall(r"\d[\d,./]*\d|\d", value)
    return bool(figures) and all(re.search(rf"(?<![\d,./]){re.escape(f)}(?!\d|[,./]\d)", source) for f in figures)


def _clock(match: re.Match[str]) -> str:
    part = f" {match['part']}" if match["part"] else ""
    return f"{int(match['h'])}:{match['min'] or '00'}{part}"


def _strip_dates(text: str) -> str:
    return _DATE.sub(" ", text)


def _confirmed_by(second: str, value: str) -> bool:
    """`second` may hold a number backwards, but it must hold it."""
    figures = re.findall(r"\d[\d,./]*\d|\d", match_text(value))
    return all(figure in second or figure[::-1] in second for figure in figures)


def verify(fields: dict[str, Any], source: str, second_reading: str = "") -> dict[str, str]:
    """Independent second look: every date and figure must literally be in the letter.

    `second_reading` is the text of the same PDF from another library; a figure the two disagree on
    is rejected. Returns {field name: Persian problem}; the caller blanks those fields."""
    text = match_text(source)
    dates = {value for _, _, value in find_dates(text)}
    problems = {}
    for name, label in (("event_date", "تاریخ رویداد"), ("event_end_date", "تاریخ پایان"), ("period_end", "تاریخ دوره")):
        if fields.get(name) and fields[name] not in dates:
            problems[name] = f"{label} ({fields[name]}) در متن اطلاعیه تأیید نشد."
    for name, label in (("amount_or_percent", "مبلغ یا درصد"), ("eps", "سود هر سهم")):
        if fields.get(name) and not _in_source(match_text(fields[name]), text):
            problems[name] = f"{label} ({fields[name]}) در متن اطلاعیه تأیید نشد."
    if fields.get("event_time") and fields["event_time"] not in {_clock(m) for m in _TIME.finditer(text)}:
        problems["event_time"] = "ساعت برگزاری در متن اطلاعیه تأیید نشد."
    if fields.get("event_location") and match_text(fields["event_location"]) not in text:
        problems["event_location"] = "محل برگزاری در متن اطلاعیه تأیید نشد."
    if second_reading:
        second = match_text(second_reading)
        for name, label in (("event_date", "تاریخ رویداد"), ("event_end_date", "تاریخ پایان"), ("amount_or_percent", "مبلغ یا درصد")):
            if fields.get(name) and name not in problems and not _confirmed_by(second, fields[name]):
                problems[name] = f"{label} ({fields[name]}) در بازخوانی فایل PDF تأیید نشد."
    return problems


def unverified_values(sms: str, source: str, allowed: str = "") -> list[str]:
    """Dates and numbers in an (edited) SMS that appear neither in the letter nor in `allowed`."""
    body = match_text(URL_RE.sub(" ", sms))
    known = match_text(f"{source}\n{allowed}")
    known_dates = {value for _, _, value in find_dates(known)}
    # Parts of known dates and times count as known, so «۲۵ تیر ساعت ۱۰» passes.
    known_numbers = _numbers(_strip_dates(known)) | {part.lstrip("0") or "0" for part in re.findall(r"\d+", known)}
    unknown = [value for _, _, value in find_dates(body) if value not in known_dates]
    for number in sorted(_numbers(_strip_dates(body))):
        if number not in known_numbers and (number.lstrip("0") or "0") not in known_numbers:
            unknown.append(number)
    return unknown
