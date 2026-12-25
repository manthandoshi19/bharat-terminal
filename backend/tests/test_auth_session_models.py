from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, delete, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import Base
from app.db.session import create_db_engine
from app.models import (
    AIConversation,
    AIMessage,
    AlertCondition,
    AuthRefreshToken,
    AuthSession,
    Company,
    Exchange,
    IndexHistory,
    MarketIndex,
    MessageRole,
    NewsCategory,
    NewsFiling,
    PriceAlert,
    PriceHistory,
    User,
    Watchlist,
    WatchlistItem,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
PRIOR_REVISION = "5065da1bdbf8"
AUTH_REVISION = "8c4f2a91d7e3"
ACTIVE_TOKEN_PREDICATE = "consumed_at IS NULL AND revoked_at IS NULL"
EXISTING_TABLES = (
    "users",
    "companies",
    "price_history",
    "watchlists",
    "watchlist_items",
    "price_alerts",
    "news_filings",
    "ai_conversations",
    "ai_messages",
    "market_indices",
    "index_history",
)
AUTH_TABLES = ("auth_sessions", "auth_refresh_tokens")


def _sqlite_url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _alembic_config(
    monkeypatch: pytest.MonkeyPatch, database_url: str
) -> Config:
    # Use an in-memory Config without alembic.ini's fileConfig logging setup so
    # migrations run against tmp_path do not alter pytest's logging capture.
    config = Config()
    config.set_main_option("script_location", (BACKEND_DIR / "alembic").as_posix())
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    monkeypatch.setattr(settings, "database_url", database_url)
    return config


def _make_user(session: Session, email: str = "auth.user@example.com") -> User:
    user = User(
        email=email,
        full_name="Auth Test User",
        password_hash="test-only-placeholder-not-a-real-hash",
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _make_auth_session(
    user_id: int,
    *,
    now: datetime | None = None,
    **overrides: object,
) -> AuthSession:
    base = now or datetime.now(timezone.utc)
    values: dict[str, object] = {
        "user_id": user_id,
        "expires_at": base + timedelta(hours=1),
        "idle_expires_at": base + timedelta(minutes=30),
    }
    values.update(overrides)
    return AuthSession(**values)


def _token_hash(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _make_refresh_token(
    session_id: uuid.UUID,
    token_hash: str,
    *,
    now: datetime | None = None,
    **overrides: object,
) -> AuthRefreshToken:
    base = now or datetime.now(timezone.utc)
    values: dict[str, object] = {
        "session_id": session_id,
        "token_hash": token_hash,
        "expires_at": base + timedelta(hours=1),
    }
    values.update(overrides)
    return AuthRefreshToken(**values)


def _table_counts(engine: Engine, tables: tuple[str, ...]) -> dict[str, int]:
    with engine.connect() as connection:
        return {
            table: connection.execute(
                text(f'SELECT COUNT(*) FROM "{table}"')
            ).scalar_one()
            for table in tables
        }


def _seed_existing_schema(engine: Engine) -> None:
    """Insert representative rows into every pre-M11-A table."""
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    with Session(engine) as session:
        user = User(
            email="migration.preserve@example.com",
            full_name="Migration Preserve",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
        company = Company(
            symbol="PRESERVE",
            name="Preserve Company",
            exchange=Exchange.NSE,
            sector="Information Technology",
            industry="Software",
            market_cap_cr=Decimal("1000.00"),
            last_price=Decimal("100.00"),
            change_pct=Decimal("1.25"),
            is_simulated=True,
        )
        market_index = MarketIndex(
            symbol="PRESERVEIDX",
            name="Preserve Index",
            exchange=Exchange.NSE,
            last_value=Decimal("1000.00"),
            change_pct=Decimal("0.50"),
            is_simulated=True,
        )
        session.add_all([user, company, market_index])
        session.flush()

        watchlist = Watchlist(user_id=user.id, name="Preserved List")
        conversation = AIConversation(
            user_id=user.id, title="Preserved Conversation"
        )
        session.add_all([watchlist, conversation])
        session.flush()

        session.add_all(
            [
                PriceHistory(
                    company_id=company.id,
                    trade_date=date(2026, 12, 24),
                    open=Decimal("99.00"),
                    high=Decimal("101.00"),
                    low=Decimal("98.00"),
                    close=Decimal("100.00"),
                    volume=1000,
                    is_simulated=True,
                ),
                IndexHistory(
                    index_id=market_index.id,
                    trade_date=date(2026, 12, 24),
                    open=Decimal("990.00"),
                    high=Decimal("1010.00"),
                    low=Decimal("985.00"),
                    close=Decimal("1000.00"),
                    is_simulated=True,
                ),
                WatchlistItem(
                    watchlist_id=watchlist.id,
                    company_id=company.id,
                ),
                PriceAlert(
                    user_id=user.id,
                    company_id=company.id,
                    condition=AlertCondition.ABOVE,
                    target_price=Decimal("120.00"),
                    is_active=True,
                    is_triggered=False,
                ),
                NewsFiling(
                    company_id=company.id,
                    title="Preserved filing",
                    category=NewsCategory.FILING,
                    source="SIMULATED - test",
                    summary="Preserved news/filing row.",
                    published_at=now,
                    is_simulated=True,
                ),
                AIMessage(
                    conversation_id=conversation.id,
                    role=MessageRole.USER,
                    content="Preserved conversation message.",
                ),
            ]
        )
        session.commit()


def _auth_schema_snapshot(engine: Engine) -> dict[str, object]:
    inspector = inspect(engine)
    snapshot: dict[str, object] = {}
    with engine.connect() as connection:
        for table in AUTH_TABLES:
            columns = [
                (column["name"], str(column["type"]), bool(column["nullable"]))
                for column in inspector.get_columns(table)
            ]
            pk = inspector.get_pk_constraint(table)
            foreign_keys = sorted(
                (
                    foreign_key["name"],
                    tuple(foreign_key["constrained_columns"]),
                    foreign_key["referred_table"],
                    tuple(foreign_key["referred_columns"]),
                    (foreign_key.get("options") or {}).get("ondelete"),
                )
                for foreign_key in inspector.get_foreign_keys(table)
            )
            unique_constraints = sorted(
                (unique["name"], tuple(unique["column_names"]))
                for unique in inspector.get_unique_constraints(table)
            )
            indexes = sorted(
                (
                    index["name"],
                    tuple(index["column_names"]),
                    bool(index["unique"]),
                    str(
                        index.get("dialect_options", {}).get(
                            "sqlite_where", ""
                        )
                    ),
                )
                for index in inspector.get_indexes(table)
                if not index["name"].startswith("sqlite_autoindex")
            )
            index_sql = {
                name: sql
                for name, sql in connection.execute(
                    text(
                        "SELECT name, sql FROM sqlite_master "
                        "WHERE type = 'index' AND tbl_name = :table "
                        "AND name NOT LIKE 'sqlite_autoindex%'"
                    ),
                    {"table": table},
                ).all()
            }
            snapshot[table] = {
                "columns": columns,
                "pk": (pk["name"], tuple(pk["constrained_columns"])),
                "foreign_keys": foreign_keys,
                "unique_constraints": unique_constraints,
                "indexes": indexes,
                "index_sql": index_sql,
            }
    return snapshot


def test_fresh_migration_reaches_single_head_with_auth_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = _sqlite_url(tmp_path / "fresh.db")
    config = _alembic_config(monkeypatch, database_url)

    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == [AUTH_REVISION]
    assert script.get_revision(AUTH_REVISION).down_revision == PRIOR_REVISION

    command.upgrade(config, "head")

    engine = create_db_engine(database_url)
    try:
        inspector = inspect(engine)
        assert set(inspector.get_table_names()) == {
            "alembic_version",
            *EXISTING_TABLES,
            *AUTH_TABLES,
        }
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == AUTH_REVISION

        session_columns = {
            column["name"]: column for column in inspector.get_columns("auth_sessions")
        }
        assert list(session_columns) == [
            "id",
            "user_id",
            "created_at",
            "last_refreshed_at",
            "expires_at",
            "idle_expires_at",
            "revoked_at",
            "revocation_reason",
        ]
        assert session_columns["revocation_reason"]["nullable"] is True
        assert "32" in str(session_columns["revocation_reason"]["type"])
        assert session_columns["revoked_at"]["nullable"] is True
        assert session_columns["expires_at"]["nullable"] is False
        assert session_columns["idle_expires_at"]["nullable"] is False

        token_columns = {
            column["name"]: column
            for column in inspector.get_columns("auth_refresh_tokens")
        }
        assert list(token_columns) == [
            "id",
            "session_id",
            "token_hash",
            "created_at",
            "expires_at",
            "consumed_at",
            "revoked_at",
        ]
        assert "64" in str(token_columns["token_hash"]["type"])
        assert token_columns["consumed_at"]["nullable"] is True
        assert token_columns["revoked_at"]["nullable"] is True

        session_indexes = {
            index["name"]: index for index in inspector.get_indexes("auth_sessions")
        }
        assert set(session_indexes) == {
            "ix_auth_sessions_user_id",
            "ix_auth_sessions_expires_at",
            "ix_auth_sessions_idle_expires_at",
        }
        token_indexes = {
            index["name"]: index
            for index in inspector.get_indexes("auth_refresh_tokens")
        }
        assert set(token_indexes) == {
            "ix_auth_refresh_tokens_session_id",
            "ix_auth_refresh_tokens_expires_at",
            "uq_auth_refresh_tokens_active_session",
        }
        assert token_indexes["uq_auth_refresh_tokens_active_session"]["unique"] in (
            1,
            True,
        )

        session_fk = inspector.get_foreign_keys("auth_sessions")[0]
        assert session_fk["name"] == "fk_auth_sessions_user_id_users"
        assert session_fk["referred_table"] == "users"
        assert session_fk["options"].get("ondelete") == "CASCADE"
        token_fk = inspector.get_foreign_keys("auth_refresh_tokens")[0]
        assert token_fk["name"] == (
            "fk_auth_refresh_tokens_session_id_auth_sessions"
        )
        assert token_fk["referred_table"] == "auth_sessions"
        assert token_fk["options"].get("ondelete") == "CASCADE"

        token_uniques = inspector.get_unique_constraints("auth_refresh_tokens")
        assert token_uniques == [
            {
                "name": "uq_auth_refresh_tokens_token_hash",
                "column_names": ["token_hash"],
            }
        ]

        with engine.connect() as connection:
            partial_sql = connection.execute(
                text(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' "
                    "AND name = 'uq_auth_refresh_tokens_active_session'"
                )
            ).scalar_one()
        assert "UNIQUE INDEX" in partial_sql
        assert f"WHERE {ACTIVE_TOKEN_PREDICATE}" in partial_sql
    finally:
        engine.dispose()


def test_upgrade_from_prior_revision_preserves_user_and_related_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = _sqlite_url(tmp_path / "upgrade_from_prior.db")
    config = _alembic_config(monkeypatch, database_url)
    command.upgrade(config, PRIOR_REVISION)

    engine = create_db_engine(database_url)
    try:
        _seed_existing_schema(engine)
        expected_counts = _table_counts(engine, EXISTING_TABLES)
        assert all(count == 1 for count in expected_counts.values())
    finally:
        engine.dispose()

    command.upgrade(config, "head")

    engine = create_db_engine(database_url)
    try:
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            *EXISTING_TABLES,
            *AUTH_TABLES,
        }
        assert _table_counts(engine, EXISTING_TABLES) == expected_counts
        assert _table_counts(engine, AUTH_TABLES) == {
            "auth_sessions": 0,
            "auth_refresh_tokens": 0,
        }

        with Session(engine) as db_session:
            user = db_session.scalar(
                select(User).where(
                    User.email == "migration.preserve@example.com"
                )
            )
            assert user is not None
            assert user.full_name == "Migration Preserve"
            assert [watchlist.name for watchlist in user.watchlists] == [
                "Preserved List"
            ]
            assert user.watchlists[0].items[0].company.symbol == "PRESERVE"
            assert [alert.target_price for alert in user.price_alerts] == [
                Decimal("120.00")
            ]
            assert [conversation.title for conversation in user.ai_conversations] == [
                "Preserved Conversation"
            ]
            assert user.ai_conversations[0].messages[0].content == (
                "Preserved conversation message."
            )
            assert user.auth_sessions == []
    finally:
        engine.dispose()


def test_downgrade_and_reupgrade_preserve_existing_tables_and_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = _sqlite_url(tmp_path / "downgrade_reupgrade.db")
    config = _alembic_config(monkeypatch, database_url)
    command.upgrade(config, PRIOR_REVISION)

    engine = create_db_engine(database_url)
    try:
        _seed_existing_schema(engine)
        expected_counts = _table_counts(engine, EXISTING_TABLES)
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    engine = create_db_engine(database_url)
    try:
        with Session(engine) as db_session:
            user_id = db_session.scalar(
                select(User.id).where(
                    User.email == "migration.preserve@example.com"
                )
            )
            assert user_id is not None
            auth_session = _make_auth_session(user_id)
            db_session.add(auth_session)
            db_session.flush()
            db_session.add(
                _make_refresh_token(auth_session.id, _token_hash("downgrade"))
            )
            db_session.commit()
        assert _table_counts(engine, AUTH_TABLES) == {
            "auth_sessions": 1,
            "auth_refresh_tokens": 1,
        }
    finally:
        engine.dispose()

    command.downgrade(config, PRIOR_REVISION)

    engine = create_db_engine(database_url)
    try:
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            *EXISTING_TABLES,
        }
        assert _table_counts(engine, EXISTING_TABLES) == expected_counts
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == PRIOR_REVISION
            auth_objects = connection.execute(
                text(
                    "SELECT name FROM sqlite_master "
                    "WHERE name LIKE '%auth_sessions%' "
                    "OR name LIKE '%auth_refresh_tokens%'"
                )
            ).scalars().all()
        assert auth_objects == []
    finally:
        engine.dispose()

    command.upgrade(config, "head")

    engine = create_db_engine(database_url)
    try:
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            *EXISTING_TABLES,
            *AUTH_TABLES,
        }
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == AUTH_REVISION
        assert _table_counts(engine, EXISTING_TABLES) == expected_counts
        assert _table_counts(engine, AUTH_TABLES) == {
            "auth_sessions": 0,
            "auth_refresh_tokens": 0,
        }

        with Session(engine) as db_session:
            user_id = db_session.scalar(
                select(User.id).where(
                    User.email == "migration.preserve@example.com"
                )
            )
            assert user_id is not None
            auth_session = _make_auth_session(user_id)
            db_session.add(auth_session)
            db_session.flush()
            db_session.add(
                _make_refresh_token(auth_session.id, _token_hash("reupgrade"))
            )
            db_session.commit()
        assert _table_counts(engine, AUTH_TABLES) == {
            "auth_sessions": 1,
            "auth_refresh_tokens": 1,
        }
    finally:
        engine.dispose()


def test_auth_session_and_refresh_token_persistence_and_relationships(
    db_session: Session,
) -> None:
    user = _make_user(db_session)
    expires_at = datetime(2026, 12, 25, 13, 0, tzinfo=timezone.utc)
    idle_expires_at = datetime(2026, 12, 25, 12, 30, tzinfo=timezone.utc)
    before = datetime.now(timezone.utc)
    auth_session = AuthSession(
        user_id=user.id,
        expires_at=expires_at,
        idle_expires_at=idle_expires_at,
    )
    db_session.add(auth_session)
    db_session.commit()
    db_session.refresh(auth_session)
    after = datetime.now(timezone.utc)

    assert isinstance(auth_session.id, uuid.UUID)
    assert auth_session.id.version == 4
    assert auth_session.created_at.tzinfo is timezone.utc
    assert auth_session.last_refreshed_at.tzinfo is timezone.utc
    assert before <= auth_session.created_at <= after
    assert before <= auth_session.last_refreshed_at <= after
    assert auth_session.revoked_at is None
    assert auth_session.revocation_reason is None

    digest = _token_hash("persisted-token")
    assert len(digest) == 64
    token_before = datetime.now(timezone.utc)
    token = AuthRefreshToken(
        session_id=auth_session.id,
        token_hash=digest,
        expires_at=datetime(2026, 12, 25, 14, 0, tzinfo=timezone.utc),
    )
    db_session.add(token)
    db_session.commit()
    db_session.refresh(token)
    token_after = datetime.now(timezone.utc)

    assert isinstance(token.id, int)
    assert token.created_at.tzinfo is timezone.utc
    assert token_before <= token.created_at <= token_after
    assert token.consumed_at is None
    assert token.revoked_at is None

    session_id = auth_session.id
    token_id = token.id
    user_id = user.id
    db_session.expire_all()

    saved_session = db_session.get(AuthSession, session_id)
    saved_token = db_session.get(AuthRefreshToken, token_id)
    saved_user = db_session.get(User, user_id)
    assert saved_session is not None
    assert saved_token is not None
    assert saved_user is not None
    assert saved_session.user_id == user_id
    assert saved_session.user.id == user_id
    assert [item.id for item in saved_session.refresh_tokens] == [token_id]
    assert saved_token.session.id == session_id
    assert [item.id for item in saved_user.auth_sessions] == [session_id]
    assert saved_session.expires_at == expires_at
    assert saved_session.idle_expires_at == idle_expires_at
    assert saved_token.token_hash == digest
    assert saved_token.expires_at == datetime(
        2026, 12, 25, 14, 0, tzinfo=timezone.utc
    )

    assert set(AuthSession.__table__.columns.keys()) == {
        "id",
        "user_id",
        "created_at",
        "last_refreshed_at",
        "expires_at",
        "idle_expires_at",
        "revoked_at",
        "revocation_reason",
    }
    assert set(AuthRefreshToken.__table__.columns.keys()) == {
        "id",
        "session_id",
        "token_hash",
        "created_at",
        "expires_at",
        "consumed_at",
        "revoked_at",
    }
    assert AuthSession.__table__.columns["revocation_reason"].type.length == 32
    assert AuthRefreshToken.__table__.columns["token_hash"].type.length == 64


def test_multiple_sessions_can_belong_to_one_user(db_session: Session) -> None:
    user = _make_user(db_session)
    now = datetime.now(timezone.utc)
    sessions = [
        _make_auth_session(user.id, now=now, expires_at=now + timedelta(hours=index))
        for index in range(1, 4)
    ]
    db_session.add_all(sessions)
    db_session.commit()
    session_ids = {auth_session.id for auth_session in sessions}
    assert len(session_ids) == 3

    db_session.expire_all()
    saved_user = db_session.get(User, user.id)
    assert saved_user is not None
    assert {item.id for item in saved_user.auth_sessions} == session_ids
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(AuthSession)
            .where(AuthSession.user_id == user.id)
        )
        == 3
    )


