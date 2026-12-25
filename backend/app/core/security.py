from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

SUPPORTED_JWT_ALGORITHM = "HS256"

# Argon2id with argon2-cffi's secure defaults (unique random salt per hash).
_PASSWORD_HASHER = PasswordHasher(type=Type.ID)


class InvalidAccessTokenError(jwt.InvalidTokenError):
    """Raised when an access token is malformed, expired, or otherwise invalid."""


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not isinstance(plain_password, str) or not plain_password:
        raise ValueError("Password must be a non-empty string")
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash.

    Returns ``False`` for mismatches and malformed hash input rather than
    leaking details through exceptions.
    """
    if not isinstance(plain_password, str) or not plain_password:
        return False
    if not isinstance(hashed_password, str) or not hashed_password:
        return False
    try:
        return _PASSWORD_HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed_password: str) -> bool:
    """Return ``True`` when a hash is outdated or malformed and should be rehashed."""
    if not isinstance(hashed_password, str) or not hashed_password:
        return True
    try:
        return _PASSWORD_HASHER.check_needs_rehash(hashed_password)
    except InvalidHashError:
        return True


def _jwt_secret() -> str:
    secret = settings.jwt_secret_key
    if secret is None:
        raise RuntimeError("JWT_SECRET_KEY is not configured")
    value = secret.get_secret_value()
    if not value:
        raise RuntimeError("JWT_SECRET_KEY is not configured")
    return value


def _jwt_algorithm() -> str:
    if settings.jwt_algorithm != SUPPORTED_JWT_ALGORITHM:
        raise RuntimeError(f"Unsupported JWT algorithm: {settings.jwt_algorithm!r}")
    return settings.jwt_algorithm


def _validate_user_id(user_id: int) -> int:
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("user_id must be a positive integer")
    return user_id


def _parse_subject(subject: object) -> int:
    if not isinstance(subject, str):
        raise InvalidAccessTokenError("Invalid or expired access token")
    if not subject or not subject.isascii() or not subject.isdigit():
        raise InvalidAccessTokenError("Invalid or expired access token")
    user_id = int(subject)
    # Require a canonical positive integer representation (reject "0", "01", ...).
    if user_id <= 0 or str(user_id) != subject:
        raise InvalidAccessTokenError("Invalid or expired access token")
    return user_id


def create_access_token(user_id: int, *, session_id: str | None = None) -> str:
    """Create a signed HS256 JWT access token with ``sub``, ``iat`` and ``exp``."""
    validated_user_id = _validate_user_id(user_id)
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(validated_user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    if session_id is not None:
        payload["sid"] = session_id
    return jwt.encode(payload, _jwt_secret(), algorithm=_jwt_algorithm())


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate an HS256 JWT and return its claims.

    The signature, algorithm, expiration and required claims (``sub``, ``iat``,
    ``exp``) are verified. Raises :class:`InvalidAccessTokenError` when the token
    is malformed, expired, or its subject is not a valid positive user ID.
    """
    if not isinstance(token, str) or not token.strip():
        raise InvalidAccessTokenError("Invalid or expired access token")
    try:
        payload = jwt.decode(
            token,
            _jwt_secret(),
            algorithms=[_jwt_algorithm()],
            options={
                "require": ["sub", "iat", "exp"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
            },
        )
    except jwt.PyJWTError:
        raise InvalidAccessTokenError("Invalid or expired access token") from None

    _parse_subject(payload.get("sub"))
    return payload
