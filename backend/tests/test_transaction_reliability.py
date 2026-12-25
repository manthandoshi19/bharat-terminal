from __future__ import annotations

from decimal import Decimal
import secrets
import sqlite3
from unittest.mock import patch

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.rate_limit import reset_auth_rate_limit
from app.services.session_service import create_authenticated_session
from app.core.security import create_access_token, needs_rehash
from app.main import create_app
from app.db import session as session_module
from app.db.session import get_db
from app.db.transaction import session_transaction
from app.models.ai_conversation import AIConversation, AIMessage
from app.models.company import Company
from app.models.enums import AlertCondition, Exchange
from app.models.price_alert import PriceAlert
from app.models.user import User
from app.models.watchlist import Watchlist, WatchlistItem
from app.services import alert_service, watchlist_service
from app.services.alert_service import (
    InvalidAlertError,
    create_user_alert,
    delete_user_alert,
    update_user_alert,
)
from app.services.assistant_service import (
    chat_with_assistant,
    create_user_conversation,
)
from app.services.gemini_service import GeminiUnavailableError
from app.services.watchlist_service import (
    add_company_to_watchlist,
    create_user_watchlist,
    delete_user_watchlist,
    rename_user_watchlist,
)


def _raise_commit_failure() -> None:
    raise SQLAlchemyError("simulated commit failure")


class _FakeGemini:
    def __init__(
        self,
        *,
        reply: str = "Simulated grounded reply.",
        error: Exception | None = None,
    ) -> None:
        self.reply = reply
        self.error = error
        self.model = "gemini-2.5-flash"

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        if self.error is not None:
            raise self.error
        return self.reply


class _ResponseFailingGemini:
    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        return "Reply that cannot be serialized."

    @property
    def model(self) -> str:
        raise RuntimeError("simulated response metadata failure")


def _make_user(db_engine: Engine, *, email: str = "tx@example.com") -> int:
    with Session(db_engine) as session:
        user = User(
            email=email,
            full_name="Transaction Tester",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
        session.add(user)
        session.commit()
        return user.id


def _make_company(db_engine: Engine) -> int:
    with Session(db_engine) as session:
        company = Company(
            symbol="TCS",
            name="Tata Consultancy Services",
            exchange=Exchange.NSE,
            sector="Information Technology",
            industry="IT Services",
            market_cap_cr=Decimal("1285000.00"),
            pe_ratio=Decimal("28.40"),
            pb_ratio=Decimal("13.80"),
            roe_pct=Decimal("50.20"),
            dividend_yield_pct=Decimal("1.60"),
            last_price=Decimal("4125.00"),
            change_pct=Decimal("0.50"),
            week_52_high=Decimal("4537.50"),
            week_52_low=Decimal("3712.50"),
            is_simulated=True,
        )
        session.add(company)
        session.commit()
        return company.id


def _make_watchlist(
    db_engine: Engine,
    *,
    user_id: int,
    name: str = "Core",
) -> int:
    with Session(db_engine) as session:
        watchlist = Watchlist(user_id=user_id, name=name)
        session.add(watchlist)
        session.commit()
        return watchlist.id


def _count(db_engine: Engine, model: type) -> int:
    with Session(db_engine) as session:
        return int(session.scalar(select(func.count(model.id))) or 0)


def test_session_transaction_commits_and_rolls_back(db_engine: Engine) -> None:
    with Session(db_engine) as session:
        with pytest.raises(RuntimeError):
            with session_transaction(session):
                session.add(
                    User(
                        email="rolled.back@example.com",
                        full_name="Rolled Back",
                        password_hash="test-only-placeholder-not-a-real-hash",
                    )
                )
                session.flush()
                raise RuntimeError("simulated failure")

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(User.id))) == 0

        with session_transaction(session):
            session.add(
                User(
                    email="committed@example.com",
                    full_name="Committed",
                    password_hash="test-only-placeholder-not-a-real-hash",
                )
            )

        with Session(db_engine) as check:
            assert check.scalar(select(func.count(User.id))) == 1


