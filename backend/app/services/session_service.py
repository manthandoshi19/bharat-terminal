from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import wraps
import hashlib
import secrets
import uuid

from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import utc_now
from app.db.transaction import session_transaction
from app.models.auth_session import AuthRefreshToken, AuthSession
from app.models.user import User

Clock = Callable[[], datetime]

REFRESH_TOKEN_BYTES = 32
MAX_REVOCATION_REASON_LENGTH = 32

REVOCATION_REASON_USER_LOGOUT = "user_logout"
REVOCATION_REASON_REVOKE_ALL = "revoke_all"
REVOCATION_REASON_TOKEN_REUSE = "token_reuse_detected"
REVOCATION_REASON_INACTIVE_USER = "inactive_user"
REVOCATION_REASON_ADMIN = "admin_revoked"


class SessionServiceError(Exception):
    """Base domain error for server-managed authentication sessions."""


class SessionAccountInactiveError(SessionServiceError):
    """Raised when the target user account is missing or inactive."""


class SessionNotFoundError(SessionServiceError):
    """Raised when a session does not exist or is not owned by the user."""


class InvalidRefreshTokenError(SessionServiceError):
    """Raised when a refresh credential is unknown, expired, or revoked."""


class RefreshTokenReuseError(InvalidRefreshTokenError):
    """Raised when a consumed refresh credential is replayed.

    Under strict reuse detection, the associated session family is revoked
    and committed before this exception is raised.
    """


class _ConcurrentRotationConflict(Exception):
    """Internal control-flow signal when a conditional update matches 0 rows."""


@dataclass(frozen=True, slots=True)
class IssuedSession:
    session: AuthSession
    refresh_token: str = field(repr=False)
    refresh_token_id: int
    refresh_token_expires_at: datetime


@dataclass(frozen=True, slots=True)
class RotatedSession:
    session: AuthSession
    user: User
    refresh_token: str = field(repr=False)
    refresh_token_id: int
    refresh_token_expires_at: datetime


@dataclass(frozen=True, slots=True)
class SessionCleanupResult:
    deleted_sessions: int


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh credential (>= 32 random bytes)."""
    return secrets.token_urlsafe(REFRESH_TOKEN_BYTES)


def hash_refresh_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of an opaque refresh credential."""
    if (
        not isinstance(raw_token, str)
        or not raw_token
        or raw_token != raw_token.strip()
    ):
        raise InvalidRefreshTokenError("Invalid refresh credential")
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _ensure_utc_datetime(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Timestamps must be timezone-aware UTC datetimes")
    return value.astimezone(timezone.utc)


def _resolve_now(
    *,
    now: datetime | None = None,
    clock: Clock | None = None,
) -> datetime:
    if now is not None:
        return _ensure_utc_datetime(now)
    if clock is not None:
        return _ensure_utc_datetime(clock())
    return utc_now()


def _resolve_lifetimes(
    *,
    absolute_lifetime: timedelta | None = None,
    idle_timeout: timedelta | None = None,
) -> tuple[timedelta, timedelta]:
    resolved_absolute = (
        absolute_lifetime
        if absolute_lifetime is not None
        else timedelta(minutes=settings.session_absolute_lifetime_minutes)
    )
    resolved_idle = (
        idle_timeout
        if idle_timeout is not None
        else timedelta(minutes=settings.session_idle_timeout_minutes)
    )
    if resolved_absolute <= timedelta(0):
        raise ValueError("Absolute session lifetime must be positive")
    if resolved_idle <= timedelta(0):
        raise ValueError("Idle session timeout must be positive")
    if resolved_idle > resolved_absolute:
        raise ValueError("Idle session timeout must not exceed absolute lifetime")
    return resolved_absolute, resolved_idle


def _normalize_revocation_reason(reason: str) -> str:
    if not isinstance(reason, str):
        raise ValueError("Revocation reason must be a string")
    cleaned = reason.strip()
    if not cleaned:
        raise ValueError("Revocation reason must not be blank")
    if len(cleaned) > MAX_REVOCATION_REASON_LENGTH:
        raise ValueError(
            f"Revocation reason must be at most {MAX_REVOCATION_REASON_LENGTH} characters"
        )
    return cleaned


def _standalone(operation):
    """Use the caller only for its engine. Never end a caller transaction."""
    @wraps(operation)
    def run(db: Session, *args, **kwargs):
        engine = db.get_bind()
        if not isinstance(engine, Engine) or db.new or db.dirty or db.deleted:
            raise RuntimeError("A clean database session bound to an engine is required")
        # SQLite has a single writer. Fail before competing with our caller's
        # own lock, including writes issued through textual SQL or Connection.
        if db.in_transaction() and engine.dialect.name == "sqlite":
            if db.connection().connection.driver_connection.in_transaction:
                raise RuntimeError("A clean database session without a SQLite transaction is required")
        with Session(engine, expire_on_commit=False) as owned:
            return operation(owned, *args, **kwargs)
    return run


def validate_active_user(user: User | None) -> User:
    """Validate that a user record exists and is active."""
    if user is None or not user.is_active:
        raise SessionAccountInactiveError("User account is inactive")
    return user


def validate_session_ownership(
    db: Session,
    *,
    session_id: uuid.UUID,
    user_id: int,
) -> AuthSession:
    """Fetch an AuthSession owned by ``user_id`` or raise SessionNotFoundError."""
    auth_session = db.scalar(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.user_id == user_id,
        )
    )
    if auth_session is None:
        raise SessionNotFoundError("Authentication session not found")
    return auth_session


