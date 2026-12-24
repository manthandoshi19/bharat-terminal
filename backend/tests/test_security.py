from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.allowlists import (
    COMPANY_FILTER_COLUMNS,
    COMPANY_SORT_COLUMNS,
    NEWS_FILTER_COLUMNS,
    NEWS_SORT_COLUMNS,
    apply_ordering,
)
from app.db.ownership import (
    get_ai_conversation,
    get_price_alert,
    get_watchlist,
    get_watchlist_item,
    list_ai_conversations,
    list_ai_messages,
    list_price_alerts,
    list_watchlist_items,
    list_watchlists,
)
from app.models import (
    AIConversation,
    AIMessage,
    AlertCondition,
    Company,
    Exchange,
    MessageRole,
    PriceAlert,
    User,
    Watchlist,
    WatchlistItem,
    normalize_email,
)


def _make_user(session: Session, email: str, full_name: str = "Security Tester") -> User:
    user = User(
        email=email,
        full_name=full_name,
        password_hash="test-only-placeholder-not-a-real-hash",
    )
    session.add(user)
    session.flush()
    return user


def _make_company(
    session: Session,
    symbol: str,
    *,
    market_cap_cr: str = "100000.00",
    exchange: Exchange = Exchange.NSE,
) -> Company:
    company = Company(
        symbol=symbol,
        name=f"{symbol} Limited",
        exchange=exchange,
        sector="Information Technology",
        industry="IT Services",
        market_cap_cr=Decimal(market_cap_cr),
        pe_ratio=Decimal("24.50"),
        pb_ratio=Decimal("6.10"),
        roe_pct=Decimal("21.40"),
        dividend_yield_pct=Decimal("1.20"),
        last_price=Decimal("1500.00"),
        change_pct=Decimal("0.85"),
        week_52_high=Decimal("1650.00"),
        week_52_low=Decimal("1220.00"),
        is_simulated=True,
    )
    session.add(company)
    session.flush()
    return company


