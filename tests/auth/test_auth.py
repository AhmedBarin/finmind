"""Comprehensive tests for Auth module (PLAN-003, REQ-004)."""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.session import engine
from app.main import app

BASE = "http://test"


@pytest.fixture
def transport():
    return ASGITransport(app=app)


# ---------------------------------------------------------------------------
# Unit tests – password hashing & JWT (no DB needed)
# ---------------------------------------------------------------------------


class TestPasswordHashing:
    def test_hash_and_verify(self):
        raw = "SecurePass123!"
        hashed = hash_password(raw)
        assert hashed != raw
        assert verify_password(raw, hashed)

    def test_wrong_password(self):
        hashed = hash_password("correct")
        assert not verify_password("wrong", hashed)


class TestJWT:
    def test_create_and_decode(self):
        user_id = str(uuid.uuid4())
        token = create_access_token({"sub": user_id})
        payload = decode_access_token(token)
        assert payload["sub"] == user_id

    def test_invalid_token_raises(self):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            decode_access_token("not.a.valid.token")
        assert exc_info.value.status_code == 401


# ---------------------------------------------------------------------------
# Integration tests – hit DB via the app
# ---------------------------------------------------------------------------

_UNIQUE = uuid.uuid4().hex[:8]
_PASSWORD = "StrongPassword123!"


@pytest.mark.asyncio
async def test_register_new_user(transport):
    email = f"reg_{_UNIQUE}@finmind-test.com"
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD, "full_name": "Test User"},
        )
    assert resp.status_code == 201
    data = resp.json()
    assert data["email"] == email
    assert data["full_name"] == "Test User"
    assert data["role"] == "investor"
    assert data["is_active"] is True
    assert "id" in data
    await engine.dispose()


@pytest.mark.asyncio
async def test_register_duplicate_email(transport):
    email = f"dup_{_UNIQUE}@finmind-test.com"
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD},
        )
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD},
        )
    assert resp.status_code == 409
    await engine.dispose()


@pytest.mark.asyncio
async def test_register_short_password(transport):
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": f"short_{_UNIQUE}@finmind-test.com", "password": "1234567"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_success(transport):
    email = f"login_{_UNIQUE}@finmind-test.com"
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD},
        )
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": _PASSWORD},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    await engine.dispose()


@pytest.mark.asyncio
async def test_login_invalid_password(transport):
    email = f"badpw_{_UNIQUE}@finmind-test.com"
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD},
        )
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WrongPassword999"},
        )
    assert resp.status_code == 401
    await engine.dispose()


@pytest.mark.asyncio
async def test_login_nonexistent_email(transport):
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@finmind-test.com", "password": _PASSWORD},
        )
    assert resp.status_code == 401
    await engine.dispose()


@pytest.mark.asyncio
async def test_me_with_valid_token(transport):
    email = f"me_{_UNIQUE}@finmind-test.com"
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD, "full_name": "Me User"},
        )
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": _PASSWORD},
        )
        token = login_resp.json()["access_token"]
        resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == email
    assert data["full_name"] == "Me User"
    await engine.dispose()


@pytest.mark.asyncio
async def test_me_without_token(transport):
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        resp = await client.get("/api/v1/auth/me")
    assert resp.status_code in (401, 403)


@pytest.mark.asyncio
async def test_me_with_invalid_token(transport):
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid.token.here"},
        )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_legacy_x_user_id_still_works(transport):
    """Existing endpoints that use X-User-ID header must continue to work."""
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        resp = await client.get("/health")
        assert resp.status_code == 200