def is_session_expired(auth_session: AuthSession, *, at: datetime) -> bool:
    """Return True when the session has reached its absolute expiration."""
    current_time = _ensure_utc_datetime(at)
    return auth_session.expires_at <= current_time


def is_session_idle_expired(auth_session: AuthSession, *, at: datetime) -> bool:
    """Return True when the session has reached its idle expiration."""
    current_time = _ensure_utc_datetime(at)
    return auth_session.idle_expires_at <= current_time


def validate_session_active(
    auth_session: AuthSession,
    *,
    now: datetime | None = None,
    clock: Clock | None = None,
) -> None:
    """Validate that a session is neither revoked nor expired."""
    current_time = _resolve_now(now=now, clock=clock)
    if auth_session.revoked_at is not None:
        raise InvalidRefreshTokenError("Session has been revoked")
    if is_session_expired(auth_session, at=current_time):
        raise InvalidRefreshTokenError("Session has expired")
    if is_session_idle_expired(auth_session, at=current_time):
        raise InvalidRefreshTokenError("Session idle timeout expired")


def create_refresh_credential_in_tx(
    db: Session,
    *,
    session_id: uuid.UUID,
    expires_at: datetime,
    now: datetime | None = None,
    clock: Clock | None = None,
) -> tuple[AuthRefreshToken, str]:
    """Create and flush an initial or replacement refresh token inside a tx."""
    current_time = _resolve_now(now=now, clock=clock)
    resolved_expires_at = _ensure_utc_datetime(expires_at)
    raw_token = generate_refresh_token()
    token_hash = hash_refresh_token(raw_token)
    token_record = AuthRefreshToken(
        session_id=session_id,
        token_hash=token_hash,
        created_at=current_time,
        expires_at=resolved_expires_at,
    )
    db.add(token_record)
    db.flush()
    return token_record, raw_token


def create_session_in_tx(
    db: Session,
    *,
    user: User,
    now: datetime | None = None,
    clock: Clock | None = None,
    absolute_lifetime: timedelta | None = None,
    idle_timeout: timedelta | None = None,
) -> IssuedSession:
    """Create an AuthSession and initial AuthRefreshToken in an open tx.

    Designed to compose cleanly with other operations (such as password
    rehashing during login) inside a single ``session_transaction(db)``.
    Does not commit.
    """
    validate_active_user(user)
    current_time = _resolve_now(now=now, clock=clock)
    abs_lifetime, idle_to = _resolve_lifetimes(
        absolute_lifetime=absolute_lifetime,
        idle_timeout=idle_timeout,
    )

    expires_at = current_time + abs_lifetime
    idle_expires_at = min(current_time + idle_to, expires_at)

    auth_session = AuthSession(
        user_id=user.id,
        created_at=current_time,
        last_refreshed_at=current_time,
        expires_at=expires_at,
        idle_expires_at=idle_expires_at,
    )
    db.add(auth_session)
    db.flush()

    token_record, raw_token = create_refresh_credential_in_tx(
        db,
        session_id=auth_session.id,
        expires_at=idle_expires_at,
        now=current_time,
    )
    return IssuedSession(
        session=auth_session,
        refresh_token=raw_token,
        refresh_token_id=token_record.id,
        refresh_token_expires_at=token_record.expires_at,
    )