def test_session_transaction_rolls_back_failed_commit_and_session_remains_usable(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Session(db_engine) as session:
        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)

        with pytest.raises(SQLAlchemyError):
            with session_transaction(session):
                session.add(
                    User(
                        email="commit.fail@example.com",
                        full_name="Commit Failure",
                        password_hash="test-only-placeholder-not-a-real-hash",
                    )
                )
                session.flush()

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(User.id))) == 0

        monkeypatch.setattr(session, "commit", real_commit)
        with session_transaction(session):
            session.add(
                User(
                    email="after.rollback@example.com",
                    full_name="After Rollback",
                    password_hash="test-only-placeholder-not-a-real-hash",
                )
            )

        with Session(db_engine) as check:
            assert check.scalar(select(func.count(User.id))) == 1


def test_get_db_rolls_back_pending_changes_on_exception(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = sessionmaker(
        bind=db_engine,
        autoflush=False,
        expire_on_commit=False,
    )
    monkeypatch.setattr(session_module, "SessionLocal", factory)

    generator = get_db()
    session = next(generator)
    session.add(
        User(
            email="request.fail@example.com",
            full_name="Request Failure",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
    )
    session.flush()

    with pytest.raises(RuntimeError):
        generator.throw(RuntimeError("simulated request failure"))

    with Session(db_engine) as check:
        assert check.scalar(select(func.count(User.id))) == 0


def test_watchlist_add_rolls_back_when_quote_lookup_fails(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _make_user(db_engine)
    company_id = _make_company(db_engine)
    watchlist_id = _make_watchlist(db_engine, user_id=user_id)
    original_fetch = watchlist_service.fetch_recent_closes

    def failing_fetch(*args: object, **kwargs: object) -> object:
        raise SQLAlchemyError("simulated quote lookup failure")

    with Session(db_engine) as session:
        monkeypatch.setattr(
            watchlist_service, "fetch_recent_closes", failing_fetch
        )
        with pytest.raises(SQLAlchemyError):
            add_company_to_watchlist(
                session,
                user_id=user_id,
                watchlist_id=watchlist_id,
                company_id=company_id,
            )

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(WatchlistItem.id))) == 0

        monkeypatch.setattr(
            watchlist_service, "fetch_recent_closes", original_fetch
        )
        added = add_company_to_watchlist(
            session,
            user_id=user_id,
            watchlist_id=watchlist_id,
            company_id=company_id,
        )

    assert added.symbol == "TCS"
    assert _count(db_engine, WatchlistItem) == 1


def test_watchlist_create_rename_and_delete_roll_back_commit_failures(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _make_user(db_engine)

    with Session(db_engine) as session:
        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)

        with pytest.raises(SQLAlchemyError):
            create_user_watchlist(session, user_id=user_id, name="Core")

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(Watchlist.id))) == 0

        monkeypatch.setattr(session, "commit", real_commit)
        created = create_user_watchlist(session, user_id=user_id, name="Core")
        watchlist_id = created.id

        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)
        with pytest.raises(SQLAlchemyError):
            rename_user_watchlist(
                session,
                user_id=user_id,
                watchlist_id=watchlist_id,
                name="Renamed",
            )
        assert not session.in_transaction()
        monkeypatch.setattr(session, "commit", real_commit)

        with Session(db_engine) as check:
            persisted = check.get(Watchlist, watchlist_id)
            assert persisted is not None
            assert persisted.name == "Core"

        renamed = rename_user_watchlist(
            session,
            user_id=user_id,
            watchlist_id=watchlist_id,
            name="Renamed",
        )
        assert renamed.name == "Renamed"

        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)
        with pytest.raises(SQLAlchemyError):
            delete_user_watchlist(
                session,
                user_id=user_id,
                watchlist_id=watchlist_id,
            )
        assert not session.in_transaction()
        monkeypatch.setattr(session, "commit", real_commit)

        with Session(db_engine) as check:
            assert check.get(Watchlist, watchlist_id) is not None

        delete_user_watchlist(session, user_id=user_id, watchlist_id=watchlist_id)

    assert _count(db_engine, Watchlist) == 0


