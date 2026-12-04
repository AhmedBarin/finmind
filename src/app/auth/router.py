"""Auth API router – register / login / Google OAuth / me / delete (PLAN-003, REQ-004)."""

from __future__ import annotations

import secrets
from datetime import timedelta
from urllib.parse import urlencode
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.auth.schemas import (
    AuthProvidersResponse,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.core.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.session import get_session
from app.investor.models import InvestorProfile, LearnedPreference, ProfileAuditLog
from app.monitoring.models.alert import Alert
from app.monitoring.models.monitoring_rule import MonitoringRule
from app.monitoring.dependencies import require_active_user, user_id_from_token
from app.monitoring.models.monitoring_rule_state import MonitoringRuleState
from app.recommendation.models import RecommendationLog

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_auth_bearer = HTTPBearer()
_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
_GOOGLE_STATE_COOKIE = "finmind_oauth_nonce"
_GOOGLE_STATE_COOKIE_PATH = "/api/v1/auth/google"
_GOOGLE_STATE_MAX_AGE = 600


async def _get_authenticated_user(
    credentials: HTTPAuthorizationCredentials = Depends(_auth_bearer),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Return the active user behind the ``Authorization: Bearer`` token."""
    return await require_active_user(
        session, user_id_from_token(credentials.credentials)
    )


async def _find_user_by_email(session: AsyncSession, email: str) -> User | None:
    """Match an (already lower-cased) email, including rows stored mixed-case."""
    exact = (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if exact is not None:
        return exact
    return (
        await session.execute(
            select(User).where(func.lower(User.email) == email).order_by(User.created_at)
        )
    ).scalars().first()


def _google_configured() -> bool:
    return bool(
        settings.google_client_id
        and settings.google_client_id.strip()
        and settings.google_client_secret
        and settings.google_client_secret.get_secret_value().strip()
    )


def _safe_app_next(value: str | None) -> str:
    if value and value.startswith("/app") and not value.startswith("//"):
        return value
    return "/app/"


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded_proto == "https"


def _clear_oauth_cookie(response: RedirectResponse, request: Request) -> RedirectResponse:
    response.delete_cookie(
        key=_GOOGLE_STATE_COOKIE,
        path=_GOOGLE_STATE_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )
    return response


def _google_error_redirect(message: str, request: Request | None = None) -> RedirectResponse:
    resp = RedirectResponse(
        url=f"/app/login#{urlencode({'oauth_error': message})}",
        status_code=status.HTTP_302_FOUND,
    )
    return _clear_oauth_cookie(resp, request) if request is not None else resp


async def _exchange_google_code(*, code: str, redirect_uri: str) -> dict:
    assert settings.google_client_id and settings.google_client_secret
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            _GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id.strip(),
                "client_secret": settings.google_client_secret.get_secret_value().strip(),
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        resp.raise_for_status()
        return resp.json()


async def _fetch_google_userinfo(*, access_token: str) -> dict:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            _GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        resp.raise_for_status()
        return resp.json()


@router.get("/providers", response_model=AuthProvidersResponse)
async def list_auth_providers() -> AuthProvidersResponse:
    """Return which third-party authentication providers are configured."""
    return AuthProvidersResponse(google=_google_configured())


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    body: UserRegisterRequest,
    session: AsyncSession = Depends(get_session),
) -> User:
    already_registered = HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Email already registered",
    )
    if await _find_user_by_email(session, body.email) is not None:
        raise already_registered
    user = User(
        email=body.email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
        auth_provider="local",
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        # Two sign-ups with the same email raced past the check above.
        await session.rollback()
        raise already_registered from None
    await session.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    body: UserLoginRequest,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    user = await _find_user_by_email(session, body.email)
    if user and user.hashed_password is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account uses Google sign-in. Continue with Google instead.",
        )
    if (
        not user
        or not user.hashed_password
        or not verify_password(body.password, user.hashed_password)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )
    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(access_token=token)


@router.get("/google/login", name="google_login")
async def google_login(
    request: Request,
    next_path: str | None = Query(default="/app/", alias="next"),
) -> RedirectResponse:
    """Redirect the browser to Google's OAuth 2.0 consent screen."""
    if not _google_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured on this server",
        )
    callback_url = settings.google_redirect_uri or str(
        request.url_for("google_callback")
    )
    nonce = secrets.token_urlsafe(16)
    state = create_access_token(
        {
            "typ": "google_oauth",
            "redirect_uri": callback_url,
            "next": _safe_app_next(next_path),
            "nonce": nonce,
        },
        expires_delta=timedelta(minutes=10),
    )
    params = urlencode(
        {
            "client_id": settings.google_client_id.strip(),
            "redirect_uri": callback_url,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    response = RedirectResponse(
        url=f"{_GOOGLE_AUTH_URL}?{params}",
        status_code=status.HTTP_302_FOUND,
    )
    response.set_cookie(
        key=_GOOGLE_STATE_COOKIE,
        value=nonce,
        max_age=_GOOGLE_STATE_MAX_AGE,
        path=_GOOGLE_STATE_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )
    return response


@router.get("/google/callback", name="google_callback")
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    """Handle Google OAuth callback, create/link user, and redirect with FinMind JWT."""
    if error:
        return _google_error_redirect("Google sign-in was cancelled or denied.", request)
    if not _google_configured():
        return _google_error_redirect("Google sign-in is not configured on this server.", request)
    if not code or not state:
        return _google_error_redirect("Invalid Google callback parameters.", request)

    try:
        state_payload = decode_access_token(state)
    except HTTPException:
        return _google_error_redirect("Google sign-in session expired. Please try again.", request)

    if state_payload.get("typ") != "google_oauth":
        return _google_error_redirect("Invalid Google sign-in state.", request)

    cookie_nonce = request.cookies.get(_GOOGLE_STATE_COOKIE)
    state_nonce = state_payload.get("nonce")
    if (
        not isinstance(cookie_nonce, str)
        or not isinstance(state_nonce, str)
        or not cookie_nonce
        or not state_nonce
        or not secrets.compare_digest(cookie_nonce, state_nonce)
    ):
        return _google_error_redirect(
            "Google sign-in session could not be verified. Please try again.",
            request,
        )

    redirect_uri = str(state_payload.get("redirect_uri") or "")
    safe_next = _safe_app_next(state_payload.get("next"))
    if not redirect_uri:
        return _google_error_redirect("Missing Google redirect URI.", request)

    try:
        token_data = await _exchange_google_code(code=code, redirect_uri=redirect_uri)
        google_access_token = token_data.get("access_token")
        if not google_access_token:
            return _google_error_redirect("Google did not return an access token.", request)
        userinfo = await _fetch_google_userinfo(access_token=str(google_access_token))
    except httpx.HTTPError:
        return _google_error_redirect("Could not verify your Google account. Try again.", request)

    sub = str(userinfo.get("sub") or "").strip()
    email = str(userinfo.get("email") or "").strip().lower()
    email_verified = bool(userinfo.get("email_verified"))
    name = userinfo.get("name")
    clean_name = str(name).strip()[:100] if name and str(name).strip() else None

    if not sub or not email or not email_verified:
        return _google_error_redirect("Google account must have a verified email address.", request)

    user = (
        await session.execute(select(User).where(User.google_sub == sub))
    ).scalar_one_or_none()
    is_new = False

    if user is None:
        user = await _find_user_by_email(session, email)
        if user is not None:
            user.google_sub = sub
            # Drop any unverified local password so a pre-registered password cannot retain access.
            user.hashed_password = None
            user.auth_provider = "google"
            if not user.full_name and clean_name:
                user.full_name = clean_name
        else:
            user = User(
                email=email,
                full_name=clean_name,
                hashed_password=None,
                auth_provider="google",
                google_sub=sub,
                is_active=True,
            )
            session.add(user)
            is_new = True

    if not user.is_active:
        return _google_error_redirect("This account is inactive.", request)

    await session.commit()
    await session.refresh(user)

    jwt_token = create_access_token({"sub": str(user.id)})
    fragment = urlencode(
        {
            "token": jwt_token,
            "new": "1" if is_new else "0",
            "next": safe_next,
        }
    )
    response = RedirectResponse(url=f"/app/login#{fragment}", status_code=status.HTTP_302_FOUND)
    return _clear_oauth_cookie(response, request)


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(_get_authenticated_user)) -> User:
    return user


@router.patch("/me", response_model=UserResponse)
async def update_me(
    body: UserUpdateRequest,
    user: User = Depends(_get_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Update editable account fields for the signed-in user."""
    cleaned = body.full_name.strip() if body.full_name is not None else None
    user.full_name = cleaned or None
    await session.commit()
    await session.refresh(user)
    return user


_CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


async def _delete_user_conversations(session: AsyncSession, user_id: UUID) -> None:
    """Delete the user's LangGraph threads: chat, explanations and interviews.

    Chat and explanation threads are keyed ``chat:<user>:...`` and
    ``explanation:<user>:...``. Interview threads are keyed by session ID only,
    so they are found by the ``user_id`` stored in their checkpoint state.
    """
    present = {
        table
        for table in _CHECKPOINT_TABLES
        if (
            await session.execute(
                text("SELECT to_regclass(:name)"), {"name": f"public.{table}"}
            )
        ).scalar_one_or_none()
        is not None
    }
    if "checkpoints" not in present:
        return
    thread_ids = (
        await session.execute(
            text(
                "SELECT DISTINCT thread_id FROM checkpoints "
                "WHERE thread_id LIKE :chat OR thread_id LIKE :explanation "
                "OR checkpoint -> 'channel_values' ->> 'user_id' = :user_id"
            ),
            {
                "chat": f"chat:{user_id}:%",
                "explanation": f"explanation:{user_id}:%",
                "user_id": str(user_id),
            },
        )
    ).scalars().all()
    if not thread_ids:
        return
    for table in _CHECKPOINT_TABLES:
        if table in present:
            await session.execute(
                text(f"DELETE FROM {table} WHERE thread_id = ANY(:ids)"),
                {"ids": list(thread_ids)},
            )


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    user: User = Depends(_get_authenticated_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Permanently delete the signed-in user's account and all owned data."""
    user_id = user.id

    rule_ids_subquery = select(MonitoringRule.id).where(
        MonitoringRule.user_id == user_id
    )
    await session.execute(
        delete(Alert).where(
            (Alert.user_id == user_id) | (Alert.rule_id.in_(rule_ids_subquery))
        )
    )
    await session.execute(
        delete(MonitoringRuleState).where(
            MonitoringRuleState.rule_id.in_(rule_ids_subquery)
        )
    )
    await session.execute(
        delete(MonitoringRule).where(MonitoringRule.user_id == user_id)
    )
    await session.execute(
        delete(ProfileAuditLog).where(ProfileAuditLog.user_id == user_id)
    )
    await session.execute(
        delete(InvestorProfile).where(InvestorProfile.user_id == user_id)
    )
    await session.execute(
        delete(LearnedPreference).where(LearnedPreference.user_id == user_id)
    )
    await session.execute(
        delete(RecommendationLog).where(RecommendationLog.user_id == user_id)
    )

    await _delete_user_conversations(session, user_id)

    await session.delete(user)
    await session.commit()