@_standalone
def create_authenticated_session(
    db: Session,
    *,
    user_id: int,
    now: datetime | None = None,
    clock: Clock | None = None,
    absolute_lifetime: timedelta | None = None,
    idle_timeout: timedelta | None = None,
) -> IssuedSession:
    """Create and atomically commit a new authenticated session and credential."""
    current_time = _resolve_now(now=now, clock=clock)
    with session_transaction(db):
        user = db.scalar(select(User).where(User.id == user_id))
        validate_active_user(user)
        issued = create_session_in_tx(
            db,
            user=user,
            now=current_time,
            absolute_lifetime=absolute_lifetime,
            idle_timeout=idle_timeout,
        )
    return issued


def _revoke_session_family_in_tx(
    db: Session,
    *,
    session_id: uuid.UUID,
    revoked_at: datetime,
    reason: str,
) -> None:
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.id == session_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at, revocation_reason=reason)
    )
    db.execute(
        update(AuthRefreshToken)
        .where(
            AuthRefreshToken.session_id == session_id,
            AuthRefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )


def _persist_reuse_revocation(
    db: Session,
    *,
    session_id: uuid.UUID,
    revoked_at: datetime,
) -> None:
    # Commit reuse-triggered revocation in its own transaction so raising
    # RefreshTokenReuseError afterwards never rolls back the security action.
    with session_transaction(db):
        _revoke_session_family_in_tx(
            db,
            session_id=session_id,
            revoked_at=revoked_at,
            reason=REVOCATION_REASON_TOKEN_REUSE,
        )


@_standalone
def rotate_refresh_token(
    db: Session,
    *,
    raw_token: str,
    now: datetime | None = None,
    clock: Clock | None = None,
    idle_timeout: timedelta | None = None,
    expected_session: str | None = None,
) -> RotatedSession:
    """Atomically rotate an active refresh credential.

    Concurrency & strict reuse policy:
    - Uses conditional UPDATE statements guarded by ``consumed_at IS NULL``,
      ``revoked_at IS NULL``, and expiration predicates, plus the database
      partial unique index ``uq_auth_refresh_tokens_active_session``.
    - If a consumed credential is replayed against an otherwise active session
      (including from a simultaneous concurrent refresh race), the entire
      session family is revoked and committed before raising
      :class:`RefreshTokenReuseError`.
    """
    token_hash = hash_refresh_token(raw_token)
    current_time = _resolve_now(now=now, clock=clock)
    _, resolved_idle = _resolve_lifetimes(idle_timeout=idle_timeout)

    row = db.execute(
        select(AuthRefreshToken, AuthSession, User)
        .join(AuthSession, AuthRefreshToken.session_id == AuthSession.id)
        .join(User, AuthSession.user_id == User.id)
        .where(AuthRefreshToken.token_hash == token_hash)
    ).first()

    if row is None:
        db.rollback()
        raise InvalidRefreshTokenError("Invalid refresh credential")

    token_record, auth_session, user = row
    if expected_session is not None and str(auth_session.id) != expected_session:
        raise InvalidRefreshTokenError("Session changed")
    if not user.is_active:
        db.rollback()
        raise SessionAccountInactiveError("User account is inactive")

    if auth_session.revoked_at is not None:
        db.rollback()
        raise InvalidRefreshTokenError("Session has been revoked")

    if token_record.consumed_at is not None:
        session_id = auth_session.id
        db.rollback()
        _persist_reuse_revocation(
            db,
            session_id=session_id,
            revoked_at=current_time,
        )
        raise RefreshTokenReuseError(
            "Refresh credential reuse detected; session revoked"
        )

    if token_record.revoked_at is not None:
        db.rollback()
        raise InvalidRefreshTokenError("Refresh credential has been revoked")

    if token_record.expires_at <= current_time:
        db.rollback()
        raise InvalidRefreshTokenError("Refresh credential has expired")

    try:
        validate_session_active(auth_session, now=current_time)
    except InvalidRefreshTokenError:
        db.rollback()
        raise

    token_id = token_record.id
    session_id = auth_session.id
    user_id = user.id
    session_expires_at = auth_session.expires_at
    new_idle_expires_at = min(current_time + resolved_idle, session_expires_at)

    # End our own read-only snapshot (db was verified clean at entry) before
    # opening the atomic write transaction.
    db.rollback()

    try:
        with session_transaction(db):
            consume_result = db.execute(
                update(AuthRefreshToken)
                .where(
                    AuthRefreshToken.id == token_id,
                    AuthRefreshToken.session_id == session_id,
                    AuthRefreshToken.consumed_at.is_(None),
                    AuthRefreshToken.revoked_at.is_(None),
                    AuthRefreshToken.expires_at > current_time,
                )
                .values(consumed_at=current_time)
            )
            if consume_result.rowcount != 1:
                raise _ConcurrentRotationConflict

            # Revalidate account activity inside the write transaction (with row
            # lock on PostgreSQL and under SQLite's write lock) so a concurrent
            # deactivation committed before rotation cannot be bypassed.
            is_user_active = db.scalar(
                select(User.is_active)
                .where(User.id == user_id)
                .with_for_update()
            )
            if not is_user_active:
                raise SessionAccountInactiveError("User account is inactive")

            active_user_subquery = select(User.id).where(
                User.id == user_id,
                User.is_active.is_(True),
            )
            session_result = db.execute(
                update(AuthSession)
                .where(
                    AuthSession.id == session_id,
                    AuthSession.user_id.in_(active_user_subquery),
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > current_time,
                    AuthSession.idle_expires_at > current_time,
                )
                .values(
                    last_refreshed_at=current_time,
                    idle_expires_at=new_idle_expires_at,
                )
            )
            if session_result.rowcount != 1:
                raise _ConcurrentRotationConflict

            replacement_token, new_raw_token = create_refresh_credential_in_tx(
                db,
                session_id=session_id,
                expires_at=new_idle_expires_at,
                now=current_time,
            )
            replacement_id = replacement_token.id
            replacement_expires_at = replacement_token.expires_at
    except _ConcurrentRotationConflict:
        latest = db.execute(
            select(AuthRefreshToken, AuthSession, User)
            .join(AuthSession, AuthRefreshToken.session_id == AuthSession.id)
            .join(User, AuthSession.user_id == User.id)
            .where(AuthRefreshToken.id == token_id)
        ).first()
        if latest is not None:
            latest_token, latest_session, latest_user = latest
            if not latest_user.is_active:
                db.rollback()
                raise SessionAccountInactiveError("User account is inactive") from None
            if latest_session.revoked_at is not None:
                db.rollback()
                raise InvalidRefreshTokenError("Session has been revoked") from None
            if latest_token.consumed_at is not None:
                db.rollback()
                _persist_reuse_revocation(
                    db,
                    session_id=session_id,
                    revoked_at=current_time,
                )
                raise RefreshTokenReuseError(
                    "Refresh credential reuse detected; session revoked"
                ) from None
        db.rollback()
        raise InvalidRefreshTokenError("Refresh session is no longer valid") from None

    refreshed_session = db.scalar(
        select(AuthSession).where(AuthSession.id == session_id)
    )
    refreshed_user = db.scalar(select(User).where(User.id == user_id))
    assert refreshed_session is not None and refreshed_user is not None

    return RotatedSession(
        session=refreshed_session,
        user=refreshed_user,
        refresh_token=new_raw_token,
        refresh_token_id=replacement_id,
        refresh_token_expires_at=replacement_expires_at,
    )


@_standalone
def revoke_session(
    db: Session,
    *,
    session_id: uuid.UUID,
    user_id: int,
    reason: str = REVOCATION_REASON_USER_LOGOUT,
    now: datetime | None = None,
    clock: Clock | None = None,
) -> AuthSession:
    """Idempotently revoke one session owned by ``user_id``."""
    normalized_reason = _normalize_revocation_reason(reason)
    current_time = _resolve_now(now=now, clock=clock)

    with session_transaction(db):
        auth_session = validate_session_ownership(
            db, session_id=session_id, user_id=user_id
        )
        _revoke_session_family_in_tx(
            db,
            session_id=auth_session.id,
            revoked_at=current_time,
            reason=normalized_reason,
        )

    db.refresh(auth_session)
    return auth_session


@_standalone
def revoke_all_user_sessions(
    db: Session,
    *,
    user_id: int,
    reason: str = REVOCATION_REASON_REVOKE_ALL,
    now: datetime | None = None,
    clock: Clock | None = None,
) -> int:
    """Idempotently revoke all active sessions and tokens for ``user_id``."""
    normalized_reason = _normalize_revocation_reason(reason)
    current_time = _resolve_now(now=now, clock=clock)

    return _revoke_all(db, user_id, current_time, normalized_reason)


def _revoke_all(db: Session, user_id: int, current_time: datetime, normalized_reason: str) -> int:
    with session_transaction(db):
        session_ids_subquery = select(AuthSession.id).where(
            AuthSession.user_id == user_id
        )
        session_result = db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=current_time, revocation_reason=normalized_reason)
        )
        db.execute(
            update(AuthRefreshToken)
            .where(
                AuthRefreshToken.session_id.in_(session_ids_subquery),
                AuthRefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=current_time)
        )
        revoked_count = int(session_result.rowcount or 0)

    return revoked_count


