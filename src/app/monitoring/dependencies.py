"""FastAPI dependency – extract user identity from request.

Supports two authentication modes:
1. ``Authorization: Bearer <JWT>`` – decodes the JWT and extracts ``sub``.
2. ``X-User-ID`` header – unauthenticated legacy passthrough, accepted only
   when ``ALLOW_X_USER_ID_HEADER`` is enabled (local development).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.config import settings
from app.core.security import bearer, decode_access_token
from app.core.tickers import normalize_egx_ticker
from app.db.session import get_session


def user_id_from_token(token: str) -> UUID:
    """Decode a FinMind access token and return its subject; 401 if unusable."""
    payload = decode_access_token(token)
    try:
        return UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid token payload") from exc


async def require_active_user(session: AsyncSession, user_id: UUID) -> User:
    """Return the user behind a token, or 401 when the account is gone or inactive.

    Tokens stay valid until they expire, so without this check a deleted
    account's token could keep reading and creating data.
    """
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is no longer active")
    return user


async def get_current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_user_id: str | None = Header(None, alias="X-User-ID"),
    session: AsyncSession = Depends(get_session),
) -> UUID:
    """Return the authenticated user's UUID.

    Tries JWT first, then (only when enabled) the legacy ``X-User-ID`` header.
    """
    # 1. Try JWT
    if credentials and credentials.scheme.lower() == "bearer":
        user_id = user_id_from_token(credentials.credentials)
        await require_active_user(session, user_id)
        return user_id

    # 2. Fall back to X-User-ID header (dev only)
    if x_user_id and settings.allow_x_user_id_header:
        try:
            return UUID(x_user_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="X-User-ID header must be a valid UUID",
            ) from exc

    # 3. Neither → 401
    raise HTTPException(status_code=401, detail="Authentication required")


ADMIN_ROLE = "admin"


async def require_admin(
    user_id: UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> UUID:
    """Allow only signed-in users whose role is ``admin``."""
    user = await session.get(User, user_id)
    if user is None or user.role != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user_id


def ticker_filter(ticker: str) -> tuple[str, ...]:
    """Values a ``?ticker=`` filter matches: ``COMI`` finds rows stored as ``COMI.CA``."""
    raw = ticker.strip().upper()
    try:
        return (raw, normalize_egx_ticker(raw))
    except ValueError:
        return (raw,)