def test_alert_create_rolls_back_when_quote_lookup_fails(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _make_user(db_engine)
    company_id = _make_company(db_engine)
    original_fetch = alert_service.fetch_recent_closes

    def failing_fetch(*args: object, **kwargs: object) -> object:
        raise SQLAlchemyError("simulated quote lookup failure")

    with Session(db_engine) as session:
        monkeypatch.setattr(alert_service, "fetch_recent_closes", failing_fetch)
        with pytest.raises(SQLAlchemyError):
            create_user_alert(
                session,
                user_id=user_id,
                company_id=company_id,
                condition=AlertCondition.ABOVE,
                target_price=Decimal("4500.00"),
            )

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(PriceAlert.id))) == 0

        monkeypatch.setattr(
            alert_service, "fetch_recent_closes", original_fetch
        )
        created = create_user_alert(
            session,
            user_id=user_id,
            company_id=company_id,
            condition=AlertCondition.ABOVE,
            target_price=Decimal("4500.00"),
        )

    assert created.symbol == "TCS"
    assert _count(db_engine, PriceAlert) == 1


def test_alert_update_validates_before_mutating(db_engine: Engine) -> None:
    user_id = _make_user(db_engine)
    company_id = _make_company(db_engine)
    with Session(db_engine) as setup:
        alert = create_user_alert(
            setup,
            user_id=user_id,
            company_id=company_id,
            condition=AlertCondition.ABOVE,
            target_price=Decimal("4500.00"),
        )
        alert_id = alert.id

    with Session(db_engine) as session:
        loaded = session.get(PriceAlert, alert_id)
        assert loaded is not None
        with pytest.raises(InvalidAlertError):
            update_user_alert(
                session,
                user_id=user_id,
                alert_id=alert_id,
                updates={
                    "target_price": Decimal("5000.00"),
                    "condition": "NOT_A_CONDITION",
                },
            )

        assert not session.dirty
        assert loaded.target_price == Decimal("4500.00")
        assert loaded.condition == AlertCondition.ABOVE

    with Session(db_engine) as check:
        persisted = check.get(PriceAlert, alert_id)
        assert persisted is not None
        assert persisted.target_price == Decimal("4500.00")
        assert persisted.condition == AlertCondition.ABOVE


def test_alert_update_and_delete_roll_back_commit_failures(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _make_user(db_engine)
    company_id = _make_company(db_engine)
    with Session(db_engine) as setup:
        alert = create_user_alert(
            setup,
            user_id=user_id,
            company_id=company_id,
            condition=AlertCondition.ABOVE,
            target_price=Decimal("4500.00"),
        )
        alert_id = alert.id

    with Session(db_engine) as session:
        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)
        with pytest.raises(SQLAlchemyError):
            update_user_alert(
                session,
                user_id=user_id,
                alert_id=alert_id,
                updates={
                    "target_price": Decimal("5000.00"),
                    "is_active": False,
                },
            )

        assert not session.in_transaction()
        with Session(db_engine) as check:
            persisted = check.get(PriceAlert, alert_id)
            assert persisted is not None
            assert persisted.target_price == Decimal("4500.00")
            assert persisted.is_active is True

        monkeypatch.setattr(session, "commit", real_commit)
        updated = update_user_alert(
            session,
            user_id=user_id,
            alert_id=alert_id,
            updates={
                "target_price": Decimal("5000.00"),
                "is_active": False,
            },
        )
        assert updated.target_price == Decimal("5000.00")
        assert updated.is_active is False

        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)
        with pytest.raises(SQLAlchemyError):
            delete_user_alert(session, user_id=user_id, alert_id=alert_id)
        assert not session.in_transaction()
        monkeypatch.setattr(session, "commit", real_commit)

        with Session(db_engine) as check:
            assert check.get(PriceAlert, alert_id) is not None

        delete_user_alert(session, user_id=user_id, alert_id=alert_id)

    assert _count(db_engine, PriceAlert) == 0


def test_chat_generation_failure_persists_nothing_for_existing_conversation(
    db_engine: Engine,
) -> None:
    user_id = _make_user(db_engine)
    with Session(db_engine) as setup:
        conversation = create_user_conversation(
            setup,
            user_id=user_id,
            title="Existing Research",
        )
        conversation_id = conversation.id

    with Session(db_engine) as session:
        with pytest.raises(GeminiUnavailableError):
            chat_with_assistant(
                session,
                user_id=user_id,
                message="Analyse TCS",
                conversation_id=conversation_id,
                gemini=_FakeGemini(error=GeminiUnavailableError("provider down")),
            )

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(AIConversation.id))) == 1
            assert check.scalar(select(func.count(AIMessage.id))) == 0

        result = chat_with_assistant(
            session,
            user_id=user_id,
            message="Analyse TCS",
            conversation_id=conversation_id,
            gemini=_FakeGemini(reply="Recovered reply."),
        )

    assert result.conversation_id == conversation_id
    assert result.assistant_message.content == "Recovered reply."
    assert _count(db_engine, AIConversation) == 1
    assert _count(db_engine, AIMessage) == 2


