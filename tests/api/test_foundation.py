"""Core API behaviour: error envelope, trace IDs, health, lifespan, rate limits."""

import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from langgraph.checkpoint.memory import InMemorySaver

import app.main as main
from app.api.error_handlers import register_error_handlers
from app.api.middleware import NewsAgentRateLimiter, TraceIdMiddleware
from app.main import app


async def _request(target: FastAPI, method: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=target, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, path, **kwargs)


def _probe_app() -> FastAPI:
    probe = FastAPI()
    probe.add_middleware(TraceIdMiddleware)
    register_error_handlers(probe)

    @probe.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internals: password=hunter2")

    @probe.get("/coded")
    async def coded() -> None:
        raise HTTPException(status_code=409, detail={"code": "profile_exists"})

    return probe


@pytest.mark.asyncio
async def test_validation_errors_never_echo_submitted_values() -> None:
    response = await _request(
        app,
        "POST",
        "/api/v1/auth/register",
        json={"email": "someone@example.com", "password": "Sh0rt!"},
    )
    assert response.status_code == 422
    assert "Sh0rt!" not in response.text
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["detail"][0]["loc"] == ["body", "password"]
    assert "input" not in body["detail"][0]
    assert body["trace_id"]


@pytest.mark.asyncio
async def test_http_errors_use_the_envelope_and_keep_detail() -> None:
    response = await _request(app, "GET", "/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["detail"] == "Not Found"
    assert body["error"] == {"code": "not_found", "message": "Not Found"}
    assert body["trace_id"] == response.headers["X-Trace-ID"]

    coded = (await _request(_probe_app(), "GET", "/coded")).json()
    # The web app reads ``detail.code``; it must survive the envelope.
    assert coded["detail"] == {"code": "profile_exists"}
    assert coded["error"]["code"] == "conflict"


@pytest.mark.asyncio
async def test_unhandled_errors_hide_internals_and_carry_trace_id() -> None:
    response = await _request(
        _probe_app(), "GET", "/boom", headers={"X-Trace-ID": "trace-123"}
    )
    assert response.status_code == 500
    assert "hunter2" not in response.text
    assert response.json()["error"]["code"] == "internal_error"
    assert response.json()["trace_id"] == "trace-123"
    assert response.headers["X-Trace-ID"] == "trace-123"


@pytest.mark.asyncio
async def test_unhandled_errors_are_answered_and_logged_once(caplog) -> None:
    # Before, the error went on to Starlette's outer middleware, which re-raises
    # it after answering, so the server logged the traceback twice.
    transport = httpx.ASGITransport(app=_probe_app(), raise_app_exceptions=True)
    with caplog.at_level("ERROR"):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/boom")
    assert response.status_code == 500
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1
    assert errors[0].getMessage().startswith("Unhandled error trace_id=")


@pytest.mark.asyncio
@pytest.mark.parametrize("supplied", ["a" * 65, "bad id\twith spaces", "<script>"])
async def test_invalid_client_trace_ids_are_replaced(supplied: str) -> None:
    response = await _request(app, "GET", "/health", headers={"X-Trace-ID": supplied})
    trace_id = response.headers["X-Trace-ID"]
    assert trace_id != supplied
    assert len(trace_id) == 36  # a fresh UUID


@pytest.mark.asyncio
async def test_valid_client_trace_id_is_kept() -> None:
    response = await _request(app, "GET", "/health", headers={"X-Trace-ID": "req-42.a_b"})
    assert response.headers["X-Trace-ID"] == "req-42.a_b"


@pytest.mark.asyncio
async def test_readiness_reports_database_state(monkeypatch) -> None:
    async def reachable() -> bool:
        return True

    async def unreachable() -> bool:
        return False

    monkeypatch.setattr(main, "_database_reachable", reachable)
    ready = await _request(app, "GET", "/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"
    assert set(ready.json()["checks"]["schedulers"]) == {"news", "monitoring", "market_data"}

    monkeypatch.setattr(main, "_database_reachable", unreachable)
    down = await _request(app, "GET", "/health/ready")
    assert down.status_code == 503
    assert down.json()["status"] == "unavailable"


@pytest.mark.asyncio
async def test_failed_startup_stops_schedulers_already_started(monkeypatch) -> None:
    @asynccontextmanager
    async def fake_checkpointer(*_args, **_kwargs):
        yield InMemorySaver()

    def broken_market_scheduler(*_args, **_kwargs) -> None:
        raise RuntimeError("market scheduler failed to start")

    monkeypatch.setattr(main, "open_postgres_checkpointer", fake_checkpointer)
    monkeypatch.setattr(main, "start_market_data_scheduler", broken_market_scheduler)

    with pytest.raises(RuntimeError, match="market scheduler failed"):
        async with main.lifespan(app):
            pass
    await asyncio.sleep(0.05)  # APScheduler shuts down on the next loop turn

    assert not main.news_scheduler.running
    assert not main.monitoring_scheduler.running


def test_rate_limiter_drops_idle_clients(monkeypatch) -> None:
    limiter = NewsAgentRateLimiter(limit=5, window_seconds=60)
    monkeypatch.setattr(NewsAgentRateLimiter, "_SWEEP_THRESHOLD", 3)
    clock = iter([0.0, 1.0, 2.0, 100.0])
    monkeypatch.setattr("app.api.middleware.monotonic", lambda: next(clock))

    for client in ("10.0.0.1", "10.0.0.2", "10.0.0.3"):
        limiter.check(client)
    limiter.check("10.0.0.4")

    assert set(limiter._requests) == {"10.0.0.4"}


def test_rate_limiter_still_blocks_over_the_limit() -> None:
    limiter = NewsAgentRateLimiter(limit=2, window_seconds=60)
    limiter.check("10.0.0.1")
    limiter.check("10.0.0.1")
    with pytest.raises(HTTPException) as raised:
        limiter.check("10.0.0.1")
    assert raised.value.status_code == 429


def test_test_settings_do_not_read_the_developer_env_file() -> None:
    from app.core.config import Settings
    from app.market_data.fetcher import _EodhdSettings
    from app.monitoring.config import MonitoringSettings

    for settings_class in (Settings, _EodhdSettings, MonitoringSettings):
        assert settings_class.model_config["env_file"] is None, settings_class


def test_settings_normalizes_plain_postgres_urls_to_asyncpg() -> None:
    from app.core.config import Settings

    assert (
        Settings(database_url="postgresql://u:p@host:5432/db").database_url
        == "postgresql+asyncpg://u:p@host:5432/db"
    )
    assert (
        Settings(database_url="postgres://u:p@host:5432/db").database_url
        == "postgresql+asyncpg://u:p@host:5432/db"
    )
    assert (
        Settings(database_url="postgresql+asyncpg://u:p@host:5432/db").database_url
        == "postgresql+asyncpg://u:p@host:5432/db"
    )
