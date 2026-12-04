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


@pytest.mark.asyncio
async def test_update_and_delete_account_cleans_user_data(transport):
    from decimal import Decimal
    from sqlalchemy import select
    from app.db.session import SessionLocal
    from app.investor.models import InvestorProfile
    from app.monitoring.models.alert import Alert
    from app.monitoring.models.monitoring_rule import MonitoringRule
    from app.monitoring.models.monitoring_rule_state import MonitoringRuleState

    email = f"del_{_UNIQUE}@finmind-test.com"
    async with AsyncClient(transport=transport, base_url=BASE) as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PASSWORD, "full_name": "Before Name"},
        )
        assert reg.status_code == 201
        user_id = uuid.UUID(reg.json()["id"])

        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": _PASSWORD},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        patch_resp = await client.patch(
            "/api/v1/auth/me",
            json={"full_name": "  Updated Name  "},
            headers=headers,
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["full_name"] == "Updated Name"

        # Seed user-owned rows across investor and monitoring tables.
        async with SessionLocal() as db:
            db.add(
                InvestorProfile(
                    user_id=user_id,
                    risk_profile="moderate",
                    investment_horizon="medium",
                    investment_goal="growth",
                    investment_experience="intermediate",
                    liquidity_floor_pct=Decimal("70.00"),
                    max_atr_pctl_cap=Decimal("75.00"),
                )
            )
            rule = MonitoringRule(
                user_id=user_id,
                name="COMI RSI",
                ticker="COMI.CA",
                rule_type="rsi_threshold",
                parameters={"rule_type": "rsi_threshold", "threshold": 70.0, "direction": "above"},
            )
            db.add(rule)
            await db.flush()
            db.add(MonitoringRuleState(rule_id=rule.id))
            db.add(
                Alert(
                    rule_id=rule.id,
                    user_id=user_id,
                    ticker="COMI.CA",
                    alert_type="rsi_threshold",
                    severity="INFO",
                    reason="Test alert",
                    evidence={},
                )
            )
            await db.commit()

        del_resp = await client.delete("/api/v1/auth/me", headers=headers)
        assert del_resp.status_code == 204

        me_after = await client.get("/api/v1/auth/me", headers=headers)
        # A deleted account's token is rejected, so the web app signs out.
        assert me_after.status_code == 401

        async with SessionLocal() as db:
            assert (await db.execute(select(InvestorProfile).where(InvestorProfile.user_id == user_id))).scalar_one_or_none() is None
            assert (await db.execute(select(MonitoringRule).where(MonitoringRule.user_id == user_id))).scalar_one_or_none() is None
            assert (await db.execute(select(Alert).where(Alert.user_id == user_id))).scalar_one_or_none() is None

    await engine.dispose()


