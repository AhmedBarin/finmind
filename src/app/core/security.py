"""Security utilities – password hashing, JWT, and bearer-token guards."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hmac import compare_digest

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Return a bcrypt hash of *password*."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    """Return ``True`` when *password* matches the bcrypt *hashed* value.

    Input bcrypt cannot check (over 72 bytes, or a malformed stored hash) is a
    mismatch, never an error.
    """
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

MIN_JWT_SECRET_LENGTH = 32


def jwt_secret_problem() -> str | None:
    """Return why the configured JWT secret is unusable, or ``None`` if it is fine."""
    secret = settings.jwt_secret_key
    if secret is None or not secret.get_secret_value().strip():
        return "JWT_SECRET_KEY is not set"
    if len(secret.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
        return f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters"
    return None


def _jwt_secret() -> str:
    problem = jwt_secret_problem()
    if problem is not None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        )
    return settings.jwt_secret_key.get_secret_value()


def create_access_token(
    data: dict,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    to_encode = data.copy()
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.jwt_access_token_expire_minutes)
    )
    to_encode["exp"] = expire
    return jwt.encode(
        to_encode,
        _jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT token; raises 401 on failure."""
    try:
        return jwt.decode(
            token,
            _jwt_secret(),
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )


# ---------------------------------------------------------------------------
# News Agent bearer-token guard (unchanged)
# ---------------------------------------------------------------------------


def require_news_agent_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    configured = settings.news_agent_api_token
    if not configured and credentials is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="News Agent authentication is not configured",
        )
    if credentials and credentials.scheme.lower() == "bearer":
        if configured and compare_digest(
            credentials.credentials, configured.get_secret_value()
        ):
            return "news-agent-client"
        payload = decode_access_token(credentials.credentials)
        if payload and payload.get("sub"):
            return payload["sub"]

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
    )
