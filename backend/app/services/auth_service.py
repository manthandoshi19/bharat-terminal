from __future__ import annotations

import sqlite3

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.db.transaction import session_transaction
from app.models.user import User, normalize_email
from app.services.session_service import IssuedSession, create_session_in_tx

# Precomputed valid Argon2id hash used only to equalize verification work for
# unknown-email login attempts (reduces timing-based user enumeration).
_DUMMY_PASSWORD_HASH = hash_password("bharat-terminal-dummy-password-timing-check")


class EmailAlreadyRegisteredError(Exception):
    """Raised when registration targets an email that already exists."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials do not match an active account."""


def _is_email_conflict(exc: IntegrityError) -> bool:
    # Only the email constraint represents a registration race.
    cause = exc.orig
    if isinstance(cause, sqlite3.IntegrityError):
        return cause.args == ("UNIQUE constraint failed: users.email",)
    state = getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)
    diag = getattr(cause, "diag", None)
    return state == "23505" and getattr(diag, "constraint_name", None) == "uq_users_email"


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
        with session_transaction(db):
            db.add(user)
            db.flush()
    except IntegrityError as exc:
        if not _is_email_conflict(exc):
            raise
        raise EmailAlreadyRegisteredError from None

    return user


def login_user(
    db: Session,
    *,
    email: str,
    password: str,
) -> tuple[User, str, IssuedSession]:
    """Validate credentials, upgrade outdated hashes, and issue an access token."""
    if db.in_transaction():
        raise RuntimeError("Login requires a fresh request session")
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

    # The session insert acquires SQLite's writer lock. Check the account
    # again under that lock before committing either issuance or rehash.
    with session_transaction(db):
        issued = create_session_in_tx(db, user=user)
        current_hash = db.scalar(
            select(User.password_hash)
            .where(User.id == user.id, User.is_active.is_(True))
            .with_for_update()
        )
        if current_hash != user.password_hash:
            raise InvalidCredentialsError
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

    access_token = create_access_token(user.id, session_id=str(issued.session.id))
    return user, access_token, issued