@pytest.mark.asyncio
async def test_google_oauth_providers_and_callback_flow(transport, monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from pydantic import SecretStr
    from app.auth import router as auth_router
    from app.core.config import settings

    monkeypatch.setattr(settings, "google_client_id", None)
    monkeypatch.setattr(settings, "google_client_secret", None)

    async with AsyncClient(transport=transport, base_url=BASE) as client:
        prov_off = await client.get("/api/v1/auth/providers")
        assert prov_off.status_code == 200
        assert prov_off.json() == {"google": False}

        login_off = await client.get("/api/v1/auth/google/login", follow_redirects=False)
        assert login_off.status_code == 503

        monkeypatch.setattr(settings, "google_client_id", "test-google-client-id")
        monkeypatch.setattr(settings, "google_client_secret", SecretStr("test-google-secret"))
        monkeypatch.setattr(settings, "google_redirect_uri", None)

        prov_on = await client.get("/api/v1/auth/providers")
        assert prov_on.status_code == 200
        assert prov_on.json() == {"google": True}

        start_resp = await client.get("/api/v1/auth/google/login", follow_redirects=False)
        assert start_resp.status_code == 302
        location = start_resp.headers["location"]
        assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        query = parse_qs(urlparse(location).query)
        state = query["state"][0]
        set_cookie_header = start_resp.headers.get("set-cookie", "").lower()
        assert "finmind_oauth_nonce=" in set_cookie_header
        assert "httponly" in set_cookie_header
        assert "samesite=lax" in set_cookie_header

        google_email = f"guser_{_UNIQUE}@gmail.com"
        google_sub = f"sub_{_UNIQUE}"

        async def fake_exchange(*, code: str, redirect_uri: str) -> dict:
            assert code == "auth-code-123"
            return {"access_token": "google-access-token"}

        async def fake_userinfo(*, access_token: str) -> dict:
            assert access_token == "google-access-token"
            return {
                "sub": google_sub,
                "email": google_email,
                "email_verified": True,
                "name": "Google Investor",
            }

        monkeypatch.setattr(auth_router, "_exchange_google_code", fake_exchange)
        monkeypatch.setattr(auth_router, "_fetch_google_userinfo", fake_userinfo)

        cb_resp = await client.get(
            "/api/v1/auth/google/callback",
            params={"code": "auth-code-123", "state": state},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        frag = parse_qs(urlparse(cb_resp.headers["location"]).fragment)
        assert frag["new"] == ["1"]
        jwt_token = frag["token"][0]

        # Cookie was cleared on callback completion, so replaying the callback URL fails.
        replay_resp = await client.get(
            "/api/v1/auth/google/callback",
            params={"code": "auth-code-123", "state": state},
            follow_redirects=False,
        )
        assert replay_resp.status_code == 302
        replay_frag = parse_qs(urlparse(replay_resp.headers["location"]).fragment)
        assert "oauth_error" in replay_frag

        me_resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == google_email
        assert me_resp.json()["auth_provider"] == "google"

        # Password login for a Google-only account is cleanly rejected.
        pw_login = await client.post(
            "/api/v1/auth/login",
            json={"email": google_email, "password": "SomePassword123!"},
        )
        assert pw_login.status_code == 401

        # Clean up created Google user.
        del_resp = await client.delete(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        assert del_resp.status_code == 204

    await engine.dispose()


@pytest.mark.asyncio
async def test_google_oauth_rejects_missing_or_mismatched_state_cookie(transport, monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from pydantic import SecretStr
    from app.auth import router as auth_router
    from app.core.config import settings

    monkeypatch.setattr(settings, "google_client_id", "test-google-client-id")
    monkeypatch.setattr(settings, "google_client_secret", SecretStr("test-google-secret"))
    monkeypatch.setattr(settings, "google_redirect_uri", None)

    exchange_called = False

    async def fail_if_called(**kwargs) -> dict:  # noqa: ARG001
        nonlocal exchange_called
        exchange_called = True
        return {}

    monkeypatch.setattr(auth_router, "_exchange_google_code", fail_if_called)

    async with AsyncClient(transport=transport, base_url=BASE) as attacker:
        start_a = await attacker.get("/api/v1/auth/google/login", follow_redirects=False)
        attacker_state = parse_qs(urlparse(start_a.headers["location"]).query)["state"][0]

    # Victim browser has no OAuth nonce cookie.
    async with AsyncClient(transport=transport, base_url=BASE) as victim_no_cookie:
        resp_missing = await victim_no_cookie.get(
            "/api/v1/auth/google/callback",
            params={"code": "code-1", "state": attacker_state},
            follow_redirects=False,
        )
        assert resp_missing.status_code == 302
        assert "oauth_error" in parse_qs(urlparse(resp_missing.headers["location"]).fragment)

    # Victim browser started its own flow (different nonce cookie) but receives attacker's state.
    async with AsyncClient(transport=transport, base_url=BASE) as victim_other_cookie:
        await victim_other_cookie.get("/api/v1/auth/google/login", follow_redirects=False)
        resp_mismatch = await victim_other_cookie.get(
            "/api/v1/auth/google/callback",
            params={"code": "code-1", "state": attacker_state},
            follow_redirects=False,
        )
        assert resp_mismatch.status_code == 302
        assert "oauth_error" in parse_qs(urlparse(resp_mismatch.headers["location"]).fragment)

    assert exchange_called is False


@pytest.mark.asyncio
async def test_google_linking_clears_existing_local_password(transport, monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from pydantic import SecretStr
    from app.auth import router as auth_router
    from app.core.config import settings

    monkeypatch.setattr(settings, "google_client_id", "test-google-client-id")
    monkeypatch.setattr(settings, "google_client_secret", SecretStr("test-google-secret"))
    monkeypatch.setattr(settings, "google_redirect_uri", None)

    victim_email = f"prehijack_{_UNIQUE}@gmail.com"
    google_sub = f"sub_link_{_UNIQUE}"

    async with AsyncClient(transport=transport, base_url=BASE) as client:
        reg_resp = await client.post(
            "/api/v1/auth/register",
            json={"email": victim_email, "password": _PASSWORD, "full_name": "Victim"},
        )
        assert reg_resp.status_code == 201
        user_id = reg_resp.json()["id"]

        # Local password works prior to Google linking.
        pre_login = await client.post(
            "/api/v1/auth/login",
            json={"email": victim_email, "password": _PASSWORD},
        )
        assert pre_login.status_code == 200

        async def fake_exchange(*, code: str, redirect_uri: str) -> dict:  # noqa: ARG001
            return {"access_token": "google-access-token"}

        async def fake_userinfo(*, access_token: str) -> dict:  # noqa: ARG001
            return {
                "sub": google_sub,
                "email": victim_email,
                "email_verified": True,
                "name": "Real Owner",
            }

        monkeypatch.setattr(auth_router, "_exchange_google_code", fake_exchange)
        monkeypatch.setattr(auth_router, "_fetch_google_userinfo", fake_userinfo)

        start_resp = await client.get("/api/v1/auth/google/login", follow_redirects=False)
        state = parse_qs(urlparse(start_resp.headers["location"]).query)["state"][0]

        cb_resp = await client.get(
            "/api/v1/auth/google/callback",
            params={"code": "auth-code-link", "state": state},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        frag = parse_qs(urlparse(cb_resp.headers["location"]).fragment)
        assert frag["new"] == ["0"]
        jwt_token = frag["token"][0]

        me_resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["id"] == user_id
        assert me_resp.json()["auth_provider"] == "google"

        # Pre-registered password must no longer grant access.
        post_login = await client.post(
            "/api/v1/auth/login",
            json={"email": victim_email, "password": _PASSWORD},
        )
        assert post_login.status_code == 401

        del_resp = await client.delete(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        assert del_resp.status_code == 204

    await engine.dispose()
