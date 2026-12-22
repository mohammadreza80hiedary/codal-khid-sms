"""Environment configuration. Everything that can change at runtime lives in the DB instead
(see settings_store.py); this file only holds what is needed to boot."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _str(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None or not value.strip() else value.strip()


def _bool(name: str, default: bool) -> bool:
    value = _str(name)
    return default if not value else value.lower() in {"1", "true", "yes", "on"}


def _number(name: str, default: float) -> float:
    try:
        return float(_str(name) or default)
    except ValueError:
        return default


def _database_url(data_dir: Path) -> str:
    url = _str("DATABASE_URL") or f"sqlite:///{(data_dir / 'codal_sms.db').as_posix()}"
    # Some hosts hand out the pre-SQLAlchemy-1.4 scheme.
    return url.replace("postgres://", "postgresql://", 1) if url.startswith("postgres://") else url


@dataclass(frozen=True)
class Config:
    data_dir: Path
    database_url: str
    sqlite_journal_mode: str
    frontend_dist: Path
    admin_username: str
    admin_password: str
    jwt_secret_key: str
    jwt_expire_hours: float
    cors_origins: tuple[str, ...]
    enable_docs: bool
    log_level: str
    jobs_inline: bool
    codal_search_url: str
    codal_site_url: str
    codal_timeout: float
    codal_retries: int
    codal_min_interval: float
    codal_verify_ssl: bool
    codal_proxy: str
    farazsms_base_url: str
    ippanel_base_url: str
    initial_sms_provider: str
    initial_sms_username: str
    initial_sms_api_key: str
    initial_sms_sender: str
    initial_telegram_token: str
    initial_telegram_chat_id: str
    telegram_api_base: str
    telegram_proxy: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str


def load_config() -> Config:
    data_dir = Path(_str("DATA_DIR", str(BACKEND_DIR.parent / "data"))).resolve()
    return Config(
        data_dir=data_dir,
        database_url=_database_url(data_dir),
        sqlite_journal_mode=_str("SQLITE_JOURNAL_MODE", "WAL").upper(),
        frontend_dist=Path(_str("FRONTEND_DIST", str(BACKEND_DIR.parent / "frontend" / "dist"))).resolve(),
        admin_username=_str("ADMIN_USERNAME", "admin"),
        admin_password=_str("ADMIN_PASSWORD"),
        jwt_secret_key=_str("JWT_SECRET_KEY"),
        jwt_expire_hours=_number("JWT_EXPIRE_HOURS", 12),
        cors_origins=tuple(o.strip().rstrip("/") for o in _str("CORS_ORIGINS").split(",") if o.strip()),
        enable_docs=_bool("ENABLE_DOCS", False),
        log_level=_str("LOG_LEVEL", "INFO").upper(),
        jobs_inline=_bool("JOBS_INLINE", False),
        codal_search_url=_str("CODAL_SEARCH_URL", "https://search.codal.ir/api/search/v2/q"),
        codal_site_url=_str("CODAL_SITE_URL", "https://www.codal.ir/").rstrip("/") + "/",
        codal_timeout=_number("CODAL_TIMEOUT", 30),
        codal_retries=int(_number("CODAL_RETRIES", 3)),
        codal_min_interval=_number("CODAL_MIN_INTERVAL", 1.5),
        codal_verify_ssl=_bool("CODAL_VERIFY_SSL", True),
        codal_proxy=_str("CODAL_PROXY"),
        farazsms_base_url=_str("FARAZSMS_BASE_URL", "https://api.iranpayamak.com").rstrip("/"),
        ippanel_base_url=_str("IPPANEL_BASE_URL", "https://edge.ippanel.com/v1").rstrip("/"),
        initial_sms_provider=_str("SMS_PROVIDER", "farazsms").lower(),
        initial_sms_username=_str("SMS_USERNAME"),
        initial_sms_api_key=_str("SMS_API_KEY"),
        initial_sms_sender=_str("SMS_SENDER"),
        initial_telegram_token=_str("TELEGRAM_BOT_TOKEN"),
        initial_telegram_chat_id=_str("TELEGRAM_CHAT_ID"),
        telegram_api_base=_str("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/"),
        telegram_proxy=_str("TELEGRAM_PROXY"),
        llm_base_url=_str("LLM_BASE_URL").rstrip("/"),
        llm_api_key=_str("LLM_API_KEY"),
        llm_model=_str("LLM_MODEL"),
    )


config = load_config()
