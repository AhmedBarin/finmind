"""Test-wide settings, applied before ``app.core.config.settings`` is built."""

import os
from pathlib import Path

from dotenv import dotenv_values

# Database-backed tests use the app engine, so point it at a dedicated test
# database (TEST_DATABASE_URL, from the environment or .env) and never at the
# developer's DATABASE_URL. Without one, a placeholder lets the settings load:
# unit tests never connect, and database tests fail fast instead of touching dev data.
_test_db_url = os.environ.get("TEST_DATABASE_URL") or dotenv_values(Path(__file__).resolve().parents[1] / ".env").get("TEST_DATABASE_URL")
os.environ["DATABASE_URL"] = _test_db_url or "postgresql+asyncpg://finmind:unset@127.0.0.1:1/finmind_test"

# Settings must not read the developer's .env: it can hold real Groq, EODHD or
# Google credentials, and a test must never call those services with them.
os.environ["FINMIND_ENV_FILE"] = ""
for _external_setting in (
    "GROQ_API_KEY",
    "NEWS_ANALYSIS_MODEL",
    "EXPLANATION_MODEL",
    "EODHD_API_TOKEN",
    "EODHD_TOKEN",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REDIRECT_URI",
    "OLLAMA_BASE_URL",
    "LOCAL_LLM_BASE_URL",
    "LLM_FORCE_LOCAL",
    "LOCAL_LLM_THINK",
    "NEWS_AGENT_API_TOKEN",
):
    os.environ.pop(_external_setting, None)

# A throwaway signing key so auth helpers work in tests.
os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-not-for-production-use")
# Most API tests identify the caller with the legacy dev header.
os.environ.setdefault("ALLOW_X_USER_ID_HEADER", "true")
