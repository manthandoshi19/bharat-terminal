from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import logging
import sqlite3
import threading
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.storage import _temporary
from app.core.config import Settings, settings
from app.db.base import Base
from app.db.session import create_db_engine
from app.db.transaction import session_transaction
from app.models.auth_session import AuthRefreshToken, AuthSession
from app.models.user import User
from app.services import session_service
from app.services.session_service import (
    REVOCATION_REASON_REVOKE_ALL,
    REVOCATION_REASON_TOKEN_REUSE,
    REVOCATION_REASON_USER_LOGOUT,
    InvalidRefreshTokenError,
    IssuedSession,
    RefreshTokenReuseError,
    RotatedSession,
    SessionAccountInactiveError,
    SessionNotFoundError,
    cleanup_expired_sessions,
    create_authenticated_session,
    create_session_in_tx,
    hash_refresh_token,
    is_session_expired,
    is_session_idle_expired,
    revoke_all_user_sessions,
    revoke_session,
    rotate_refresh_token,
    validate_session_ownership,
)


def _make_user(
    db: Session,
    *,
    email: str = "session.user@example.com",
    is_active: bool = True,
) -> User:
    user = User(
        email=email,
        full_name="Session Tester",
        password_hash="test-only-placeholder-not-a-real-hash",
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


class _SteppedClock:
    def __init__(self, initial: datetime) -> None:
        self.current = initial

    def __call__(self) -> datetime:
        return self.current

    def advance(self, delta: timedelta) -> datetime:
        self.current = self.current + delta
        return self.current


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def test_session_configuration_defaults_and_validation() -> None:
    assert settings.session_absolute_lifetime_minutes == 7 * 24 * 60
    assert settings.session_idle_timeout_minutes == 24 * 60

    with pytest.raises(ValidationError):
        Settings(
            environment="test",
            jwt_secret_key="",
            session_absolute_lifetime_minutes=0,
        )

    with pytest.raises(ValidationError):
        Settings(
            environment="test",
            jwt_secret_key="",
            session_idle_timeout_minutes=-5,
        )

    with pytest.raises(ValidationError):
        Settings(
            environment="test",
            jwt_secret_key="",
            session_absolute_lifetime_minutes=60,
            session_idle_timeout_minutes=61,
        )


# ---------------------------------------------------------------------------
# Session Creation
# ---------------------------------------------------------------------------


def test_session_creation_ownership_multiple_and_digest_only(
    db_engine: Engine,
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    user = _make_user(db_session, email="creator@example.com")
    clock = _SteppedClock(datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc))

    issued_1 = create_authenticated_session(db_session, user_id=user.id, clock=clock)
    issued_2 = create_authenticated_session(db_session, user_id=user.id, clock=clock)

    assert issued_1.session.id != issued_2.session.id
    assert issued_1.session.user_id == user.id
    assert issued_2.session.user_id == user.id
    assert issued_1.refresh_token != issued_2.refresh_token
    assert len(issued_1.refresh_token) >= 43

    expected_hash_1 = hashlib.sha256(issued_1.refresh_token.encode("utf-8")).hexdigest()
    assert hash_refresh_token(issued_1.refresh_token) == expected_hash_1

    with Session(db_engine) as verify_db:
        tokens = list(
            verify_db.scalars(
                select(AuthRefreshToken).order_by(AuthRefreshToken.id.asc())
            ).all()
        )
        assert len(tokens) == 2
        assert tokens[0].token_hash == expected_hash_1
        assert issued_1.refresh_token not in repr(tokens[0])
        assert expected_hash_1 not in repr(tokens[0])
        assert issued_1.refresh_token not in repr(issued_1.session)

        owned = validate_session_ownership(
            verify_db, session_id=issued_1.session.id, user_id=user.id
        )
        assert owned.id == issued_1.session.id

    assert issued_1.refresh_token not in caplog.text
    assert issued_2.refresh_token not in caplog.text
    assert expected_hash_1 not in caplog.text


def test_session_creation_rejects_inactive_and_missing_user(
    db_engine: Engine,
    db_session: Session,
) -> None:
    inactive = _make_user(
        db_session, email="inactive@example.com", is_active=False
    )

    with pytest.raises(SessionAccountInactiveError):
        create_authenticated_session(db_session, user_id=inactive.id)

    with pytest.raises(SessionAccountInactiveError):
        create_authenticated_session(db_session, user_id=999_999)

    with Session(db_engine) as verify_db:
        assert verify_db.scalar(select(func.count(AuthSession.id))) == 0
        assert verify_db.scalar(select(func.count(AuthRefreshToken.id))) == 0


def test_session_creation_rolls_back_on_commit_failure(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="rollback.create@example.com")

    with patch.object(
        Session,
        "commit",
        side_effect=SQLAlchemyError("simulated commit failure"),
    ):
        with pytest.raises(SQLAlchemyError):
            create_authenticated_session(db_session, user_id=user.id)

    with Session(db_engine) as verify_db:
        assert verify_db.scalar(select(func.count(AuthSession.id))) == 0
        assert verify_db.scalar(select(func.count(AuthRefreshToken.id))) == 0


def test_create_session_in_tx_composes_atomically_with_user_update(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="compose@example.com")
    clock = _SteppedClock(datetime(2026, 12, 25, 11, 0, tzinfo=timezone.utc))

    with session_transaction(db_session):
        user.full_name = "Updated Inside Login Tx"
        issued = create_session_in_tx(db_session, user=user, clock=clock)

    with Session(db_engine) as verify_db:
        persisted_user = verify_db.scalar(select(User).where(User.id == user.id))
        assert persisted_user is not None
        assert persisted_user.full_name == "Updated Inside Login Tx"
        assert (
            verify_db.scalar(
                select(AuthSession).where(AuthSession.id == issued.session.id)
            )
            is not None
        )


# ---------------------------------------------------------------------------
# Expiration
# ---------------------------------------------------------------------------


def test_expiration_boundaries_and_idle_extension_clamped_to_absolute(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="expiry@example.com")
    t0 = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    clock = _SteppedClock(t0)

    issued = create_authenticated_session(
        db_session,
        user_id=user.id,
        clock=clock,
        absolute_lifetime=timedelta(hours=3),
        idle_timeout=timedelta(hours=2),
    )
    assert issued.session.expires_at == t0 + timedelta(hours=3)
    assert issued.session.idle_expires_at == t0 + timedelta(hours=2)

    # Valid 1 second before idle expiration.
    clock.advance(timedelta(hours=2) - timedelta(seconds=1))
    assert not is_session_idle_expired(issued.session, at=clock())
    assert not is_session_expired(issued.session, at=clock())

    rotated = rotate_refresh_token(
        db_session,
        raw_token=issued.refresh_token,
        clock=clock,
        idle_timeout=timedelta(hours=2),
    )
    # Idle window would be t0 + 4h - 1s, but must clamp to absolute t0 + 3h.
    assert rotated.session.expires_at == t0 + timedelta(hours=3)
    assert rotated.session.idle_expires_at == t0 + timedelta(hours=3)
    assert rotated.refresh_token_expires_at == t0 + timedelta(hours=3)
    assert rotated.session.last_refreshed_at == clock()

    # Exact absolute expiration boundary is rejected.
    clock.current = t0 + timedelta(hours=3)
    assert is_session_expired(rotated.session, at=clock())
    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token(
            db_session,
            raw_token=rotated.refresh_token,
            clock=clock,
            idle_timeout=timedelta(hours=2),
        )


def test_exact_idle_expiration_boundary_rejected(
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="idle.boundary@example.com")
    t0 = datetime(2026, 12, 25, 13, 0, tzinfo=timezone.utc)
    clock = _SteppedClock(t0)

    issued = create_authenticated_session(
        db_session,
        user_id=user.id,
        clock=clock,
        absolute_lifetime=timedelta(hours=10),
        idle_timeout=timedelta(minutes=30),
    )
    clock.advance(timedelta(minutes=30))
    assert is_session_idle_expired(issued.session, at=clock())

    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token(
            db_session,
            raw_token=issued.refresh_token,
            clock=clock,
            idle_timeout=timedelta(minutes=30),
        )


# ---------------------------------------------------------------------------
# Rotation & Reuse Detection
# ---------------------------------------------------------------------------


def test_rotation_lifecycle_unknown_and_reuse_detection_persists(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="rotate@example.com")
    clock = _SteppedClock(datetime(2026, 12, 25, 14, 0, tzinfo=timezone.utc))

    issued = create_authenticated_session(db_session, user_id=user.id, clock=clock)

    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token(
            db_session,
            raw_token="unknown-token-never-issued",
            clock=clock,
        )

    clock.advance(timedelta(minutes=5))
    rotated_1 = rotate_refresh_token(
        db_session, raw_token=issued.refresh_token, clock=clock
    )
    assert rotated_1.refresh_token != issued.refresh_token

    # Replacement credential works for a second rotation.
    clock.advance(timedelta(minutes=5))
    rotated_2 = rotate_refresh_token(
        db_session, raw_token=rotated_1.refresh_token, clock=clock
    )

    # Replaying the original consumed token triggers strict family revocation
    # and commits that revocation even though RefreshTokenReuseError is raised.
    clock.advance(timedelta(minutes=1))
    with pytest.raises(RefreshTokenReuseError) as exc_info:
        rotate_refresh_token(
            db_session, raw_token=issued.refresh_token, clock=clock
        )
    assert issued.refresh_token not in str(exc_info.value)

    with Session(db_engine) as verify_db:
        persisted_session = verify_db.scalar(
            select(AuthSession).where(AuthSession.id == issued.session.id)
        )
        assert persisted_session is not None
        assert persisted_session.revoked_at == clock()
        assert persisted_session.revocation_reason == REVOCATION_REASON_TOKEN_REUSE

        active_count = verify_db.scalar(
            select(func.count(AuthRefreshToken.id)).where(
                AuthRefreshToken.session_id == issued.session.id,
                AuthRefreshToken.consumed_at.is_(None),
                AuthRefreshToken.revoked_at.is_(None),
            )
        )
        assert active_count == 0

    # Latest replacement token is now rejected because the family is revoked.
    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token(
            db_session, raw_token=rotated_2.refresh_token, clock=clock
        )


def test_rotation_failure_rolls_back_without_consuming_original_token(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="fail.insert@example.com")
    clock = _SteppedClock(datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc))
    issued = create_authenticated_session(db_session, user_id=user.id, clock=clock)

    with patch.object(
        session_service,
        "create_refresh_credential_in_tx",
        side_effect=SQLAlchemyError("simulated replacement insert failure"),
    ):
        with pytest.raises(SQLAlchemyError):
            rotate_refresh_token(
                db_session, raw_token=issued.refresh_token, clock=clock
            )

    with Session(db_engine) as verify_db:
        original = verify_db.scalar(
            select(AuthRefreshToken).where(
                AuthRefreshToken.id == issued.refresh_token_id
            )
        )
        assert original is not None
        assert original.consumed_at is None
        assert original.revoked_at is None

    # Original token must still be usable after the failed rotation rolled back.
    clock.advance(timedelta(minutes=1))
    recovered = rotate_refresh_token(
        db_session, raw_token=issued.refresh_token, clock=clock
    )
    assert recovered.refresh_token != issued.refresh_token


