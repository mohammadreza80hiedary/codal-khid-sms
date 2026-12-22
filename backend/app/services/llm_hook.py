"""Optional helper for fields the rules could not find. Off unless LLM_BASE_URL and LLM_MODEL are set.

It talks to any OpenAI-compatible /chat/completions endpoint. Its answers are only suggestions: a value
that is not literally in the letter is dropped, and the letter still goes to manual review.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from ..config import config
from .extraction import verify

logger = logging.getLogger(__name__)
FIELDS = ("event_date", "event_time", "event_location", "amount_or_percent")

_PROMPT = """از متن اطلاعیه‌ی زیر فقط این کلیدها را در یک شیء JSON برگردان: event_date (تاریخ برگزاری یا شروع به شکل 1405/01/31)،
event_time، event_location، amount_or_percent (سود هر سهم یا مبلغ/درصد افزایش سرمایه همراه با واحد، دقیقاً همان‌طور که نوشته شده).
هر مقداری که صریح در متن نیست را رشته‌ی خالی بگذار. هیچ چیز را حساب یا حدس نزن."""


def suggest(title: str, text: str, fields: dict[str, Any]) -> dict[str, str]:
    """Verified suggestions for the empty fields; {} on any failure."""
    missing = [name for name in FIELDS if not fields.get(name)]
    if not (config.llm_base_url and config.llm_model and missing and text):
        return {}
    try:
        response = httpx.post(
            f"{config.llm_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {config.llm_api_key}"},
            json={
                "model": config.llm_model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": _PROMPT},
                    {"role": "user", "content": f"{title}\n\n{text[:12000]}"},
                ],
            },
            timeout=60,
        )
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"]
        data = json.loads(re.search(r"\{.*\}", answer, re.S).group(0))
    except Exception as exc:  # the hook must never break the pipeline
        logger.warning("LLM hook failed: %s", type(exc).__name__)
        return {}
    source = f"{title}\n{text}"
    return {
        name: str(data[name]).strip()
        for name in missing
        if data.get(name) and not verify({name: str(data[name]).strip()}, source)
    }