def test_chat_persistence_failure_rolls_back_partial_state_and_session_remains_usable(
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _make_user(db_engine)

    with Session(db_engine) as session:
        real_commit = session.commit
        monkeypatch.setattr(session, "commit", _raise_commit_failure)
        with pytest.raises(SQLAlchemyError):
            chat_with_assistant(
                session,
                user_id=user_id,
                message="Create thread and messages",
                conversation_id=None,
                gemini=_FakeGemini(),
            )

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(AIConversation.id))) == 0
            assert check.scalar(select(func.count(AIMessage.id))) == 0

        monkeypatch.setattr(session, "commit", real_commit)
        result = chat_with_assistant(
            session,
            user_id=user_id,
            message="Create thread and messages",
            conversation_id=None,
            gemini=_FakeGemini(),
        )

    assert result.conversation_id >= 1
    assert _count(db_engine, AIConversation) == 1
    assert _count(db_engine, AIMessage) == 2


def test_chat_unexpected_persistence_exception_rolls_back_partial_state(
    db_engine: Engine,
) -> None:
    user_id = _make_user(db_engine)

    with Session(db_engine) as session:
        with pytest.raises(RuntimeError):
            chat_with_assistant(
                session,
                user_id=user_id,
                message="Trigger response failure",
                conversation_id=None,
                gemini=_ResponseFailingGemini(),
            )

        assert not session.in_transaction()
        with Session(db_engine) as check:
            assert check.scalar(select(func.count(AIConversation.id))) == 0
            assert check.scalar(select(func.count(AIMessage.id))) == 0

        result = chat_with_assistant(
            session,
            user_id=user_id,
            message="Retry after failure",
            conversation_id=None,
            gemini=_FakeGemini(),
        )

    assert result.conversation_id >= 1
    assert _count(db_engine, AIConversation) == 1
    assert _count(db_engine, AIMessage) == 2


@pytest.fixture
def write_client(db_session):
    # Deliberately reuse the session without request teardown masking missing
    # service rollbacks. Independent sessions below verify committed state.
    app = create_app(settings)
    app.dependency_overrides[get_db] = lambda: db_session
    reset_auth_rate_limit()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_auth_rate_limit()


def _failed_write(marker):
    return OperationalError(
        "INSERT INTO private_table VALUES (?) " + marker,
        {"private_parameter": marker},
        sqlite3.OperationalError("postgresql://user:" + marker + "@example.org/db"),
    )


def _assert_storage_failure(response, caplog, marker, status=500):
    assert response.status_code == status
    expected = "Storage temporarily unavailable." if status == 503 else "Internal storage error."
    assert response.json() == {"detail": expected}
    assert "Storage failure operation=" in caplog.text
    for sensitive in (marker, "private_table", "private_parameter", "postgresql://"):
        assert sensitive not in response.text
        assert sensitive not in caplog.text
    assert all(record.exc_info is None for record in caplog.records
               if record.name == "app.api.storage")


@pytest.mark.parametrize("stage", ["flush", "commit", "unrelated_integrity"])
def test_registration_failed_write_and_retry(
    stage, write_client, db_session, db_engine, caplog
):
    marker = secrets.token_hex(16)
    payload = {"email": "new@example.org", "full_name": "New User", "password": marker}
    error = _failed_write(marker)
    if stage == "unrelated_integrity":
        error = IntegrityError(marker, (marker,), sqlite3.IntegrityError("NOT NULL constraint failed: users.full_name"))
    method = "flush" if stage == "flush" else "commit"
    with patch.object(db_session, method, side_effect=error):
        response = write_client.post("/api/auth/register", json=payload)
    _assert_storage_failure(response, caplog, marker)
    assert not db_session.in_transaction()
    assert _count(db_engine, User) == 0
    assert write_client.post("/api/auth/register", json=payload).status_code == 201
    assert _count(db_engine, User) == 1