def test_duplicate_refresh_token_hash_is_rejected(db_session: Session) -> None:
    user = _make_user(db_session)
    first_session = _make_auth_session(user.id)
    second_session = _make_auth_session(user.id)
    db_session.add_all([first_session, second_session])
    db_session.flush()

    digest = _token_hash("duplicate-digest")
    db_session.add(_make_refresh_token(first_session.id, digest))
    db_session.commit()

    db_session.add(_make_refresh_token(second_session.id, digest))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert (
        db_session.scalar(select(func.count()).select_from(AuthRefreshToken))
        == 1
    )


def test_invalid_user_and_session_foreign_keys_are_rejected(
    db_session: Session,
) -> None:
    assert db_session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1

    db_session.add(_make_auth_session(999_999))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(AuthSession)) == 0

    user = _make_user(db_session)
    valid_session = _make_auth_session(user.id)
    db_session.add(valid_session)
    db_session.commit()

    db_session.add(
        _make_refresh_token(uuid.uuid4(), _token_hash("unknown-session"))
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.scalar(select(func.count()).select_from(AuthSession)) == 1
    assert (
        db_session.scalar(select(func.count()).select_from(AuthRefreshToken))
        == 0
    )


def test_deleting_user_cascades_sessions_and_refresh_tokens(
    db_session: Session,
) -> None:
    first_user = _make_user(db_session, email="first.auth@example.com")
    second_user = _make_user(db_session, email="second.auth@example.com")
    first_sessions = [
        _make_auth_session(first_user.id),
        _make_auth_session(first_user.id),
    ]
    second_session = _make_auth_session(second_user.id)
    db_session.add_all([*first_sessions, second_session])
    db_session.flush()

    first_session_ids = [auth_session.id for auth_session in first_sessions]
    second_session_id = second_session.id
    tokens = [
        _make_refresh_token(first_sessions[0].id, _token_hash("user1-active")),
        _make_refresh_token(
            first_sessions[1].id,
            _token_hash("user1-revoked"),
            revoked_at=datetime.now(timezone.utc),
        ),
        _make_refresh_token(second_session.id, _token_hash("user2-active")),
    ]
    db_session.add_all(tokens)
    db_session.commit()
    first_user_id = first_user.id
    second_user_id = second_user.id

    db_session.execute(delete(User).where(User.id == first_user_id))
    db_session.commit()
    db_session.expire_all()

    assert db_session.get(User, first_user_id) is None
    assert db_session.get(User, second_user_id) is not None
    assert all(
        db_session.get(AuthSession, session_id) is None
        for session_id in first_session_ids
    )
    assert db_session.get(AuthSession, second_session_id) is not None
    assert (
        db_session.scalar(select(func.count()).select_from(AuthRefreshToken))
        == 1
    )
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(AuthRefreshToken)
            .where(AuthRefreshToken.session_id == second_session_id)
        )
        == 1
    )


