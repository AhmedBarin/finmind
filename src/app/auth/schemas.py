"""Pydantic v2 request / response schemas for auth endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

# bcrypt only uses the first 72 bytes of a password and bcrypt>=5 rejects
# longer input, so the limit is in UTF-8 bytes (an Arabic letter is 2 bytes).
PASSWORD_MAX_BYTES = 72


def normalize_email(value: str) -> str:
    """Emails are matched case-insensitively, so they are stored lower-case."""
    return value.strip().lower()


class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=100)

    _normalize_email = field_validator("email")(normalize_email)

    @field_validator("password")
    @classmethod
    def _password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > PASSWORD_MAX_BYTES:
            raise ValueError(
                f"Password must be at most {PASSWORD_MAX_BYTES} bytes "
                "(about 36 Arabic or 72 English characters)"
            )
        return value

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str

    _normalize_email = field_validator("email")(normalize_email)


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, max_length=100)


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    auth_provider: str = "local"
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class AuthProvidersResponse(BaseModel):
    google: bool
