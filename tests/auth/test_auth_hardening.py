"""Auth hardening: dev-only X-User-ID fallback, required JWT secret, Alembic metadata."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app.core import security
from app.core.config import settings
from app.monitoring.dependencies import get_current_user_id


def test_x_user_id_rejected_when_fallback_disabled(monkeypatch):
    monkeypatch.setattr(settings, "allow_x_user_id_header", False)
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(get_current_user_id(credentials=None, x_user_id=str(uuid4())))
    assert exc_info.value.status_code == 401


def test_x_user_id_accepted_when_fallback_enabled(monkeypatch):
    monkeypatch.setattr(settings, "allow_x_user_id_header", True)
    user_id = uuid4()
    assert asyncio.run(get_current_user_id(credentials=None, x_user_id=str(user_id))) == user_id


@pytest.mark.parametrize("secret", [None, "", "short-secret"])
def test_unusable_jwt_secret_is_reported(monkeypatch, secret):
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr(secret) if secret is not None else None)
    assert security.jwt_secret_problem() is not None
    with pytest.raises(HTTPException) as exc_info:
        security.create_access_token({"sub": str(uuid4())})
    assert exc_info.value.status_code == 503


def test_app_refuses_to_start_without_jwt_secret(monkeypatch):
    from app.main import app, lifespan

    monkeypatch.setattr(settings, "jwt_secret_key", None)

    async def start() -> None:
        async with lifespan(app):
            pass

    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        asyncio.run(start())


def test_alembic_metadata_includes_news_and_company_tables():
    import importlib.util
    from pathlib import Path

    env_source = (Path(__file__).resolve().parents[2] / "alembic" / "env.py").read_text(encoding="utf-8")
    assert "from app.news import models" in env_source

    from app.db.base import Base
    from app.news import models as _news_models  # noqa: F401

    assert importlib.util.find_spec("app.companies.models") is not None
    for table in ("news_sources", "news_articles", "news_analyses", "news_signals", "companies", "article_company_links"):
        assert table in Base.metadata.tables