@_standalone
def cleanup_expired_sessions(
    db: Session,
    *,
    batch_size: int = 100,
    now: datetime | None = None,
    clock: Clock | None = None,
) -> SessionCleanupResult:
    """Delete up to ``batch_size`` expired sessions and their token records."""
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
        raise ValueError("batch_size must be a positive integer")
    current_time = _resolve_now(now=now, clock=clock)

    with session_transaction(db):
        expired_ids = list(
            db.scalars(
                select(AuthSession.id)
                .where(
                    (AuthSession.expires_at <= current_time)
                    | (AuthSession.idle_expires_at <= current_time)
                )
                .order_by(AuthSession.expires_at.asc(), AuthSession.id.asc())
                .limit(batch_size)
            ).all()
        )
        if not expired_ids:
            return SessionCleanupResult(deleted_sessions=0)

        db.execute(
            delete(AuthRefreshToken).where(
                AuthRefreshToken.session_id.in_(expired_ids)
            )
        )
        deleted_result = db.execute(
            delete(AuthSession).where(AuthSession.id.in_(expired_ids))
        )
        deleted_count = int(deleted_result.rowcount or 0)

    return SessionCleanupResult(deleted_sessions=deleted_count)


@_standalone
def logout_by_cookie(db: Session, *, raw_token: str, expected_session: str | None,
                     everywhere: bool) -> None:
    """Derive ownership from the refresh credential, never from a client user ID."""
    now = utc_now()
    row = db.execute(
        select(AuthSession.id, AuthSession.user_id)
        .join(AuthRefreshToken, AuthRefreshToken.session_id == AuthSession.id)
        .join(User, User.id == AuthSession.user_id)
        .where(
            AuthRefreshToken.token_hash == hash_refresh_token(raw_token),
            AuthRefreshToken.consumed_at.is_(None),
            AuthRefreshToken.revoked_at.is_(None),
            AuthRefreshToken.expires_at > now,
            AuthSession.revoked_at.is_(None),
            AuthSession.idle_expires_at > now,
            AuthSession.expires_at > now,
            User.is_active.is_(True),
        )
    ).first()
    if row is None or (expected_session is not None and str(row.id) != expected_session):
        raise InvalidRefreshTokenError("Invalid refresh credential")
    if everywhere:
        _revoke_all(db, row.user_id, now, REVOCATION_REASON_REVOKE_ALL)
    else:
        with session_transaction(db):
            _revoke_session_family_in_tx(
                db, session_id=row.id, revoked_at=now, reason=REVOCATION_REASON_USER_LOGOUT
            )