def test_deleting_session_cascades_refresh_tokens(db_session: Session) -> None:
    user = _make_user(db_session)
    auth_session = _make_auth_session(user.id)
    db_session.add(auth_session)
    db_session.flush()

    active_token = _make_refresh_token(
        auth_session.id, _token_hash("session-active")
    )
    historical_token = _make_refresh_token(
        auth_session.id,
        _token_hash("session-consumed"),
        consumed_at=datetime.now(timezone.utc),
    )
    db_session.add_all([active_token, historical_token])
    db_session.commit()
    session_id = auth_session.id
    user_id = user.id
    db_session.expire_all()

    db_session.execute(delete(AuthSession).where(AuthSession.id == session_id))
    db_session.commit()
    db_session.expire_all()

    assert db_session.get(AuthSession, session_id) is None
    assert db_session.get(User, user_id) is not None
    assert (
        db_session.scalar(select(func.count()).select_from(AuthRefreshToken))
        == 0
    )


def test_only_one_active_refresh_token_is_allowed_per_session(
    db_session: Session,
) -> None:
    user = _make_user(db_session)
    auth_session = _make_auth_session(user.id)
    db_session.add(auth_session)
    db_session.flush()

    db_session.add(
        _make_refresh_token(auth_session.id, _token_hash("active-one"))
    )
    db_session.commit()

    db_session.add(
        _make_refresh_token(auth_session.id, _token_hash("active-two"))
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    active_count = db_session.scalar(
        select(func.count())
        .select_from(AuthRefreshToken)
        .where(
            AuthRefreshToken.session_id == auth_session.id,
            AuthRefreshToken.consumed_at.is_(None),
            AuthRefreshToken.revoked_at.is_(None),
        )
    )
    assert active_count == 1


def test_historical_consumed_and_revoked_tokens_are_allowed(
    db_session: Session,
) -> None:
    user = _make_user(db_session)
    auth_session = _make_auth_session(user.id)
    db_session.add(auth_session)
    db_session.flush()

    now = datetime.now(timezone.utc)
    active_token = _make_refresh_token(
        auth_session.id, _token_hash("current-active")
    )
    db_session.add(active_token)
    db_session.commit()
    active_token_id = active_token.id

    db_session.add_all(
        [
            _make_refresh_token(
                auth_session.id,
                _token_hash("consumed-one"),
                consumed_at=now,
            ),
            _make_refresh_token(
                auth_session.id,
                _token_hash("consumed-two"),
                consumed_at=now + timedelta(seconds=1),
            ),
            _make_refresh_token(
                auth_session.id,
                _token_hash("revoked-one"),
                revoked_at=now,
            ),
            _make_refresh_token(
                auth_session.id,
                _token_hash("revoked-two"),
                revoked_at=now + timedelta(seconds=1),
            ),
            _make_refresh_token(
                auth_session.id,
                _token_hash("consumed-and-revoked"),
                consumed_at=now,
                revoked_at=now + timedelta(seconds=1),
            ),
        ]
    )
    db_session.commit()
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(AuthRefreshToken)
            .where(AuthRefreshToken.session_id == auth_session.id)
        )
        == 6
    )

    active_tokens = db_session.scalars(
        select(AuthRefreshToken).where(
            AuthRefreshToken.session_id == auth_session.id,
            AuthRefreshToken.consumed_at.is_(None),
            AuthRefreshToken.revoked_at.is_(None),
        )
    ).all()
    assert [token.id for token in active_tokens] == [active_token_id]

    saved_active = db_session.get(AuthRefreshToken, active_token_id)
    assert saved_active is not None
    saved_active.consumed_at = now
    db_session.commit()

    replacement = _make_refresh_token(
        auth_session.id, _token_hash("replacement-active")
    )
    db_session.add(replacement)
    db_session.commit()

    active_count = db_session.scalar(
        select(func.count())
        .select_from(AuthRefreshToken)
        .where(
            AuthRefreshToken.session_id == auth_session.id,
            AuthRefreshToken.consumed_at.is_(None),
            AuthRefreshToken.revoked_at.is_(None),
        )
    )
    assert active_count == 1
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(AuthRefreshToken)
            .where(AuthRefreshToken.session_id == auth_session.id)
        )
        == 7
    )