def test_email_normalization_and_password_hash_not_in_repr(db_session: Session) -> None:
    assert normalize_email("  Foo.Bar@Example.COM ") == "foo.bar@example.com"
    with pytest.raises(ValueError):
        normalize_email("   ")

    secret_hash = "argon2id-placeholder-value-must-never-appear-in-repr"
    user = User(
        email="  Mixed.Case@Example.COM ",
        full_name="Security Tester",
        password_hash=secret_hash,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.email == "mixed.case@example.com"
    user_repr = repr(user)
    assert "password_hash" not in user_repr
    assert secret_hash not in user_repr
    assert "mixed.case@example.com" in user_repr


def test_password_hash_is_required(db_session: Session) -> None:
    db_session.add(
        User(
            email="no-hash@example.com",
            full_name="Missing Hash",
            password_hash=None,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.scalar(select(func.count()).select_from(User)) == 0


def test_owner_scoped_queries_prevent_cross_user_access(db_session: Session) -> None:
    company = _make_company(db_session, "OWNCO")
    user_a = _make_user(db_session, "alice@example.com", "Alice")
    user_b = _make_user(db_session, "bob@example.com", "Bob")

    a_watchlist = Watchlist(user_id=user_a.id, name="Alice List")
    b_watchlist = Watchlist(user_id=user_b.id, name="Bob List")
    db_session.add_all([a_watchlist, b_watchlist])
    db_session.flush()

    a_item = WatchlistItem(watchlist_id=a_watchlist.id, company_id=company.id)
    b_item = WatchlistItem(watchlist_id=b_watchlist.id, company_id=company.id)
    a_alert = PriceAlert(
        user_id=user_a.id,
        company_id=company.id,
        condition=AlertCondition.ABOVE,
        target_price=Decimal("1600.00"),
    )
    b_alert = PriceAlert(
        user_id=user_b.id,
        company_id=company.id,
        condition=AlertCondition.BELOW,
        target_price=Decimal("1400.00"),
    )
    a_conversation = AIConversation(user_id=user_a.id, title="Alice Chat")
    b_conversation = AIConversation(user_id=user_b.id, title="Bob Chat")
    db_session.add_all(
        [a_item, b_item, a_alert, b_alert, a_conversation, b_conversation]
    )
    db_session.flush()
    a_message = AIMessage(
        conversation_id=a_conversation.id,
        role=MessageRole.USER,
        content="Alice simulated question",
    )
    b_message = AIMessage(
        conversation_id=b_conversation.id,
        role=MessageRole.USER,
        content="Bob simulated question",
    )
    db_session.add_all([a_message, b_message])
    db_session.commit()

    user_a_id, user_b_id = user_a.id, user_b.id
    a_ids = {
        "watchlist": a_watchlist.id,
        "item": a_item.id,
        "alert": a_alert.id,
        "conversation": a_conversation.id,
    }
    b_ids = {
        "watchlist": b_watchlist.id,
        "item": b_item.id,
        "alert": b_alert.id,
        "conversation": b_conversation.id,
    }

    assert [w.id for w in list_watchlists(db_session, user_a_id)] == [a_ids["watchlist"]]
    assert [w.id for w in list_watchlists(db_session, user_b_id)] == [b_ids["watchlist"]]
    assert get_watchlist(db_session, user_a_id, a_ids["watchlist"]) is not None
    assert get_watchlist(db_session, user_a_id, b_ids["watchlist"]) is None

    assert [i.id for i in list_watchlist_items(db_session, user_a_id, a_ids["watchlist"])] == [
        a_ids["item"]
    ]
    assert list_watchlist_items(db_session, user_a_id, b_ids["watchlist"]) == []
    assert get_watchlist_item(db_session, user_a_id, a_ids["item"]) is not None
    assert get_watchlist_item(db_session, user_a_id, b_ids["item"]) is None

    assert [alert.id for alert in list_price_alerts(db_session, user_a_id)] == [
        a_ids["alert"]
    ]
    assert get_price_alert(db_session, user_a_id, b_ids["alert"]) is None

    assert [conv.id for conv in list_ai_conversations(db_session, user_a_id)] == [
        a_ids["conversation"]
    ]
    assert get_ai_conversation(db_session, user_a_id, b_ids["conversation"]) is None
    assert list_ai_messages(db_session, user_a_id, b_ids["conversation"]) == []
    assert [message.id for message in list_ai_messages(db_session, user_a_id, a_ids["conversation"])] == [
        a_message.id
    ]
    assert [message.id for message in list_ai_messages(db_session, user_b_id, b_ids["conversation"])] == [
        b_message.id
    ]


def test_allowlisted_ordering_and_filter_columns(db_session: Session) -> None:
    _make_company(db_session, "SMALL", market_cap_cr="50000.00")
    _make_company(db_session, "BIG", market_cap_cr="500000.00")
    db_session.commit()

    descending = apply_ordering(
        select(Company), COMPANY_SORT_COLUMNS, "market_cap_cr", "desc"
    )
    assert [company.symbol for company in db_session.scalars(descending).all()] == [
        "BIG",
        "SMALL",
    ]
    ascending = apply_ordering(
        select(Company), COMPANY_SORT_COLUMNS, "market_cap_cr", "asc"
    )
    assert [company.symbol for company in db_session.scalars(ascending).all()] == [
        "SMALL",
        "BIG",
    ]

    with pytest.raises(ValueError):
        apply_ordering(select(Company), COMPANY_SORT_COLUMNS, "password_hash", "asc")
    with pytest.raises(ValueError):
        apply_ordering(select(Company), COMPANY_SORT_COLUMNS, "sector", "sideways")

    assert "password_hash" not in COMPANY_FILTER_COLUMNS
    assert "password_hash" not in COMPANY_SORT_COLUMNS
    assert "symbol" in COMPANY_FILTER_COLUMNS
    assert "week_52_high" in COMPANY_SORT_COLUMNS
    assert "category" in NEWS_FILTER_COLUMNS
    assert "published_at" in NEWS_SORT_COLUMNS


def test_no_database_files_in_frontend_or_configured_inside_frontend() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    backend_root = Path(__file__).resolve().parents[1]
    frontend = repo_root / "frontend"
    assert frontend.is_dir()

    db_files = [
        str(path.relative_to(repo_root))
        for path in frontend.rglob("*")
        if path.is_file()
        and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}
        and "node_modules" not in path.parts
    ]
    assert db_files == []

    configured_db = make_url(settings.database_url).database or ""
    db_path = (backend_root / configured_db).resolve()
    assert frontend.resolve() not in db_path.parents
    assert db_path.name != ""
