import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AIConversation,
    AIMessage,
    AlertCondition,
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


def make_user(session: Session, email: str = "analyst@example.com") -> User:
    user = User(
        email=email,
        full_name="Demo Analyst",
        password_hash="test-only-placeholder-not-a-real-hash",
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def make_company(
    session: Session,
    symbol: str = "DEMOCO",
    name: str = "Demo Company",
    exchange: Exchange = Exchange.NSE,
) -> Company:
    company = Company(
        symbol=symbol,
        name=name,
        exchange=exchange,
        sector="Information Technology",
        industry="IT Services",
        market_cap_cr=Decimal("100000.00"),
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
    session.commit()
    session.refresh(company)
    return company


def make_bar(
    company_id: int,
    trade_date: date,
    *,
    open_price: str = "1500.00",
    high: str = "1525.00",
    low: str = "1485.00",
    close: str = "1512.50",
    volume: int = 1_250_000,
) -> PriceHistory:
    return PriceHistory(
        company_id=company_id,
        trade_date=trade_date,
        open=Decimal(open_price),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=volume,
    )


def make_index(
    session: Session,
    symbol: str = "NIFTY50",
    name: str = "NIFTY 50",
    exchange: Exchange = Exchange.NSE,
) -> MarketIndex:
    index = MarketIndex(
        symbol=symbol,
        name=name,
        exchange=exchange,
        last_value=Decimal("25250.00"),
        change_pct=Decimal("0.45"),
        is_simulated=True,
    )
    session.add(index)
    session.commit()
    session.refresh(index)
    return index


def make_index_bar(
    index_id: int,
    trade_date: date,
    *,
    open_price: str = "25200.00",
    high: str = "25350.00",
    low: str = "25100.00",
    close: str = "25250.00",
) -> IndexHistory:
    return IndexHistory(
        index_id=index_id,
        trade_date=trade_date,
        open=Decimal(open_price),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
    )


def test_user_defaults_normalized_email_and_unique_email(db_session: Session) -> None:
    user = User(
        email="  Analyst@Example.COM  ",
        full_name="Demo Analyst",
        password_hash="test-only-placeholder-not-a-real-hash",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.email == "analyst@example.com"
    assert user.is_active is True
    assert isinstance(user.created_at, datetime)
    assert isinstance(user.updated_at, datetime)

    db_session.add(
        User(
            email="ANALYST@example.com",
            full_name="Duplicate Email",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.scalar(select(func.count()).select_from(User)) == 1


def test_company_creation_persistence_and_exchange_scoped_symbol_uniqueness(
    db_session: Session,
) -> None:
    company = make_company(db_session)

    assert company.exchange is Exchange.NSE
    assert company.last_price == Decimal("1500.00")
    assert company.week_52_high == Decimal("1650.00")
    assert company.week_52_low == Decimal("1220.00")
    assert company.is_simulated is True
    assert isinstance(company.created_at, datetime)
    assert isinstance(company.updated_at, datetime)

    # Same symbol on the same exchange is rejected.
    db_session.add(
        Company(
            symbol="DEMOCO",
            name="Duplicate NSE Listing",
            exchange=Exchange.NSE,
            sector="Banking",
            industry="Private Sector Bank",
            market_cap_cr=Decimal("50000.00"),
            last_price=Decimal("100.00"),
            change_pct=Decimal("0.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Same symbol on another exchange is allowed.
    db_session.add(
        Company(
            symbol="DEMOCO",
            name="BSE Listing",
            exchange=Exchange.BSE,
            sector="Banking",
            industry="Private Sector Bank",
            market_cap_cr=Decimal("50000.00"),
            last_price=Decimal("100.00"),
            change_pct=Decimal("0.00"),
        )
    )
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(Company)) == 2

    invalid_company = Company(
        symbol="BADPRICE",
        name="Invalid Price",
        exchange=Exchange.NSE,
        sector="Banking",
        industry="Private Sector Bank",
        market_cap_cr=Decimal("50000.00"),
        last_price=Decimal("0.00"),
        change_pct=Decimal("0.00"),
    )
    db_session.add(invalid_company)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    invalid_range = Company(
        symbol="BADRANGE",
        name="Invalid 52 Week Range",
        exchange=Exchange.NSE,
        sector="Banking",
        industry="Private Sector Bank",
        market_cap_cr=Decimal("50000.00"),
        last_price=Decimal("100.00"),
        change_pct=Decimal("0.00"),
        week_52_high=Decimal("50.00"),
        week_52_low=Decimal("90.00"),
    )
    db_session.add(invalid_range)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.scalar(select(func.count()).select_from(Company)) == 2


def test_price_history_relationship_unique_day_checks_and_cascade(
    db_session: Session,
) -> None:
    company = make_company(db_session)
    company_id = company.id

    db_session.add_all(
        [
            make_bar(company_id, date(2026, 12, 21)),
            make_bar(company_id, date(2026, 12, 22)),
        ]
    )
    db_session.commit()

    db_session.expire_all()
    reloaded = db_session.get(Company, company_id)
    assert reloaded is not None
    assert [bar.trade_date for bar in reloaded.price_history] == [
        date(2026, 12, 21),
        date(2026, 12, 22),
    ]
    assert all(bar.is_simulated is True for bar in reloaded.price_history)
    assert reloaded.price_history[0].company is reloaded

    # One bar per company per trade date.
    db_session.add(make_bar(company_id, date(2026, 12, 22)))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(PriceHistory)) == 2

    invalid_bars = [
        make_bar(company_id, date(2026, 12, 23), open_price="0.00"),
        make_bar(company_id, date(2026, 12, 23), high="1400.00", low="1500.00"),
        make_bar(
            company_id,
            date(2026, 12, 23),
            open_price="1490.00",
            high="1500.00",
            low="1480.00",
            close="1510.00",
        ),
        make_bar(
            company_id,
            date(2026, 12, 23),
            open_price="1500.00",
            high="1550.00",
            low="1510.00",
            close="1520.00",
        ),
        make_bar(company_id, date(2026, 12, 23), volume=-1),
    ]
    for invalid_bar in invalid_bars:
        db_session.add(invalid_bar)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(PriceHistory)) == 2

    # Deleting the company removes its price history.
    company = db_session.get(Company, company_id)
    assert company is not None
    db_session.delete(company)
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(PriceHistory)) == 0


def test_market_index_and_history_relationship_constraints_and_cascade(
    db_session: Session,
) -> None:
    index = make_index(db_session)
    index_id = index.id

    assert index.is_simulated is True
    assert isinstance(index.created_at, datetime)
    assert isinstance(index.updated_at, datetime)

    db_session.add(
        MarketIndex(
            symbol="BADINDEX",
            name="Bad Index",
            exchange=Exchange.NSE,
            last_value=Decimal("0.00"),
            change_pct=Decimal("0.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add_all(
        [
            make_index_bar(index_id, date(2026, 12, 21)),
            make_index_bar(index_id, date(2026, 12, 22)),
        ]
    )
    db_session.commit()
    db_session.expire_all()

    reloaded = db_session.get(MarketIndex, index_id)
    assert reloaded is not None
    assert [bar.trade_date for bar in reloaded.history] == [
        date(2026, 12, 21),
        date(2026, 12, 22),
    ]
    assert all(bar.is_simulated is True for bar in reloaded.history)
    assert reloaded.history[0].market_index is reloaded

    # One history row per index per trade date.
    db_session.add(make_index_bar(index_id, date(2026, 12, 22)))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    invalid_bars = [
        make_index_bar(index_id, date(2026, 12, 23), open_price="0.00"),
        make_index_bar(index_id, date(2026, 12, 23), high="24000.00", low="25100.00"),
        make_index_bar(
            index_id,
            date(2026, 12, 23),
            open_price="25200.00",
            high="25250.00",
            low="25100.00",
            close="25300.00",
        ),
    ]
    for invalid_bar in invalid_bars:
        db_session.add(invalid_bar)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(IndexHistory)) == 2

    db_session.add(make_index_bar(999_999, date(2026, 12, 23)))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Deleting the index removes its history.
    reloaded = db_session.get(MarketIndex, index_id)
    assert reloaded is not None
    db_session.delete(reloaded)
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(MarketIndex)) == 0
    assert db_session.scalar(select(func.count()).select_from(IndexHistory)) == 0


def test_foreign_keys_are_enforced(db_session: Session) -> None:
    db_session.add(make_bar(999_999, date(2026, 12, 22)))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.scalar(select(func.count()).select_from(PriceHistory)) == 0


def test_watchlist_items_relationships_and_unique_constraints(db_session: Session) -> None:
    user = make_user(db_session)
    other_user = make_user(db_session, email="other@example.com")
    company = make_company(db_session)
    second_company = make_company(db_session, symbol="DEMO2", name="Second Demo Company")

    watchlist = Watchlist(user_id=user.id, name="Core Portfolio")
    db_session.add(watchlist)
    db_session.flush()
    item = WatchlistItem(watchlist_id=watchlist.id, company_id=company.id)
    db_session.add(item)
    db_session.commit()
    db_session.expire_all()

    saved_watchlist = db_session.get(Watchlist, watchlist.id)
    assert saved_watchlist is not None
    assert saved_watchlist.user.email == "analyst@example.com"
    assert len(saved_watchlist.items) == 1
    assert saved_watchlist.items[0].company.symbol == "DEMOCO"
    assert saved_watchlist.items[0].added_at.tzinfo is timezone.utc
    assert isinstance(saved_watchlist.items[0].created_at, datetime)

    # Same watchlist name for the same user is rejected.
    db_session.add(Watchlist(user_id=user.id, name="Core Portfolio"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # The same name is allowed for a different user.
    other_watchlist = Watchlist(user_id=other_user.id, name="Core Portfolio")
    db_session.add(other_watchlist)
    db_session.commit()

    # The same company cannot be added twice to one watchlist.
    db_session.add(
        WatchlistItem(watchlist_id=saved_watchlist.id, company_id=company.id)
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Deleting the watchlist removes its items but keeps the company.
    saved_watchlist = db_session.get(Watchlist, watchlist.id)
    assert saved_watchlist is not None
    db_session.delete(saved_watchlist)
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(WatchlistItem)) == 0
    assert db_session.get(Company, second_company.id) is not None


def test_price_alert_creation_defaults_fields_and_check_constraint(
    db_session: Session,
) -> None:
    user = make_user(db_session)
    company = make_company(db_session)
    published_trigger = datetime(
        2026, 12, 22, 21, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )

    alert = PriceAlert(
        user_id=user.id,
        company_id=company.id,
        condition=AlertCondition.ABOVE,
        target_price=Decimal("1600.00"),
    )
    db_session.add(alert)
    db_session.commit()
    db_session.refresh(alert)

    assert alert.condition is AlertCondition.ABOVE
    assert alert.is_triggered is False
    assert alert.is_active is True
    assert alert.triggered_at is None
    assert alert.user.id == user.id
    assert alert.company.id == company.id
    assert alert.created_at.tzinfo is timezone.utc
    assert alert.updated_at.tzinfo is timezone.utc

    original_updated_at = alert.updated_at
    time.sleep(0.01)
    alert.target_price = Decimal("1650.00")
    alert.is_triggered = True
    alert.is_active = False
    alert.triggered_at = published_trigger
    db_session.commit()
    db_session.expire_all()

    updated = db_session.get(PriceAlert, alert.id)
    assert updated is not None
    assert updated.is_active is False
    assert updated.is_triggered is True
    assert updated.triggered_at == datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc)
    assert updated.triggered_at.tzinfo is timezone.utc
    assert updated.updated_at > original_updated_at

    db_session.add(
        PriceAlert(
            user_id=user.id,
            company_id=company.id,
            condition=AlertCondition.BELOW,
            target_price=Decimal("0.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(PriceAlert)) == 1


def test_news_filing_optional_company_set_null_and_utc_round_trip(
    db_session: Session,
) -> None:
    company = make_company(db_session)
    ist_published_at = datetime(
        2026, 12, 22, 15, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )

    filing = NewsFiling(
        company_id=company.id,
        title="Demo Company files simulated quarterly update",
        category=NewsCategory.FILING,
        source="SIMULATED - Test Feed",
        summary="Simulated filing for model tests.",
        published_at=ist_published_at,
    )
    macro = NewsFiling(
        company_id=None,
        title="Simulated macro indicator holds steady",
        category=NewsCategory.MACRO,
        source="SIMULATED - Test Feed",
        summary="Simulated macro item for model tests.",
        published_at=datetime(2026, 12, 22, 11, 0, tzinfo=timezone.utc),
    )
    db_session.add_all([filing, macro])
    db_session.commit()
    db_session.expire_all()

    filing_id, macro_id, company_id = filing.id, macro.id, company.id
    saved_filing = db_session.get(NewsFiling, filing_id)
    saved_macro = db_session.get(NewsFiling, macro_id)
    assert saved_filing is not None and saved_macro is not None
    assert saved_filing.company_id == company_id
    assert saved_filing.company is not None and saved_filing.company.symbol == "DEMOCO"
    assert saved_filing.category is NewsCategory.FILING
    assert saved_filing.is_simulated is True
    assert saved_filing.published_at == datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    assert saved_filing.published_at.tzinfo is timezone.utc
    assert saved_filing.created_at.tzinfo is timezone.utc
    assert saved_filing.updated_at.tzinfo is timezone.utc
    assert saved_macro.company_id is None
    assert saved_macro.category is NewsCategory.MACRO

    company = db_session.get(Company, company_id)
    assert company is not None
    db_session.delete(company)
    db_session.commit()
    db_session.expire_all()

    saved_filing = db_session.get(NewsFiling, filing_id)
    assert saved_filing is not None
    assert saved_filing.company_id is None
    assert saved_filing.company is None


def test_ai_conversation_messages_relationship_and_cascade(db_session: Session) -> None:
    user = make_user(db_session)
    conversation = AIConversation(user_id=user.id, title="Simulated research chat")
    db_session.add(conversation)
    db_session.flush()
    conversation_id = conversation.id

    db_session.add_all(
        [
            AIMessage(
                conversation_id=conversation_id,
                role=MessageRole.USER,
                content="Summarise simulated fundamentals.",
            ),
            AIMessage(
                conversation_id=conversation_id,
                role=MessageRole.ASSISTANT,
                content="This is a simulated assistant placeholder response.",
            ),
        ]
    )
    db_session.commit()
    db_session.expire_all()

    saved = db_session.get(AIConversation, conversation_id)
    assert saved is not None
    assert saved.user.id == user.id
    assert [message.role for message in saved.messages] == [
        MessageRole.USER,
        MessageRole.ASSISTANT,
    ]
    assert saved.messages[0].content == "Summarise simulated fundamentals."
    assert all(message.created_at is not None for message in saved.messages)
    assert all(message.created_at.tzinfo is timezone.utc for message in saved.messages)

    db_session.delete(saved)
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(AIMessage)) == 0


def test_deleting_user_cascades_all_owned_records(db_session: Session) -> None:
    user = make_user(db_session)
    company = make_company(db_session)
    watchlist = Watchlist(user_id=user.id, name="Cascade List")
    db_session.add(watchlist)
    db_session.flush()
    db_session.add(WatchlistItem(watchlist_id=watchlist.id, company_id=company.id))
    db_session.add(
        PriceAlert(
            user_id=user.id,
            company_id=company.id,
            condition=AlertCondition.BELOW,
            target_price=Decimal("1400.00"),
        )
    )
    conversation = AIConversation(user_id=user.id, title="Cascade Chat")
    db_session.add(conversation)
    db_session.flush()
    db_session.add(
        AIMessage(
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content="Simulated cascade test message.",
        )
    )
    db_session.commit()
    user_id = user.id

    # A set-based delete bypasses ORM cascades and proves the DB-level rules.
    db_session.execute(delete(User).where(User.id == user_id))
    db_session.commit()
    db_session.expire_all()

    for model in (
        User,
        Watchlist,
        WatchlistItem,
        PriceAlert,
        AIConversation,
        AIMessage,
    ):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0
    assert db_session.get(Company, company.id) is not None


def test_deleting_company_cascades_children_and_keeps_news(db_session: Session) -> None:
    user = make_user(db_session)
    company = make_company(db_session)
    watchlist = Watchlist(user_id=user.id, name="Company Cascade")
    db_session.add(watchlist)
    db_session.flush()
    db_session.add(WatchlistItem(watchlist_id=watchlist.id, company_id=company.id))
    db_session.add(make_bar(company.id, date(2026, 12, 22)))
    db_session.add(
        PriceAlert(
            user_id=user.id,
            company_id=company.id,
            condition=AlertCondition.ABOVE,
            target_price=Decimal("1600.00"),
        )
    )
    filing = NewsFiling(
        company_id=company.id,
        title="Simulated company cascade filing",
        category=NewsCategory.FILING,
        source="SIMULATED - Test Feed",
        summary="Simulated filing kept after company deletion.",
        published_at=datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc),
    )
    db_session.add(filing)
    db_session.commit()
    filing_id = filing.id

    db_session.execute(delete(Company).where(Company.id == company.id))
    db_session.commit()
    db_session.expire_all()

    assert db_session.scalar(select(func.count()).select_from(PriceHistory)) == 0
    assert db_session.scalar(select(func.count()).select_from(WatchlistItem)) == 0
    assert db_session.scalar(select(func.count()).select_from(PriceAlert)) == 0
    saved_filing = db_session.get(NewsFiling, filing_id)
    assert saved_filing is not None
    assert saved_filing.company_id is None


def test_sqlite_datetime_handling_is_consistent_utc(db_session: Session) -> None:
    before = datetime.now(timezone.utc)
    user = User(
        email="utc@example.com",
        full_name="UTC Tester",
        password_hash="test-only-placeholder-not-a-real-hash",
    )
    db_session.add(user)
    db_session.commit()
    user_id = user.id
    after = datetime.now(timezone.utc)

    db_session.expire_all()
    saved = db_session.get(User, user_id)
    assert saved is not None
    assert saved.created_at.tzinfo is timezone.utc
    assert saved.updated_at.tzinfo is timezone.utc
    assert before <= saved.created_at <= after
    assert before <= saved.updated_at <= after

    # SQLite stores naive UTC text; the custom type re-attaches UTC on read.
    raw_value = db_session.execute(
        text("SELECT created_at FROM users WHERE id = :user_id"),
        {"user_id": user_id},
    ).scalar_one()
    assert isinstance(raw_value, str)
    assert "+" not in raw_value
    assert not raw_value.endswith("Z")

    original_updated_at = saved.updated_at
    time.sleep(0.01)
    saved.full_name = "UTC Tester Updated"
    db_session.commit()
    db_session.expire_all()

    updated = db_session.get(User, user_id)
    assert updated is not None
    assert updated.updated_at.tzinfo is timezone.utc
    assert updated.updated_at > original_updated_at