def test_multiple_sessions_can_each_have_an_active_token(
    db_session: Session,
) -> None:
    user = _make_user(db_session)
    sessions = [_make_auth_session(user.id) for _ in range(3)]
    db_session.add_all(sessions)
    db_session.flush()

    for index, auth_session in enumerate(sessions):
        db_session.add(
            _make_refresh_token(
                auth_session.id, _token_hash(f"session-active-{index}")
            )
        )
    db_session.commit()

    assert (
        db_session.scalar(select(func.count()).select_from(AuthRefreshToken))
        == 3
    )
    rows = db_session.execute(
        select(AuthRefreshToken.session_id, func.count())
        .group_by(AuthRefreshToken.session_id)
        .order_by(AuthRefreshToken.session_id)
    ).all()
    assert len(rows) == 3
    assert all(count == 1 for _session_id, count in rows)


def test_auth_timestamps_round_trip_as_utc(db_session: Session) -> None:
    user = _make_user(db_session)
    ist = timezone(timedelta(hours=5, minutes=30))
    created_ist = datetime(2026, 12, 25, 17, 30, tzinfo=ist)
    last_refreshed_ist = datetime(2026, 12, 25, 17, 45, tzinfo=ist)
    expires_ist = datetime(2026, 12, 26, 17, 30, tzinfo=ist)
    idle_expires_ist = datetime(2026, 12, 25, 18, 15, tzinfo=ist)
    revoked_ist = datetime(2026, 12, 25, 18, 0, tzinfo=ist)

    auth_session = AuthSession(
        user_id=user.id,
        created_at=created_ist,
        last_refreshed_at=last_refreshed_ist,
        expires_at=expires_ist,
        idle_expires_at=idle_expires_ist,
        revoked_at=revoked_ist,
        revocation_reason="logout",
    )
    db_session.add(auth_session)
    db_session.flush()

    token_created_ist = datetime(2026, 12, 25, 17, 31, tzinfo=ist)
    token_expires_ist = datetime(2026, 12, 26, 17, 31, tzinfo=ist)
    consumed_ist = datetime(2026, 12, 25, 17, 40, tzinfo=ist)
    token_revoked_ist = datetime(2026, 12, 25, 17, 50, tzinfo=ist)
    token = AuthRefreshToken(
        session_id=auth_session.id,
        token_hash=_token_hash("utc-round-trip"),
        created_at=token_created_ist,
        expires_at=token_expires_ist,
        consumed_at=consumed_ist,
        revoked_at=token_revoked_ist,
    )
    db_session.add(token)
    db_session.commit()
    session_id = auth_session.id
    token_id = token.id
    db_session.expire_all()

    saved_session = db_session.get(AuthSession, session_id)
    saved_token = db_session.get(AuthRefreshToken, token_id)
    assert saved_session is not None and saved_token is not None
    assert saved_session.created_at == datetime(
        2026, 12, 25, 12, 0, tzinfo=timezone.utc
    )
    assert saved_session.last_refreshed_at == datetime(
        2026, 12, 25, 12, 15, tzinfo=timezone.utc
    )
    assert saved_session.expires_at == datetime(
        2026, 12, 26, 12, 0, tzinfo=timezone.utc
    )
    assert saved_session.idle_expires_at == datetime(
        2026, 12, 25, 12, 45, tzinfo=timezone.utc
    )
    assert saved_session.revoked_at == datetime(
        2026, 12, 25, 12, 30, tzinfo=timezone.utc
    )
    assert saved_token.created_at == datetime(
        2026, 12, 25, 12, 1, tzinfo=timezone.utc
    )
    assert saved_token.expires_at == datetime(
        2026, 12, 26, 12, 1, tzinfo=timezone.utc
    )
    assert saved_token.consumed_at == datetime(
        2026, 12, 25, 12, 10, tzinfo=timezone.utc
    )
    assert saved_token.revoked_at == datetime(
        2026, 12, 25, 12, 20, tzinfo=timezone.utc
    )
    for value in (
        saved_session.created_at,
        saved_session.last_refreshed_at,
        saved_session.expires_at,
        saved_session.idle_expires_at,
        saved_session.revoked_at,
        saved_token.created_at,
        saved_token.expires_at,
        saved_token.consumed_at,
        saved_token.revoked_at,
    ):
        assert value.tzinfo is timezone.utc

    raw_values = db_session.execute(
        text(
            "SELECT created_at, last_refreshed_at, revoked_at FROM auth_sessions "
            "WHERE user_id = :user_id"
        ),
        {"user_id": user.id},
    ).one()
    for raw_value in raw_values:
        assert isinstance(raw_value, str)
        assert "+" not in raw_value
        assert not raw_value.endswith("Z")

    before = datetime.now(timezone.utc)
    default_session = _make_auth_session(user.id)
    db_session.add(default_session)
    db_session.commit()
    db_session.refresh(default_session)
    after = datetime.now(timezone.utc)
    assert default_session.created_at.tzinfo is timezone.utc
    assert default_session.last_refreshed_at.tzinfo is timezone.utc
    assert before <= default_session.created_at <= after
    assert before <= default_session.last_refreshed_at <= after

    token_before = datetime.now(timezone.utc)
    default_token = _make_refresh_token(
        default_session.id, _token_hash("utc-default-token")
    )
    db_session.add(default_token)
    db_session.commit()
    db_session.refresh(default_token)
    token_after = datetime.now(timezone.utc)
    assert default_token.created_at.tzinfo is timezone.utc
    assert token_before <= default_token.created_at <= token_after


