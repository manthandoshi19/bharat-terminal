from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.seed import (
    COMPANY_SPECS,
    HISTORY_TRADING_DAYS,
    INDEX_SPECS,
    NEWS_SPECS,
    SIMULATION_END_DATE,
    seed_database,
)
from app.models import (
    AIConversation,
    AIMessage,
    Company,
    Exchange,
    IndexHistory,
    MarketIndex,
    NewsCategory,
    NewsFiling,
    PriceAlert,
    PriceHistory,
    User,
    Watchlist,
    WatchlistItem,
)

REQUIRED_INDEX_NAMES = {"NIFTY 50", "SENSEX", "NIFTY BANK", "INDIA VIX"}


def count_rows(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_seed_populates_simulated_demo_data(db_session: Session) -> None:
    result = seed_database(db_session)

    assert 15 <= len(COMPANY_SPECS) <= 20
    assert len(INDEX_SPECS) == 4
    assert result.companies_created == len(COMPANY_SPECS)
    assert result.companies_updated == 0
    assert result.total_companies == len(COMPANY_SPECS)
    assert result.price_history_created == len(COMPANY_SPECS) * HISTORY_TRADING_DAYS
    assert result.total_price_history == result.price_history_created
    assert result.news_filings_created == len(NEWS_SPECS)
    assert result.total_news_filings == len(NEWS_SPECS)
    assert result.indices_created == 4
    assert result.total_indices == 4
    assert result.index_history_created == 4 * HISTORY_TRADING_DAYS
    assert result.total_index_history == result.index_history_created

    companies = db_session.scalars(select(Company)).all()
    assert len(companies) == result.total_companies
    assert len({company.sector for company in companies}) >= 6
    assert {company.exchange for company in companies} == {Exchange.NSE, Exchange.BSE}
    assert all(company.is_simulated is True for company in companies)
    assert all(company.last_price > 0 for company in companies)
    assert all(
        company.week_52_high is not None
        and company.week_52_low is not None
        and company.week_52_high >= company.week_52_low
        and company.week_52_low > 0
        for company in companies
    )
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(PriceHistory)
            .where(PriceHistory.is_simulated.is_(False))
        )
        == 0
    )

    news = db_session.scalars(select(NewsFiling)).all()
    assert all(item.is_simulated is True for item in news)
    assert {item.category for item in news} == {
        NewsCategory.NEWS,
        NewsCategory.FILING,
        NewsCategory.MACRO,
    }
    assert any(item.company_id is None for item in news)
    assert all("SIMULATED" in item.source for item in news)
    assert all(item.summary.startswith("Simulated") for item in news)
    assert all(item.published_at.tzinfo is not None for item in news)

    indices = db_session.scalars(select(MarketIndex)).all()
    assert {index.name for index in indices} == REQUIRED_INDEX_NAMES
    assert all(index.is_simulated is True for index in indices)
    assert all(index.last_value > 0 for index in indices)
    assert (
        db_session.scalar(select(func.max(IndexHistory.trade_date)))
        == SIMULATION_END_DATE
    )
    for index in indices:
        bars = db_session.scalars(
            select(IndexHistory)
            .where(IndexHistory.index_id == index.id)
            .order_by(IndexHistory.trade_date)
        ).all()
        assert len(bars) == HISTORY_TRADING_DAYS
        assert index.last_value == bars[-1].close
        assert all(bar.is_simulated is True for bar in bars)
        assert all(bar.trade_date.weekday() < 5 for bar in bars)
        assert all(
            bar.high >= bar.low
            and bar.high >= bar.open
            and bar.high >= bar.close
            and bar.low <= bar.open
            and bar.low <= bar.close
            and bar.low > 0
            for bar in bars
        )

    # Price history is deterministic, weekday-only, valid OHLCV and aligned
    # with the company's summary metrics.
    assert db_session.scalar(select(func.max(PriceHistory.trade_date))) == SIMULATION_END_DATE

    tcs = db_session.scalar(select(Company).where(Company.symbol == "TCS"))
    assert tcs is not None
    assert tcs.exchange is Exchange.NSE
    tcs_bars = db_session.scalars(
        select(PriceHistory)
        .where(PriceHistory.company_id == tcs.id)
        .order_by(PriceHistory.trade_date)
    ).all()
    assert len(tcs_bars) == HISTORY_TRADING_DAYS
    assert tcs.last_price == tcs_bars[-1].close
    assert tcs.week_52_high == max(bar.high for bar in tcs_bars)
    assert tcs.week_52_low == min(bar.low for bar in tcs_bars)
    assert all(bar.trade_date.weekday() < 5 for bar in tcs_bars)
    assert all(
        bar.high >= bar.low
        and bar.high >= bar.open
        and bar.high >= bar.close
        and bar.low <= bar.open
        and bar.low <= bar.close
        and bar.volume > 0
        and bar.is_simulated is True
        for bar in tcs_bars
    )

    # No authentication or user-owned demo records are seeded.
    for model in (User, Watchlist, WatchlistItem, PriceAlert, AIConversation, AIMessage):
        assert count_rows(db_session, model) == 0


