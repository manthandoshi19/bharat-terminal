from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.models.user import User, normalize_email

# Precomputed valid Argon2id hash used only to equalize verification work for
# unknown-email login attempts (reduces timing-based user enumeration).
_DUMMY_PASSWORD_HASH = hash_password("bharat-terminal-dummy-password-timing-check")


class EmailAlreadyRegisteredError(Exception):
    """Raised when registration targets an email that already exists."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials do not match an active account."""


def register_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Create a new active user with an Argon2id password hash."""
    normalized_email = normalize_email(email)
    existing = db.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        raise EmailAlreadyRegisteredError

    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        is_active=True,
    )

    try:
        db.add(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyRegisteredError from exc

    db.refresh(user)
    return user


def login_user(
    db: Session,
    *,
    email: str,
    password: str,
) -> tuple[User, str]:
    """Validate credentials, upgrade outdated hashes, and issue an access token."""
    try:
        normalized_email = normalize_email(email)
    except ValueError:
        normalized_email = ""

    user = (
        db.scalar(select(User).where(User.email == normalized_email))
        if normalized_email
        else None
    )

    if user is None:
        # Perform a real Argon2 verification so unknown emails take similar time.
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise InvalidCredentialsError

    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError

    if not user.is_active:
        raise InvalidCredentialsError

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
        db.refresh(user)

    access_token = create_access_token(user.id)
    return user, access_token
