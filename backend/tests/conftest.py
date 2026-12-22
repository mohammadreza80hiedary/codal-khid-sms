"""Test setup: a throwaway data directory, jobs run inline, and a fake Codal behind httpx."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.update(
    DATA_DIR=tempfile.mkdtemp(prefix="codal-test-"),
    DATABASE_URL="",
    JOBS_INLINE="1",
    ADMIN_USERNAME="admin",
    ADMIN_PASSWORD="test-password",
    JWT_SECRET_KEY="test-secret-key-that-is-long-enough-0123",
    CODAL_MIN_INTERVAL="0",
    CODAL_RETRIES="1",
    SMS_API_KEY="",
    TELEGRAM_BOT_TOKEN="",
    LLM_BASE_URL="",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AppSetting  # noqa: E402
from app.security import login_limiter  # noqa: E402
from app.services import codal_client, pipeline  # noqa: E402
from tests.fake_codal import FakeCodal  # noqa: E402


@pytest.fixture()
def db():
    with session_scope() as session:
        yield session


@pytest.fixture()
def codal(monkeypatch):
    """Replaces the network behind CodalClient."""
    fake = FakeCodal()
    original = codal_client.CodalClient

    def client(**_options):
        return original(transport=fake.transport, sleep=lambda _s: None, min_interval=0)

    monkeypatch.setattr(pipeline, "CodalClient", client)
    monkeypatch.setattr("app.api.announcements.CodalClient", client)
    monkeypatch.setattr("app.api.codal.CodalClient", client)
    return fake


@pytest.fixture()
def api(codal):
    """Logged-in client on an empty, freshly seeded database."""
    with TestClient(app) as client:
        login_limiter.__init__()
        with session_scope() as session:
            for model in reversed(list(_models())):
                for row in session.scalars(_select(model)).all():
                    session.delete(row)
                session.commit()
            assert session.get(AppSetting, "seeded") is None
            from app.seed import seed

            seed(session)
        token = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client


def _models():
    from app import models

    names = ["Symbol", "Vip", "VipSymbol", "Shareholder", "Announcement", "Dispatch", "MessageLog", "SyncRun", "AppSetting"]
    return [getattr(models, name) for name in names]


def _select(model):
    from sqlalchemy import select

    return select(model)


__all__ = ["Base", "engine"]