def test_seed_is_idempotent_when_run_repeatedly(db_session: Session) -> None:
    first = seed_database(db_session)
    tcs = db_session.scalar(select(Company).where(Company.symbol == "TCS"))
    assert tcs is not None
    first_last_price = tcs.last_price

    second = seed_database(db_session)

    assert second.companies_created == 0
    assert second.companies_updated == 0
    assert second.price_history_created == 0
    assert second.news_filings_created == 0
    assert second.indices_created == 0
    assert second.index_history_created == 0
    assert second.total_companies == first.total_companies
    assert second.total_price_history == first.total_price_history
    assert second.total_news_filings == first.total_news_filings
    assert second.total_indices == first.total_indices
    assert second.total_index_history == first.total_index_history

    db_session.expire_all()
    tcs_after = db_session.scalar(select(Company).where(Company.symbol == "TCS"))
    assert tcs_after is not None
    assert tcs_after.last_price == first_last_price
    assert count_rows(db_session, PriceHistory) == first.total_price_history
    assert count_rows(db_session, NewsFiling) == first.total_news_filings
    assert count_rows(db_session, MarketIndex) == first.total_indices
    assert count_rows(db_session, IndexHistory) == first.total_index_history


def test_seed_recreates_only_missing_rows(db_session: Session) -> None:
    baseline = seed_database(db_session)

    tcs = db_session.scalar(select(Company).where(Company.symbol == "TCS"))
    assert tcs is not None
    removed_bar = db_session.scalar(
        select(PriceHistory)
        .where(PriceHistory.company_id == tcs.id)
        .order_by(PriceHistory.trade_date)
        .limit(1)
    )
    assert removed_bar is not None
    db_session.execute(delete(PriceHistory).where(PriceHistory.id == removed_bar.id))

    removed_news = db_session.scalar(select(NewsFiling).limit(1))
    assert removed_news is not None
    db_session.execute(delete(NewsFiling).where(NewsFiling.id == removed_news.id))

    nifty = db_session.scalar(select(MarketIndex).where(MarketIndex.name == "NIFTY 50"))
    assert nifty is not None
    removed_index_bar = db_session.scalar(
        select(IndexHistory)
        .where(IndexHistory.index_id == nifty.id)
        .order_by(IndexHistory.trade_date)
        .limit(1)
    )
    assert removed_index_bar is not None
    db_session.execute(
        delete(IndexHistory).where(IndexHistory.id == removed_index_bar.id)
    )
    db_session.commit()

    repaired = seed_database(db_session)

    assert repaired.companies_created == 0
    assert repaired.companies_updated == 0
    assert repaired.price_history_created == 1
    assert repaired.news_filings_created == 1
    assert repaired.indices_created == 0
    assert repaired.index_history_created == 1
    assert repaired.total_companies == baseline.total_companies
    assert repaired.total_price_history == baseline.total_price_history
    assert repaired.total_news_filings == baseline.total_news_filings
    assert repaired.total_indices == baseline.total_indices
    assert repaired.total_index_history == baseline.total_index_history

    sensex = db_session.scalar(select(MarketIndex).where(MarketIndex.name == "SENSEX"))
    assert sensex is not None
    db_session.execute(delete(MarketIndex).where(MarketIndex.id == sensex.id))
    db_session.commit()

    reindexed = seed_database(db_session)
    assert reindexed.companies_created == 0
    assert reindexed.companies_updated == 0
    assert reindexed.price_history_created == 0
    assert reindexed.news_filings_created == 0
    assert reindexed.indices_created == 1
    assert reindexed.index_history_created == HISTORY_TRADING_DAYS
    assert reindexed.total_indices == baseline.total_indices
    assert reindexed.total_index_history == baseline.total_index_history


def test_seed_aligns_legacy_simulated_company_and_backfills_week_52(
    db_session: Session,
) -> None:
    legacy = Company(
        symbol="ITC",
        name="ITC",
        exchange=Exchange.NSE,
        sector="FMCG",
        industry="Diversified Consumer Products",
        market_cap_cr=Decimal("542000.00"),
        pe_ratio=Decimal("25.80"),
        pb_ratio=Decimal("7.60"),
        roe_pct=Decimal("28.90"),
        dividend_yield_pct=Decimal("3.40"),
        last_price=Decimal("434.00"),
        change_pct=Decimal("0.10"),
        is_simulated=True,
    )
    db_session.add(legacy)
    db_session.commit()
    legacy_id = legacy.id

    result = seed_database(db_session)

    assert result.companies_created == len(COMPANY_SPECS) - 1
    assert result.companies_updated == 1
    assert result.total_companies == len(COMPANY_SPECS)
    assert result.price_history_created == len(COMPANY_SPECS) * HISTORY_TRADING_DAYS

    db_session.expire_all()
    itc_rows = db_session.scalars(select(Company).where(Company.symbol == "ITC")).all()
    assert len(itc_rows) == 1
    assert itc_rows[0].id == legacy_id
    assert itc_rows[0].exchange is Exchange.BSE
    assert itc_rows[0].week_52_high is not None
    assert itc_rows[0].week_52_low is not None
    assert itc_rows[0].week_52_high >= itc_rows[0].week_52_low