# ---------------------------------------------------------------------------
# Revocation
# ---------------------------------------------------------------------------


def test_revocation_individual_idempotent_all_sessions_and_isolation(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user_a = _make_user(db_session, email="user.a@example.com")
    user_b = _make_user(db_session, email="user.b@example.com")
    clock = _SteppedClock(datetime(2026, 12, 25, 16, 0, tzinfo=timezone.utc))

    a_sess_1 = create_authenticated_session(db_session, user_id=user_a.id, clock=clock)
    a_sess_2 = create_authenticated_session(db_session, user_id=user_a.id, clock=clock)
    b_sess = create_authenticated_session(db_session, user_id=user_b.id, clock=clock)

    # Cross-user ownership check fails cleanly.
    with pytest.raises(SessionNotFoundError):
        validate_session_ownership(
            db_session, session_id=b_sess.session.id, user_id=user_a.id
        )
    with pytest.raises(SessionNotFoundError):
        revoke_session(
            db_session,
            session_id=b_sess.session.id,
            user_id=user_a.id,
            clock=clock,
        )

    # Revoke user A's first session, then repeat idempotently.
    clock.advance(timedelta(minutes=2))
    first_revoke_at = clock()
    revoked_1 = revoke_session(
        db_session,
        session_id=a_sess_1.session.id,
        user_id=user_a.id,
        reason=REVOCATION_REASON_USER_LOGOUT,
        clock=clock,
    )
    assert revoked_1.revoked_at == first_revoke_at
    assert revoked_1.revocation_reason == REVOCATION_REASON_USER_LOGOUT

    clock.advance(timedelta(minutes=3))
    revoked_repeat = revoke_session(
        db_session,
        session_id=a_sess_1.session.id,
        user_id=user_a.id,
        reason=REVOCATION_REASON_USER_LOGOUT,
        clock=clock,
    )
    assert revoked_repeat.revoked_at == first_revoke_at

    # Revoked session cannot refresh.
    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token(
            db_session, raw_token=a_sess_1.refresh_token, clock=clock
        )

    # Revoke all remaining active sessions for user A; user B remains active.
    revoked_count = revoke_all_user_sessions(
        db_session,
        user_id=user_a.id,
        reason=REVOCATION_REASON_REVOKE_ALL,
        clock=clock,
    )
    assert revoked_count == 1

    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token(
            db_session, raw_token=a_sess_2.refresh_token, clock=clock
        )

    # User B's session is unaffected.
    b_rotated = rotate_refresh_token(
        db_session, raw_token=b_sess.refresh_token, clock=clock
    )
    assert b_rotated.session.user_id == user_b.id

    # Deactivating user B prevents further refresh.
    user_b_row = db_session.scalar(select(User).where(User.id == user_b.id))
    assert user_b_row is not None
    user_b_row.is_active = False
    db_session.commit()
    with pytest.raises(SessionAccountInactiveError):
        rotate_refresh_token(
            db_session, raw_token=b_rotated.refresh_token, clock=clock
        )


# ---------------------------------------------------------------------------
# Concurrency (File-backed SQLite, separate connections & sessions)
# ---------------------------------------------------------------------------


def test_concurrent_rotation_two_sessions_at_most_one_wins_and_reuse_revokes(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "concurrent_rotation.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    t0 = datetime(2026, 12, 25, 17, 0, tzinfo=timezone.utc)

    try:
        with Session(engine) as setup_db:
            user = _make_user(setup_db, email="race@example.com")
            issued = create_authenticated_session(
                setup_db, user_id=user.id, now=t0
            )
            raw_token = issued.refresh_token
            session_id = issued.session.id

        # Deterministic interleaved contention: both sessions read the token
        # first; session 1 rotates and commits; session 2 then attempts rotation
        # with the same credential and must trigger strict reuse revocation.
        barrier = threading.Barrier(2)
        results: list[tuple[str, str]] = []
        results_lock = threading.Lock()
        tx1_committed = threading.Event()

        def worker(worker_id: int) -> None:
            with Session(engine) as worker_db:
                # Synchronize both workers so they start concurrently.
                barrier.wait(timeout=5)
                if worker_id == 2:
                    assert tx1_committed.wait(timeout=5)
                try:
                    rotated = rotate_refresh_token(
                        worker_db,
                        raw_token=raw_token,
                        now=t0 + timedelta(minutes=1),
                    )
                    with results_lock:
                        results.append(("ok", rotated.refresh_token))
                except RefreshTokenReuseError:
                    with results_lock:
                        results.append(("reuse_rejected", ""))
                finally:
                    if worker_id == 1:
                        tx1_committed.set()

        t1 = threading.Thread(target=worker, args=(1,))
        t2 = threading.Thread(target=worker, args=(2,))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert not t1.is_alive() and not t2.is_alive()
        outcomes = [status for status, _ in results]
        assert outcomes.count("ok") == 1
        assert outcomes.count("reuse_rejected") == 1

        winning_token = next(tok for status, tok in results if status == "ok")

        with Session(engine) as verify_db:
            persisted_session = verify_db.scalar(
                select(AuthSession).where(AuthSession.id == session_id)
            )
            assert persisted_session is not None
            assert persisted_session.revoked_at is not None
            assert (
                persisted_session.revocation_reason
                == REVOCATION_REASON_TOKEN_REUSE
            )
            active_tokens = verify_db.scalar(
                select(func.count(AuthRefreshToken.id)).where(
                    AuthRefreshToken.session_id == session_id,
                    AuthRefreshToken.consumed_at.is_(None),
                    AuthRefreshToken.revoked_at.is_(None),
                )
            )
            assert active_tokens == 0

            # Even the winning replacement token is unusable after reuse revocation.
            with pytest.raises(InvalidRefreshTokenError):
                rotate_refresh_token(
                    verify_db,
                    raw_token=winning_token,
                    now=t0 + timedelta(minutes=2),
                )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_concurrent_rotation_simultaneous_barrier_race(tmp_path: Path) -> None:
    db_path = tmp_path / "simultaneous_race.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    t0 = datetime(2026, 12, 25, 17, 30, tzinfo=timezone.utc)

    try:
        with Session(engine) as setup_db:
            user = _make_user(setup_db, email="barrier.race@example.com")
            issued = create_authenticated_session(
                setup_db, user_id=user.id, now=t0
            )
            raw_token = issued.refresh_token
            session_id = issued.session.id

        barrier = threading.Barrier(2)
        outcomes: list[str] = []
        outcomes_lock = threading.Lock()

        def racer() -> None:
            with Session(engine) as worker_db:
                barrier.wait(timeout=5)
                try:
                    rotate_refresh_token(
                        worker_db,
                        raw_token=raw_token,
                        now=t0 + timedelta(minutes=1),
                    )
                    outcome = "ok"
                except RefreshTokenReuseError:
                    outcome = "reuse_rejected"
                except OperationalError as exc:
                    # SQLite may raise SQLITE_BUSY / locked under simultaneous
                    # write-lock upgrade; M9 treats this as temporary 503.
                    assert _temporary(exc)
                    outcome = "db_locked"
                with outcomes_lock:
                    outcomes.append(outcome)

        t1 = threading.Thread(target=racer)
        t2 = threading.Thread(target=racer)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert not t1.is_alive() and not t2.is_alive()
        assert len(outcomes) == 2
        assert set(outcomes) <= {"ok", "reuse_rejected", "db_locked"}
        assert outcomes.count("ok") <= 1

        if "db_locked" not in outcomes:
            assert outcomes.count("ok") == 1
            assert outcomes.count("reuse_rejected") == 1
        else:
            # SQLite write-lock contention is permitted, but unexplained
            # zero-success outcomes without db_locked are rejected.
            assert outcomes.count("ok") == 1 or outcomes.count("db_locked") >= 1

        with Session(engine) as verify_db:
            persisted_session = verify_db.scalar(
                select(AuthSession).where(AuthSession.id == session_id)
            )
            assert persisted_session is not None
            active_tokens = verify_db.scalar(
                select(func.count(AuthRefreshToken.id)).where(
                    AuthRefreshToken.session_id == session_id,
                    AuthRefreshToken.consumed_at.is_(None),
                    AuthRefreshToken.revoked_at.is_(None),
                )
            )
            if "reuse_rejected" in outcomes:
                assert persisted_session.revoked_at is not None
                assert (
                    persisted_session.revocation_reason
                    == REVOCATION_REASON_TOKEN_REUSE
                )
                assert active_tokens == 0
            elif outcomes.count("ok") == 1:
                assert persisted_session.revoked_at is None
                assert active_tokens == 1
            else:
                assert active_tokens <= 1
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.mark.parametrize("revoke_first", [True, False])
def test_concurrent_refresh_and_revocation_never_resurrect_session(
    tmp_path: Path,
    revoke_first: bool,
) -> None:
    db_path = tmp_path / f"revoke_race_{revoke_first}.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    t0 = datetime(2026, 12, 25, 18, 0, tzinfo=timezone.utc)

    try:
        with Session(engine) as setup_db:
            user = _make_user(setup_db, email="revoke.race@example.com")
            issued = create_authenticated_session(
                setup_db, user_id=user.id, now=t0
            )
            user_id = user.id
            session_id = issued.session.id
            raw_token = issued.refresh_token

        first_done = threading.Event()
        barrier = threading.Barrier(2)
        rotated_tokens: list[str] = []

        def run_refresh() -> None:
            with Session(engine) as db:
                barrier.wait(timeout=5)
                if revoke_first:
                    assert first_done.wait(timeout=5)
                try:
                    rotated = rotate_refresh_token(
                        db, raw_token=raw_token, now=t0 + timedelta(minutes=1)
                    )
                    rotated_tokens.append(rotated.refresh_token)
                except InvalidRefreshTokenError:
                    pass
                finally:
                    if not revoke_first:
                        first_done.set()

        def run_revoke() -> None:
            with Session(engine) as db:
                barrier.wait(timeout=5)
                if not revoke_first:
                    assert first_done.wait(timeout=5)
                revoke_session(
                    db,
                    session_id=session_id,
                    user_id=user_id,
                    reason=REVOCATION_REASON_USER_LOGOUT,
                    now=t0 + timedelta(minutes=2),
                )
                if revoke_first:
                    first_done.set()

        t_refresh = threading.Thread(target=run_refresh)
        t_revoke = threading.Thread(target=run_revoke)
        t_refresh.start()
        t_revoke.start()
        t_refresh.join(timeout=10)
        t_revoke.join(timeout=10)

        assert not t_refresh.is_alive() and not t_revoke.is_alive()

        with Session(engine) as verify_db:
            persisted_session = verify_db.scalar(
                select(AuthSession).where(AuthSession.id == session_id)
            )
            assert persisted_session is not None
            assert persisted_session.revoked_at is not None

            for candidate in [raw_token, *rotated_tokens]:
                with pytest.raises(InvalidRefreshTokenError):
                    rotate_refresh_token(
                        verify_db,
                        raw_token=candidate,
                        now=t0 + timedelta(minutes=3),
                    )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_sqlite_busy_classification_consistent_with_m9() -> None:
    sqlite_exc = sqlite3.OperationalError("database is locked")
    sqlite_exc.sqlite_errorcode = sqlite3.SQLITE_BUSY
    err = OperationalError("UPDATE ...", {}, sqlite_exc)
    assert _temporary(err) is True


def test_issued_and_rotated_session_repr_and_str_hide_refresh_token(
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="repr.check@example.com")
    t0 = datetime(2026, 12, 25, 18, 15, tzinfo=timezone.utc)
    auth_session = AuthSession(
        user_id=user.id,
        created_at=t0,
        last_refreshed_at=t0,
        expires_at=t0 + timedelta(days=7),
        idle_expires_at=t0 + timedelta(days=1),
    )
    synthetic_secret = "synthetic-refresh-credential-do-not-leak-0123456789"
    issued = IssuedSession(
        session=auth_session,
        refresh_token=synthetic_secret,
        refresh_token_id=1,
        refresh_token_expires_at=t0 + timedelta(days=1),
    )
    rotated = RotatedSession(
        session=auth_session,
        user=user,
        refresh_token=synthetic_secret,
        refresh_token_id=2,
        refresh_token_expires_at=t0 + timedelta(days=1),
    )

    assert synthetic_secret not in repr(issued)
    assert synthetic_secret not in str(issued)
    assert synthetic_secret not in repr(rotated)
    assert synthetic_secret not in str(rotated)


@pytest.mark.parametrize("flush_before_rotate", [False, True])
def test_rotate_refresh_token_rejects_unclean_session_without_discarding_caller_writes(
    db_engine: Engine,
    db_session: Session,
    flush_before_rotate: bool,
) -> None:
    user = _make_user(db_session, email=f"unclean.{flush_before_rotate}@example.com")
    t0 = datetime(2026, 12, 25, 18, 30, tzinfo=timezone.utc)
    issued = create_authenticated_session(db_session, user_id=user.id, now=t0)

    caller_user = User(
        email=f"caller.owned.{flush_before_rotate}@example.com",
        full_name="Caller Owned Write",
        password_hash="test-only-placeholder-not-a-real-hash",
    )
    db_session.add(caller_user)
    if flush_before_rotate:
        db_session.flush()

    with pytest.raises(RuntimeError, match="clean database session"):
        rotate_refresh_token(
            db_session,
            raw_token=issued.refresh_token,
            now=t0 + timedelta(minutes=1),
        )

    # Caller's pending or flushed work must still be intact and committable.
    db_session.commit()

    with Session(db_engine) as verify_db:
        persisted = verify_db.scalar(
            select(User).where(User.email == caller_user.email)
        )
        assert persisted is not None
        assert persisted.full_name == "Caller Owned Write"


def test_rotation_rejects_user_deactivated_before_guarded_write_transaction(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "deactivation_race.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    t0 = datetime(2026, 12, 25, 18, 45, tzinfo=timezone.utc)

    try:
        with Session(engine) as setup_db:
            user = _make_user(setup_db, email="deactivate.race@example.com")
            issued = create_authenticated_session(
                setup_db, user_id=user.id, now=t0
            )
            user_id = user.id
            raw_token = issued.refresh_token
            token_id = issued.refresh_token_id
            session_id = issued.session.id

        original_validate = session_service.validate_session_active

        def deactivate_after_initial_read(
            auth_session: AuthSession, *, now: datetime | None = None, clock=None
        ) -> None:
            original_validate(auth_session, now=now, clock=clock)
            with Session(engine) as admin_db:
                with session_transaction(admin_db):
                    admin_db.execute(
                        update(User)
                        .where(User.id == user_id)
                        .values(is_active=False)
                    )

        with patch.object(
            session_service,
            "validate_session_active",
            side_effect=deactivate_after_initial_read,
        ):
            with Session(engine) as rotate_db:
                with pytest.raises(SessionAccountInactiveError):
                    rotate_refresh_token(
                        rotate_db,
                        raw_token=raw_token,
                        now=t0 + timedelta(minutes=1),
                    )

        with Session(engine) as verify_db:
            original_token = verify_db.scalar(
                select(AuthRefreshToken).where(AuthRefreshToken.id == token_id)
            )
            assert original_token is not None
            assert original_token.consumed_at is None
            total_tokens = verify_db.scalar(
                select(func.count(AuthRefreshToken.id)).where(
                    AuthRefreshToken.session_id == session_id
                )
            )
            assert total_tokens == 1
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_concurrent_simultaneous_refresh_and_revocation_barrier_race(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "simultaneous_revoke_race.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    t0 = datetime(2026, 12, 25, 18, 55, tzinfo=timezone.utc)

    try:
        with Session(engine) as setup_db:
            user = _make_user(setup_db, email="simultaneous.revoke@example.com")
            issued = create_authenticated_session(
                setup_db, user_id=user.id, now=t0
            )
            user_id = user.id
            session_id = issued.session.id
            raw_token = issued.refresh_token

        barrier = threading.Barrier(2)
        rotated_tokens: list[str] = []
        outcomes: list[str] = []
        lock = threading.Lock()

        def run_refresh() -> None:
            with Session(engine) as db:
                barrier.wait(timeout=5)
                try:
                    rotated = rotate_refresh_token(
                        db, raw_token=raw_token, now=t0 + timedelta(minutes=1)
                    )
                    with lock:
                        rotated_tokens.append(rotated.refresh_token)
                        outcomes.append("refresh_ok")
                except InvalidRefreshTokenError:
                    with lock:
                        outcomes.append("refresh_rejected")
                except OperationalError as exc:
                    assert _temporary(exc)
                    with lock:
                        outcomes.append("refresh_db_locked")

        def run_revoke() -> None:
            with Session(engine) as db:
                barrier.wait(timeout=5)
                try:
                    revoke_session(
                        db,
                        session_id=session_id,
                        user_id=user_id,
                        reason=REVOCATION_REASON_USER_LOGOUT,
                        now=t0 + timedelta(minutes=2),
                    )
                    with lock:
                        outcomes.append("revoke_ok")
                except OperationalError as exc:
                    assert _temporary(exc)
                    with lock:
                        outcomes.append("revoke_db_locked")

        t_refresh = threading.Thread(target=run_refresh)
        t_revoke = threading.Thread(target=run_revoke)
        t_refresh.start()
        t_revoke.start()
        t_refresh.join(timeout=10)
        t_revoke.join(timeout=10)

        assert not t_refresh.is_alive() and not t_revoke.is_alive()
        assert len(outcomes) == 2

        # If revoke hit SQLITE_BUSY during the simultaneous write race, retrying
        # logout settles the revocation cleanly without leaving the session live.
        if "revoke_db_locked" in outcomes:
            with Session(engine) as settle_db:
                revoke_session(
                    settle_db,
                    session_id=session_id,
                    user_id=user_id,
                    reason=REVOCATION_REASON_USER_LOGOUT,
                    now=t0 + timedelta(minutes=2),
                )

        with Session(engine) as verify_db:
            persisted_session = verify_db.scalar(
                select(AuthSession).where(AuthSession.id == session_id)
            )
            assert persisted_session is not None
            assert persisted_session.revoked_at is not None

            for candidate in [raw_token, *rotated_tokens]:
                with pytest.raises(InvalidRefreshTokenError):
                    rotate_refresh_token(
                        verify_db,
                        raw_token=candidate,
                        now=t0 + timedelta(minutes=3),
                    )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------


def test_cleanup_expired_sessions_respects_batch_limit_and_preserves_active(
    db_engine: Engine,
    db_session: Session,
) -> None:
    user = _make_user(db_session, email="cleanup@example.com")
    t0 = datetime(2026, 12, 25, 19, 0, tzinfo=timezone.utc)

    # 3 expired sessions (2 idle-expired, 1 absolute-expired) + 1 active session.
    exp_1 = create_authenticated_session(
        db_session,
        user_id=user.id,
        now=t0,
        absolute_lifetime=timedelta(hours=5),
        idle_timeout=timedelta(minutes=10),
    )
    exp_2 = create_authenticated_session(
        db_session,
        user_id=user.id,
        now=t0,
        absolute_lifetime=timedelta(hours=6),
        idle_timeout=timedelta(minutes=15),
    )
    exp_3 = create_authenticated_session(
        db_session,
        user_id=user.id,
        now=t0,
        absolute_lifetime=timedelta(minutes=20),
        idle_timeout=timedelta(minutes=20),
    )
    active = create_authenticated_session(
        db_session,
        user_id=user.id,
        now=t0,
        absolute_lifetime=timedelta(hours=24),
        idle_timeout=timedelta(hours=2),
    )

    expired_ids = (exp_1.session.id, exp_2.session.id, exp_3.session.id)
    active_id = active.session.id
    cleanup_time = t0 + timedelta(minutes=30)

    first_batch = cleanup_expired_sessions(
        db_session, batch_size=2, now=cleanup_time
    )
    assert first_batch.deleted_sessions == 2

    second_batch = cleanup_expired_sessions(
        db_session, batch_size=2, now=cleanup_time
    )
    assert second_batch.deleted_sessions == 1

    third_batch = cleanup_expired_sessions(
        db_session, batch_size=2, now=cleanup_time
    )
    assert third_batch.deleted_sessions == 0

    with Session(db_engine) as verify_db:
        remaining_sessions = list(
            verify_db.scalars(select(AuthSession.id)).all()
        )
        assert remaining_sessions == [active_id]

        remaining_token_sessions = list(
            verify_db.scalars(select(AuthRefreshToken.session_id)).all()
        )
        assert remaining_token_sessions == [active_id]

        for expired_id in expired_ids:
            assert (
                verify_db.scalar(
                    select(AuthSession).where(AuthSession.id == expired_id)
                )
                is None
            )


@pytest.mark.parametrize("path", ["structured", "text", "connection", "nested"])
def test_caller_transaction_survives_rotation(db_engine, db_session, path):
    user = _make_user(db_session)
    issued = create_authenticated_session(db_session, user_id=user.id)
    statement = text("UPDATE users SET full_name='Changed'")
    if path == "structured":
        db_session.execute(update(User).values(full_name="Changed"))
    elif path == "connection":
        db_session.connection().execute(statement)
    elif path == "nested":
        db_session.execute(statement)
        with db_session.begin_nested() as savepoint:
            db_session.execute(update(User).values(full_name="Discard"))
            savepoint.rollback()
    else:
        db_session.execute(statement)
    with pytest.raises(RuntimeError, match="clean database session"):
        rotate_refresh_token(db_session, raw_token=issued.refresh_token)
    with Session(db_engine) as reader:
        assert reader.scalar(select(User.full_name)) == "Session Tester"
    db_session.commit()
    with Session(db_engine) as reader:
        assert reader.scalar(select(User.full_name)) == "Changed"
    db_session.scalar(select(User.id))
    outer = db_session.get_transaction()
    rotate_refresh_token(db_session, raw_token=issued.refresh_token)
    assert outer.is_active and db_session.get_transaction() is outer


def test_rotation_commit_failure_preserves_original(db_session):
    user = _make_user(db_session)
    issued = create_authenticated_session(db_session, user_id=user.id)
    with patch.object(Session, "commit", side_effect=SQLAlchemyError("failure")):
        with pytest.raises(SQLAlchemyError):
            rotate_refresh_token(db_session, raw_token=issued.refresh_token)
    rotate_refresh_token(db_session, raw_token=issued.refresh_token)
