from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.user import normalize_email

# Pragmatic email shape validation without adding a new runtime dependency.
_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)


def _validate_and_normalize_email(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid email address")
    try:
        normalized = normalize_email(value)
    except ValueError:
        raise ValueError("Invalid email address") from None
    if len(normalized) > 255:
        raise ValueError("Invalid email address")
    local_part, _, _domain = normalized.partition("@")
    if len(local_part) > 64 or not _EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Invalid email address")
    return normalized


class UserRegister(BaseModel):
    email: str = Field(max_length=255)
    full_name: str = Field(min_length=1, max_length=100)
    password: str = Field(repr=False, min_length=8, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value: object) -> str:
        return _validate_and_normalize_email(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _full_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class UserLogin(BaseModel):
    email: str = Field(max_length=255)
    # Login accepts any non-empty password so bad credentials return a generic
    # 401 rather than a validation error; cap length to bound hashing work.
    password: str = Field(repr=False, min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value: object) -> str:
        return _validate_and_normalize_email(value)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    session_id: str
    access_token: str = Field(repr=False)
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserResponse
