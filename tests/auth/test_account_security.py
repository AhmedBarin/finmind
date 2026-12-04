"""Phase 2 regressions: passwords, email case, deleted accounts, admin routes."""

from __future__ import annotations

import json
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.auth.models import User
from app.core.security import hash_password, verify_password
from app.db.session import SessionLocal, engine
from app.main import app

BASE = "http://test"
_PASSWORD = "StrongPassword123!"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url=BASE)


def _email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@finmind-test.com"


async def _register_and_login(client: AsyncClient, email: str) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": _PASSWORD}
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": _PASSWORD}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


# ── Passwords ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_password_over_bcrypt_limit_is_a_validation_error() -> None:
    # 52 Arabic characters = 104 UTF-8 bytes; bcrypt>=5 raised ValueError (500).
    async with _client() as client:
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": _email("longpw"), "password": "كلمة" * 13},
        )
    assert resp.status_code == 422
    assert resp.json()["detail"][0]["loc"] == ["body", "password"]


def test_overlong_password_never_matches_instead_of_raising() -> None:
    hashed = hash_password("short-password")
    assert verify_password("x" * 100, hashed) is False


@pytest.mark.asyncio
async def test_overlong_full_name_is_a_validation_error() -> None:
    async with _client() as client:
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": _email("name"), "password": _PASSWORD, "full_name": "x" * 150},
        )
    assert resp.status_code == 422


# ── Email case ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_email_is_case_insensitive_for_register_and_login() -> None:
    local = f"MixedCase_{uuid.uuid4().hex[:8]}"
    async with _client() as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={"email": f"{local}@FinMind-Test.com", "password": _PASSWORD},
        )
        assert reg.status_code == 201
        assert reg.json()["email"] == f"{local.lower()}@finmind-test.com"

        dup = await client.post(
            "/api/v1/auth/register",
            json={"email": f"{local.lower()}@finmind-test.com", "password": _PASSWORD},
        )
        assert dup.status_code == 409

        login = await client.post(
            "/api/v1/auth/login",
            json={"email": f"{local.upper()}@FINMIND-TEST.COM", "password": _PASSWORD},
        )
        assert login.status_code == 200
    await engine.dispose()


@pytest.mark.asyncio
async def test_login_finds_accounts_stored_with_mixed_case() -> None:
    stored = f"Legacy_{uuid.uuid4().hex[:8]}@FinMind-Test.com"
    async with SessionLocal() as db:
        db.add(User(email=stored, hashed_password=hash_password(_PASSWORD)))
        await db.commit()
    async with _client() as client:
        login = await client.post(
            "/api/v1/auth/login", json={"email": stored, "password": _PASSWORD}
        )
    assert login.status_code == 200
    await engine.dispose()


# ── Deleted and inactive accounts ──────────────────────────────────────


@pytest.mark.asyncio
async def test_deleted_account_token_cannot_read_or_create_data() -> None:
    rule = {
        "name": "RSI",
        "ticker": "COMI.CA",
        "parameters": {"rule_type": "rsi_threshold", "threshold": 70, "direction": "above"},
    }
    async with _client() as client:
        headers = await _register_and_login(client, _email("deleted"))
        assert (await client.delete("/api/v1/auth/me", headers=headers)).status_code == 204

        created = await client.post("/api/v1/monitoring/rules", headers=headers, json=rule)
        listed = await client.get("/api/v1/monitoring/rules", headers=headers)
        me = await client.get("/api/v1/auth/me", headers=headers)
    assert created.status_code == 401
    assert listed.status_code == 401
    assert me.status_code == 401
    await engine.dispose()


@pytest.mark.asyncio
async def test_inactive_account_token_is_rejected() -> None:
    email = _email("inactive")
    async with _client() as client:
        headers = await _register_and_login(client, email)
        async with SessionLocal() as db:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one()
            user.is_active = False
            await db.commit()
        resp = await client.get("/api/v1/monitoring/rules", headers=headers)
    assert resp.status_code == 401
    await engine.dispose()


@pytest.mark.asyncio
async def test_token_without_a_subject_is_401_not_500() -> None:
    from app.core.security import create_access_token

    token = create_access_token({"typ": "google_oauth", "nonce": "x"})
    async with _client() as client:
        resp = await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
    assert resp.status_code == 401


# ── Account deletion removes conversations ─────────────────────────────


@pytest_asyncio.fixture
async def checkpoint_tables():
    """Minimal LangGraph checkpoint tables, created only if the DB lacks them."""
    async with engine.begin() as conn:
        exists = (
            await conn.execute(text("SELECT to_regclass('public.checkpoints')"))
        ).scalar_one_or_none()
        if exists is None:
            await conn.execute(text("CREATE TABLE checkpoints (thread_id text, checkpoint jsonb)"))
            await conn.execute(text("CREATE TABLE checkpoint_blobs (thread_id text)"))
            await conn.execute(text("CREATE TABLE checkpoint_writes (thread_id text)"))
    yield
    async with engine.begin() as conn:
        if exists is None:
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                await conn.execute(text(f"DROP TABLE {table}"))
    await engine.dispose()


@pytest.mark.asyncio
async def test_delete_account_removes_chat_explanation_and_interview_threads(
    checkpoint_tables,
) -> None:
    email = _email("threads")
    async with _client() as client:
        headers = await _register_and_login(client, email)
        user_id = (await client.get("/api/v1/auth/me", headers=headers)).json()["id"]
        other_user = str(uuid.uuid4())
        interview = str(uuid.uuid4())
        other_interview = str(uuid.uuid4())
        own = [f"chat:{user_id}:t1", f"explanation:{user_id}:t2", interview]
        kept = [f"chat:{other_user}:t1", other_interview]

        async with engine.begin() as conn:
            for thread, owner in [
                (own[0], None), (own[1], None), (interview, user_id),
                (kept[0], None), (other_interview, other_user),
            ]:
                state = {"channel_values": {"user_id": owner}} if owner else {}
                await conn.execute(
                    text("INSERT INTO checkpoints (thread_id, checkpoint) VALUES (:t, CAST(:c AS jsonb))"),
                    {"t": thread, "c": json.dumps(state)},
                )
                for table in ("checkpoint_blobs", "checkpoint_writes"):
                    await conn.execute(text(f"INSERT INTO {table} (thread_id) VALUES (:t)"), {"t": thread})

        assert (await client.delete("/api/v1/auth/me", headers=headers)).status_code == 204

    async with engine.connect() as conn:
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            remaining = set(
                (await conn.execute(text(f"SELECT thread_id FROM {table}"))).scalars().all()
            )
            assert not remaining & set(own), table
            assert set(kept) <= remaining, table


# ── Admin routes ───────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/api/v1/monitoring/admin/run"), ("GET", "/api/v1/monitoring/admin/runs")],
)
async def test_admin_routes_require_an_admin(method: str, path: str) -> None:
    email = _email("admin")
    async with _client() as client:
        anonymous = await client.request(method, path)
        headers = await _register_and_login(client, email)
        investor = await client.request(method, path, headers=headers)

        async with SessionLocal() as db:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one()
            user.role = "admin"
            await db.commit()
        if method == "POST":
            from unittest.mock import AsyncMock, patch

            with patch(
                "app.monitoring.routers.admin_router.run_monitoring_cycle",
                new_callable=AsyncMock,
            ):
                admin = await client.request(method, path, headers=headers)
        else:
            admin = await client.request(method, path, headers=headers)

    assert anonymous.status_code == 401
    assert investor.status_code == 403
    assert admin.status_code in (200, 202)
    await engine.dispose()
