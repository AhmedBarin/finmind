"""FastAPI dependency – extract user identity from request.

Supports two authentication modes:
1. ``Authorization: Bearer <JWT>`` – decodes the JWT and extracts ``sub``.
2. ``X-User-ID`` header – legacy passthrough (backwards-compatible).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.security import bearer, decode_access_token


async def get_current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_user_id: str | None = Header(None, alias="X-User-ID"),
) -> UUID:
    """Return the authenticated user's UUID.

    Tries JWT first, then falls back to the legacy ``X-User-ID`` header.
    """
    # 1. Try JWT
    if credentials and credentials.scheme.lower() == "bearer":
        payload = decode_access_token(credentials.credentials)
        try:
            return UUID(payload["sub"])
        except (KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=401,
                detail="Invalid token payload",
            ) from exc

    # 2. Fall back to X-User-ID header
    if x_user_id:
        try:
            return UUID(x_user_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="X-User-ID header must be a valid UUID",
            ) from exc

    # 3. Neither → 401
    raise HTTPException(status_code=401, detail="Authentication required")