def test_registration_unique_constraint_race(write_client, db_session, db_engine):
    _make_user(db_engine)
    # Simulate another registration winning after the initial existence check.
    with patch.object(db_session, "scalar", return_value=None):
        response = write_client.post("/api/auth/register", json={
            "email": "tx@example.com", "full_name": "Concurrent", "password": secrets.token_hex(16),
        })
    assert response.status_code == 409
    assert not db_session.in_transaction()
    assert _count(db_engine, User) == 1


def test_rehash_commit_failure_and_retry(write_client, db_session, db_engine, caplog):
    marker = secrets.token_hex(16)
    old = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(marker)
    assert needs_rehash(old)
    payload = {"email": "legacy@example.org", "password": marker}
    with Session(db_engine) as seed:
        seed.add(User(email=payload["email"], full_name="Legacy", password_hash=old))
        seed.commit()

    def fail_after_flush():
        db_session.flush()
        raise _failed_write(marker)

    with patch.object(db_session, "commit", fail_after_flush), patch(
        "app.services.auth_service.create_access_token"
    ) as issue:
        response = write_client.post("/api/auth/login", json=payload)
        issue.assert_not_called()
    _assert_storage_failure(response, caplog, marker)
    assert not db_session.in_transaction()
    with Session(db_engine) as check:
        assert check.scalar(select(User.password_hash)) == old
    retry = write_client.post("/api/auth/login", json=payload)
    assert retry.status_code == 200 and retry.json()["access_token"]
    with Session(db_engine) as check:
        assert not needs_rehash(check.scalar(select(User.password_hash)))


def _authorize(client, engine):
    user_id = _make_user(engine)
    with Session(engine) as session:
        issued = create_authenticated_session(session, user_id=user_id)
    client.headers["Authorization"] = "Bearer " + create_access_token(user_id, session_id=str(issued.session.id))
    return user_id


def test_remove_item_failed_commit_and_retry(write_client, db_session, db_engine, caplog):
    user_id = _authorize(write_client, db_engine)
    watchlist_id = _make_watchlist(db_engine, user_id=user_id)
    company_id = _make_company(db_engine)
    with Session(db_engine) as seed:
        item = WatchlistItem(watchlist_id=watchlist_id, company_id=company_id)
        seed.add(item)
        seed.commit()
        item_id = item.id
    path = f"/api/watchlists/{watchlist_id}/items/{item_id}"
    marker = secrets.token_hex(16)

    def fail_after_flush():
        db_session.flush()
        raise _failed_write(marker)

    with patch.object(db_session, "commit", fail_after_flush):
        response = write_client.delete(path)
    _assert_storage_failure(response, caplog, marker)
    assert not db_session.in_transaction()
    with Session(db_engine) as check:
        assert check.get(WatchlistItem, item_id).company_id == company_id
    assert write_client.delete(path).status_code == 204
    assert _count(db_engine, WatchlistItem) == 0


@pytest.mark.parametrize("resource", ["watchlists", "alerts"])
def test_resource_write_storage_failure(
    resource, write_client, db_session, db_engine, caplog
):
    _authorize(write_client, db_engine)
    marker = secrets.token_hex(16)
    if resource == "watchlists":
        payload = {"name": marker}
        model = Watchlist
    else:
        payload = {"company_id": _make_company(db_engine), "condition": "ABOVE", "target_price": 100}
        model = PriceAlert
    path = "/api/" + resource
    with patch.object(db_session, "commit", side_effect=_failed_write(marker)):
        response = write_client.post(path, json=payload)
    _assert_storage_failure(response, caplog, marker)
    assert not db_session.in_transaction()
    assert _count(db_engine, model) == 0
    assert write_client.post(path, json=payload).status_code == 201
    assert _count(db_engine, model) == 1


def test_sqlite_busy_is_temporary(write_client, db_session, db_engine, caplog):
    _authorize(write_client, db_engine)
    marker = secrets.token_hex(16)
    db_session.connection().exec_driver_sql("PRAGMA busy_timeout=0")
    with db_engine.connect() as blocker:
        blocker.exec_driver_sql("BEGIN IMMEDIATE")
        response = write_client.post("/api/watchlists", json={"name": marker})
    _assert_storage_failure(response, caplog, marker, status=503)
    assert not db_session.in_transaction()
    assert _count(db_engine, Watchlist) == 0
    assert write_client.post("/api/watchlists", json={"name": marker}).status_code == 201