def test_orm_and_migration_auth_schemas_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    orm_url = _sqlite_url(tmp_path / "orm_schema.db")
    migration_url = _sqlite_url(tmp_path / "migration_schema.db")

    orm_engine = create_db_engine(orm_url)
    try:
        Base.metadata.create_all(orm_engine)
        orm_snapshot = _auth_schema_snapshot(orm_engine)
    finally:
        orm_engine.dispose()

    config = _alembic_config(monkeypatch, migration_url)
    command.upgrade(config, "head")
    migration_engine = create_db_engine(migration_url)
    try:
        migration_snapshot = _auth_schema_snapshot(migration_engine)
    finally:
        migration_engine.dispose()

    assert orm_snapshot == migration_snapshot
    assert set(orm_snapshot) == set(AUTH_TABLES)

    session_schema = orm_snapshot["auth_sessions"]
    token_schema = orm_snapshot["auth_refresh_tokens"]
    assert session_schema["pk"] == ("pk_auth_sessions", ("id",))
    assert token_schema["pk"] == ("pk_auth_refresh_tokens", ("id",))
    assert session_schema["foreign_keys"] == [
        (
            "fk_auth_sessions_user_id_users",
            ("user_id",),
            "users",
            ("id",),
            "CASCADE",
        )
    ]
    assert token_schema["foreign_keys"] == [
        (
            "fk_auth_refresh_tokens_session_id_auth_sessions",
            ("session_id",),
            "auth_sessions",
            ("id",),
            "CASCADE",
        )
    ]
    assert session_schema["unique_constraints"] == []
    assert token_schema["unique_constraints"] == [
        ("uq_auth_refresh_tokens_token_hash", ("token_hash",))
    ]
    assert session_schema["indexes"] == [
        ("ix_auth_sessions_expires_at", ("expires_at",), False, ""),
        (
            "ix_auth_sessions_idle_expires_at",
            ("idle_expires_at",),
            False,
            "",
        ),
        ("ix_auth_sessions_user_id", ("user_id",), False, ""),
    ]
    assert token_schema["indexes"] == [
        ("ix_auth_refresh_tokens_expires_at", ("expires_at",), False, ""),
        ("ix_auth_refresh_tokens_session_id", ("session_id",), False, ""),
        (
            "uq_auth_refresh_tokens_active_session",
            ("session_id",),
            True,
            ACTIVE_TOKEN_PREDICATE,
        ),
    ]
    assert token_schema["index_sql"][
        "uq_auth_refresh_tokens_active_session"
    ] == (
        "CREATE UNIQUE INDEX uq_auth_refresh_tokens_active_session "
        "ON auth_refresh_tokens (session_id) "
        f"WHERE {ACTIVE_TOKEN_PREDICATE}"
    )

    index_names = [
        index.name for index in Base.metadata.tables["auth_sessions"].indexes
    ]
    assert len(index_names) == len(set(index_names))
    index_names = [
        index.name
        for index in Base.metadata.tables["auth_refresh_tokens"].indexes
    ]
    assert len(index_names) == len(set(index_names))

    partial_index = next(
        index
        for index in Base.metadata.tables["auth_refresh_tokens"].indexes
        if index.name == "uq_auth_refresh_tokens_active_session"
    )
    assert partial_index.unique is True
    assert str(partial_index.dialect_options["sqlite"]["where"]) == (
        ACTIVE_TOKEN_PREDICATE
    )
    assert str(partial_index.dialect_options["postgresql"]["where"]) == (
        ACTIVE_TOKEN_PREDICATE
    )
