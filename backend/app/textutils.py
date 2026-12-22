"""Persian text helpers: letter/digit normalisation, mobile numbers, SMS page counting."""
from __future__ import annotations

import re
import unicodedata

ZWNJ = "\u200c"
_EN = "0123456789"
_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_TO_EN = str.maketrans(_FA + _AR, _EN * 2)
_TO_FA = str.maketrans(_EN + _AR, _FA * 2)

# Invisible marks that break comparisons (ZWNJ is meaningful in Persian and is kept here).
_INVISIBLE = "\u0640\ufeff\u200b\u200d\u200e\u200f\u00ad\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
_LETTERS = str.maketrans(
    {"ي": "ی", "ى": "ی", "ك": "ک", "\u00a0": " ", "\u202f": " ", "\u2007": " ", **{c: None for c in _INVISIBLE}}
)
_DIACRITICS = re.compile("[\u064b-\u0652\u0670]")
_SPACES = re.compile(r"[^\S\n]+")
_BLANK_LINES = re.compile(r" ?\n[\n ]*")

URL_RE = re.compile(r"(?:https?://|www\.|codal\.ir/)\S+|\b[\w.-]+\.(?:ir|com|net|org|me)/\S*", re.IGNORECASE)


def to_en_digits(text: str) -> str:
    return text.translate(_TO_EN)


def to_fa_digits(text: str) -> str:
    return text.translate(_TO_FA)


def clean_text(text: str | None) -> str:
    """Canonical Persian letters, no invisible marks, single spaces. Safe for display."""
    if not text:
        return ""
    text = _SPACES.sub(" ", str(text).replace("\r\n", "\n").replace("\r", "\n").translate(_LETTERS))
    return _BLANK_LINES.sub("\n", text).strip()


def match_text(text: str | None) -> str:
    """Aggressive normalisation used only for matching: English digits, ZWNJ as a space,
    one spelling for «هیئت/هیأت/هیات» and for hamza variants."""
    text = clean_text(unicodedata.normalize("NFKC", text or ""))
    text = _DIACRITICS.sub("", text).translate(_TO_EN).replace(ZWNJ, " ")
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "ٱ": "ا", "ة": "ه", "ۀ": "ه", "ؤ": "و", "٪": "%", "٫": ".", "٬": ","}))
    text = re.sub(r"هی[ئای]ت", "هیات", text)
    text = re.sub(r"(?<=\d)،(?=\d{3}(?!\d))", ",", text)  # «۱،۵۰۰» with a Persian comma
    return _SPACES.sub(" ", text)


def symbol_key(symbol: str | None) -> str:
    """Key for comparing ticker symbols regardless of Arabic/Persian letters and spacing."""
    return re.sub(r"\s+", "", clean_text(symbol).replace(ZWNJ, ""))


def persian_letter_count(text: str) -> int:
    return len(re.findall("[\u0621-\u06cc]", text))


def normalize_mobile(value: object) -> str | None:
    """Return an Iranian mobile number as 09xxxxxxxxx, or None when it is not one."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    raw = re.sub(r"\.0+$", "", to_en_digits(str(value)).strip())
    for candidate in [raw, *re.split(r"[,،;/\\|\n]+|\s-\s", raw)]:
        match = re.fullmatch(r"(?:00)?(?:98)?0?(9\d{9})", re.sub(r"\D", "", candidate))
        if match:
            return "0" + match.group(1)
    return None


def mask_mobile(mobile: str) -> str:
    return f"{mobile[:4]}***{mobile[-4:]}" if len(mobile) >= 9 else mobile


def sms_info(text: str) -> dict[str, int]:
    """Persian SMS are UCS-2: 70 characters fit in one page, 67 per page once it is split."""
    length = len(text.encode("utf-16-le")) // 2
    if length == 0:
        return {"chars": 0, "pages": 0, "per_page": 70, "remaining": 70}
    if length <= 70:
        return {"chars": length, "pages": 1, "per_page": 70, "remaining": 70 - length}
    pages = -(-length // 67)
    return {"chars": length, "pages": pages, "per_page": 67, "remaining": pages * 67 - length}


def has_url(text: str) -> bool:
    return bool(URL_RE.search(text))


def apply_digits(text: str, digits: str) -> str:
    """Localise digits. A text holding a link always gets English digits: the SMS gateway rewrites
    digits for the whole message, and Persian digits inside a URL would break it."""
    if digits == "en" or has_url(text):
        return to_en_digits(text)
    return to_fa_digits(text)


def finalize_sms(text: str, audience: str, digits: str) -> str:
    """Last step before an SMS is stored, previewed or sent, so all three are identical."""
    text = clean_text(text)
    if audience == "shareholder":
        # Many basic phones draw ZWNJ as an empty box.
        text = _SPACES.sub(" ", text.replace(ZWNJ, " "))
    return apply_digits(text, digits)
