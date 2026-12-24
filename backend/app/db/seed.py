"""Idempotent seed script for Bharat Terminal SIMULATED demo data.

Every company, price bar, news item and filing created here is SIMULATED and
must never be presented as live market, filing or macro data. Re-running the
script is safe: existing companies (by symbol), price bars (by company and
trade date) and news/filings (by title) are left untouched and no duplicates
are created.

Usage (from ``backend/`` with the virtual environment active)::

    alembic upgrade head
    python -m app.db.seed
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import (
    Company,
    Exchange,
    IndexHistory,
    MarketIndex,
    NewsCategory,
    NewsFiling,
    PriceHistory,
)

SIMULATION_SEED = 20261218
HISTORY_TRADING_DAYS = 120
SIMULATION_END_DATE = date(2026, 12, 22)

_TWO_PLACES = Decimal("0.01")
_ONE = Decimal("1")


def _money(value: Decimal | float | str) -> Decimal:
    return Decimal(str(value)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CompanySpec:
    symbol: str
    name: str
    exchange: Exchange
    sector: str
    industry: str
    market_cap_cr: Decimal
    pe_ratio: Decimal
    pb_ratio: Decimal
    roe_pct: Decimal
    dividend_yield_pct: Decimal
    reference_price: Decimal
    avg_volume: int


# All fundamental fields and prices below are SIMULATED demo values.
COMPANY_SPECS: tuple[CompanySpec, ...] = (
    CompanySpec("TCS", "Tata Consultancy Services", Exchange.NSE, "Information Technology", "IT Services", Decimal("1285000.00"), Decimal("28.40"), Decimal("13.80"), Decimal("50.20"), Decimal("1.60"), Decimal("4125.00"), 2_200_000),
    CompanySpec("INFY", "Infosys", Exchange.NSE, "Information Technology", "IT Services", Decimal("742000.00"), Decimal("25.60"), Decimal("8.40"), Decimal("31.80"), Decimal("2.40"), Decimal("1860.00"), 6_500_000),
    CompanySpec("HCLTECH", "HCL Technologies", Exchange.NSE, "Information Technology", "IT Services", Decimal("468000.00"), Decimal("26.90"), Decimal("7.10"), Decimal("24.60"), Decimal("3.20"), Decimal("1725.00"), 2_800_000),
    CompanySpec("WIPRO", "Wipro", Exchange.NSE, "Information Technology", "IT Services", Decimal("268000.00"), Decimal("23.40"), Decimal("3.80"), Decimal("16.20"), Decimal("2.10"), Decimal("256.00"), 5_100_000),
    CompanySpec("HDFCBANK", "HDFC Bank", Exchange.NSE, "Banking", "Private Sector Bank", Decimal("1412000.00"), Decimal("19.80"), Decimal("2.90"), Decimal("16.40"), Decimal("1.20"), Decimal("1985.00"), 9_800_000),
    CompanySpec("ICICIBANK", "ICICI Bank", Exchange.NSE, "Banking", "Private Sector Bank", Decimal("1024000.00"), Decimal("18.60"), Decimal("3.30"), Decimal("18.10"), Decimal("0.80"), Decimal("1452.00"), 11_400_000),
    CompanySpec("SBIN", "State Bank of India", Exchange.NSE, "Banking", "Public Sector Bank", Decimal("718000.00"), Decimal("11.20"), Decimal("1.70"), Decimal("17.60"), Decimal("1.60"), Decimal("812.00"), 14_200_000),
    CompanySpec("AXISBANK", "Axis Bank", Exchange.NSE, "Banking", "Private Sector Bank", Decimal("386000.00"), Decimal("12.80"), Decimal("2.10"), Decimal("16.90"), Decimal("1.10"), Decimal("1248.00"), 8_600_000),
    CompanySpec("BAJFINANCE", "Bajaj Finance", Exchange.NSE, "Financial Services", "Non-Banking Financial Company", Decimal("452000.00"), Decimal("31.50"), Decimal("6.20"), Decimal("22.40"), Decimal("0.50"), Decimal("7280.00"), 1_300_000),
    CompanySpec("RELIANCE", "Reliance Industries", Exchange.NSE, "Energy", "Oil, Gas & Petrochemicals", Decimal("1748000.00"), Decimal("22.40"), Decimal("2.30"), Decimal("9.80"), Decimal("0.40"), Decimal("1292.00"), 8_900_000),
    CompanySpec("ONGC", "Oil and Natural Gas Corporation", Exchange.NSE, "Energy", "Oil & Gas Exploration", Decimal("312000.00"), Decimal("7.60"), Decimal("1.10"), Decimal("14.20"), Decimal("5.10"), Decimal("248.00"), 12_600_000),
    CompanySpec("NTPC", "NTPC", Exchange.NSE, "Power", "Power Generation", Decimal("352000.00"), Decimal("16.20"), Decimal("2.20"), Decimal("13.60"), Decimal("2.30"), Decimal("362.00"), 10_800_000),
    CompanySpec("LT", "Larsen & Toubro", Exchange.NSE, "Infrastructure", "Engineering & Construction", Decimal("512000.00"), Decimal("33.80"), Decimal("5.60"), Decimal("16.80"), Decimal("0.90"), Decimal("3720.00"), 2_100_000),
    CompanySpec("HINDUNILVR", "Hindustan Unilever", Exchange.BSE, "FMCG", "Personal Care & Home Care", Decimal("548000.00"), Decimal("52.40"), Decimal("10.80"), Decimal("21.20"), Decimal("1.70"), Decimal("2340.00"), 1_900_000),
    CompanySpec("ITC", "ITC", Exchange.BSE, "FMCG", "Diversified Consumer Products", Decimal("542000.00"), Decimal("25.80"), Decimal("7.60"), Decimal("28.90"), Decimal("3.40"), Decimal("434.00"), 13_500_000),
    CompanySpec("SUNPHARMA", "Sun Pharmaceutical Industries", Exchange.NSE, "Pharma", "Pharmaceuticals", Decimal("428000.00"), Decimal("35.20"), Decimal("5.90"), Decimal("17.40"), Decimal("0.90"), Decimal("1785.00"), 3_400_000),
    CompanySpec("DRREDDY", "Dr. Reddy's Laboratories", Exchange.NSE, "Pharma", "Pharmaceuticals", Decimal("214000.00"), Decimal("19.60"), Decimal("3.60"), Decimal("19.80"), Decimal("1.20"), Decimal("1286.00"), 2_700_000),
    CompanySpec("MARUTI", "Maruti Suzuki India", Exchange.BSE, "Automobile", "Passenger Vehicles", Decimal("368000.00"), Decimal("27.40"), Decimal("4.30"), Decimal("15.60"), Decimal("1.00"), Decimal("11340.00"), 600_000),
    CompanySpec("TATAMOTORS", "Tata Motors", Exchange.BSE, "Automobile", "Commercial & Passenger Vehicles", Decimal("284000.00"), Decimal("9.80"), Decimal("2.60"), Decimal("24.20"), Decimal("0.60"), Decimal("742.00"), 16_800_000),
    CompanySpec("BHARTIARTL", "Bharti Airtel", Exchange.NSE, "Telecom", "Telecom Services", Decimal("968000.00"), Decimal("58.60"), Decimal("8.90"), Decimal("14.80"), Decimal("0.50"), Decimal("1648.00"), 5_300_000),
)

_SIM_NEWS_SOURCE = "SIMULATED - Bharat Terminal News Desk"
_SIM_FILING_SOURCE = "SIMULATED - Bharat Terminal Exchange Filings"
_SIM_MACRO_SOURCE = "SIMULATED - Bharat Terminal Macro Desk"


@dataclass(frozen=True)
class NewsSpec:
    title: str
    category: NewsCategory
    source: str
    summary: str
    published_at: datetime
    symbol: str | None = None
    exchange: Exchange | None = None


def _utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


# All headlines, summaries, sources and timestamps below are SIMULATED demo data.
NEWS_SPECS: tuple[NewsSpec, ...] = (
    NewsSpec(
        title="TCS reports steady deal wins in BFSI segment for Q3 FY27",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo data indicates steady BFSI deal momentum for TCS in "
            "Q3 FY27. Illustrative prototype content only; not a live disclosure."
        ),
        published_at=_utc(2026, 12, 22, 9, 15),
        symbol="TCS",
    ),
    NewsSpec(
        title="Reliance Industries outlines modular expansion at Jamnagar complex",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo scenario points to a phased capacity addition at the "
            "Jamnagar petrochemical complex, with commissioning expected over six quarters."
        ),
        published_at=_utc(2026, 12, 22, 10, 5),
        symbol="RELIANCE",
    ),
    NewsSpec(
        title="HDFC Bank deposit growth outpaces credit growth in Q3 FY27",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo metrics show deposit growth running ahead of loan "
            "growth, supporting a stable liquidity coverage ratio."
        ),
        published_at=_utc(2026, 12, 22, 10, 40),
        symbol="HDFCBANK",
    ),
    NewsSpec(
        title="Maruti Suzuki December dispatches steady on SUV demand",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo wholesale volumes are broadly flat month-on-month, "
            "helped by utility vehicle demand and a gradual rural recovery."
        ),
        published_at=_utc(2026, 12, 22, 11, 20),
        symbol="MARUTI",
        exchange=Exchange.BSE,
    ),
    NewsSpec(
        title="Sun Pharma specialty portfolio drives simulated margin expansion",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo segment data suggests the specialty revenue mix is "
            "improving gross margin by about 120 basis points year-on-year."
        ),
        published_at=_utc(2026, 12, 21, 12, 10),
        symbol="SUNPHARMA",
    ),
    NewsSpec(
        title="Bharti Airtel ARPU improves after tariff revision",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo subscriber metrics show ARPU rising about 6% "
            "quarter-on-quarter following the simulated December tariff revision."
        ),
        published_at=_utc(2026, 12, 21, 13, 0),
        symbol="BHARTIARTL",
    ),
    NewsSpec(
        title="Tata Motors EV bookings cross simulated quarterly milestone",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo order-book data shows strong electric SUV demand, with "
            "cover equivalent to roughly six weeks of production."
        ),
        published_at=_utc(2026, 12, 21, 14, 15),
        symbol="TATAMOTORS",
        exchange=Exchange.BSE,
    ),
    NewsSpec(
        title="Infosys large-deal pipeline supports FY27 revenue guidance",
        category=NewsCategory.NEWS,
        source=_SIM_NEWS_SOURCE,
        summary=(
            "Simulated news: Demo disclosures indicate a steady large-deal pipeline and "
            "stable pricing across North America and Europe."
        ),
        published_at=_utc(2026, 12, 22, 8, 45),
        symbol="INFY",
    ),
    NewsSpec(
        title="ICICI Bank files disclosure on proposed tier-II bond issuance",
        category=NewsCategory.FILING,
        source=_SIM_FILING_SOURCE,
        summary=(
            "Simulated filing: Demo board note proposes a Rs 10,000 crore tier-II bond "
            "issue to support simulated credit growth."
        ),
        published_at=_utc(2026, 12, 22, 11, 45),
        symbol="ICICIBANK",
    ),
    NewsSpec(
        title="ITC submits exchange filing on hotels business demerger update",
        category=NewsCategory.FILING,
        source=_SIM_FILING_SOURCE,
        summary=(
            "Simulated filing: Demo exchange notification outlines the next procedural "
            "step in the proposed hotels business demerger."
        ),
        published_at=_utc(2026, 12, 22, 12, 30),
        symbol="ITC",
        exchange=Exchange.BSE,
    ),
    NewsSpec(
        title="L&T informs exchanges of order wins worth Rs 12,400 crore",
        category=NewsCategory.FILING,
        source=_SIM_FILING_SOURCE,
        summary=(
            "Simulated filing: Demo order-win disclosure covers infrastructure, "
            "transmission and hydrocarbon segments for Q3 FY27."
        ),
        published_at=_utc(2026, 12, 22, 13, 5),
        symbol="LT",
    ),
    NewsSpec(
        title="State Bank of India files board meeting notice for Q3 results",
        category=NewsCategory.FILING,
        source=_SIM_FILING_SOURCE,
        summary=(
            "Simulated filing: Demo notice schedules the board meeting to consider "
            "unaudited financial results for the quarter ended December 2026."
        ),
        published_at=_utc(2026, 12, 21, 15, 10),
        symbol="SBIN",
    ),
    NewsSpec(
        title="NTPC submits filing on commissioning of 1,200 MW solar capacity",
        category=NewsCategory.FILING,
        source=_SIM_FILING_SOURCE,
        summary=(
            "Simulated filing: Demo filing notes the commissioning of solar units at a "
            "simulated renewable energy park in Rajasthan."
        ),
        published_at=_utc(2026, 12, 21, 15, 45),
        symbol="NTPC",
    ),
    NewsSpec(
        title="Bajaj Finance files disclosure on statutory auditor appointment",
        category=NewsCategory.FILING,
        source=_SIM_FILING_SOURCE,
        summary=(
            "Simulated filing: Demo filing records board approval of a statutory "
            "auditor appointment for a five-year term, subject to shareholder approval."
        ),
        published_at=_utc(2026, 12, 18, 16, 20),
        symbol="BAJFINANCE",
    ),
    NewsSpec(
        title="RBI monetary policy review keeps simulated repo rate unchanged at 6.25%",
        category=NewsCategory.MACRO,
        source=_SIM_MACRO_SOURCE,
        summary=(
            "Simulated macro update: The demo policy review keeps the repo rate "
            "unchanged with a neutral stance, retaining focus on inflation."
        ),
        published_at=_utc(2026, 12, 21, 10, 0),
    ),
    NewsSpec(
        title="SEBI consultation paper proposes tighter index derivatives position limits",
        category=NewsCategory.MACRO,
        source=_SIM_MACRO_SOURCE,
        summary=(
            "Simulated macro update: Demo consultation paper proposes higher margin "
            "requirements and stricter intraday position limits in index derivatives."
        ),
        published_at=_utc(2026, 12, 21, 11, 0),
    ),
    NewsSpec(
        title="India simulated CPI inflation eases to 4.1% in November",
        category=NewsCategory.MACRO,
        source=_SIM_MACRO_SOURCE,
        summary=(
            "Simulated macro update: Demo inflation print cools on lower food prices "
            "and stays within the RBI tolerance band for a second month."
        ),
        published_at=_utc(2026, 12, 22, 16, 0),
    ),
    NewsSpec(
        title="FPI simulated flows turn positive in December on IT and banking buying",
        category=NewsCategory.MACRO,
        source=_SIM_MACRO_SOURCE,
        summary=(
            "Simulated macro update: Demo flow data shows net foreign portfolio buying "
            "in Indian equities after two months of outflows."
        ),
        published_at=_utc(2026, 12, 22, 16, 30),
    ),
)


@dataclass(frozen=True)
class MarketIndexSpec:
    symbol: str
    name: str
    exchange: Exchange
    reference_value: Decimal
    volatility: float
    mean_reversion: float = 0.0
    floor: Decimal = Decimal("1.00")


# Reference values below are SIMULATED demo levels, not live index quotes.
INDEX_SPECS: tuple[MarketIndexSpec, ...] = (
    MarketIndexSpec("NIFTY50", "NIFTY 50", Exchange.NSE, Decimal("25250.00"), 0.0065),
    MarketIndexSpec("SENSEX", "SENSEX", Exchange.BSE, Decimal("82800.00"), 0.0062),
    MarketIndexSpec("NIFTYBANK", "NIFTY BANK", Exchange.NSE, Decimal("56800.00"), 0.0080),
    MarketIndexSpec(
        "INDIAVIX",
        "INDIA VIX",
        Exchange.NSE,
        Decimal("13.80"),
        0.0400,
        mean_reversion=0.10,
        floor=Decimal("8.00"),
    ),
)


@dataclass(frozen=True)
class PriceBar:
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True)
class IndexBar:
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class SeedResult:
    companies_created: int
    companies_updated: int
    price_history_created: int
    news_filings_created: int
    indices_created: int
    index_history_created: int
    total_companies: int
    total_price_history: int
    total_news_filings: int
    total_indices: int
    total_index_history: int


def _trading_days(end: date, count: int) -> list[date]:
    """Return ``count`` Monday-Friday dates ending on ``end`` in ascending order."""
    days: list[date] = []
    current = end
    while len(days) < count:
        if current.weekday() < 5:
            days.append(current)
        current -= timedelta(days=1)
    days.reverse()
    return days


TRADING_DAYS: tuple[date, ...] = tuple(
    _trading_days(SIMULATION_END_DATE, HISTORY_TRADING_DAYS)
)


def generate_price_bars(spec: CompanySpec) -> list[PriceBar]:
    """Deterministically generate SIMULATED daily OHLCV bars for one company."""
    rng = random.Random(f"{SIMULATION_SEED}:{spec.symbol}")
    price = spec.reference_price * Decimal("0.92")
    daily_drift = Decimal("0.0007")
    volatility = 0.014

    bars: list[PriceBar] = []
    for day in TRADING_DAYS:
        gap = Decimal(str(rng.uniform(-0.004, 0.004)))
        open_px = price * (_ONE + gap)
        shock = Decimal(str(rng.gauss(0.0, volatility))) + daily_drift
        close_px = max(open_px * (_ONE + shock), _ONE)

        high_px = max(open_px, close_px) * (
            _ONE + Decimal(str(rng.uniform(0.001, 0.009)))
        )
        low_px = min(open_px, close_px) * (
            _ONE - Decimal(str(rng.uniform(0.001, 0.009)))
        )
        volume = max(int(spec.avg_volume * rng.uniform(0.65, 1.45)), 1)

        open_dec = _money(open_px)
        close_dec = _money(close_px)
        high_dec = max(_money(high_px), open_dec, close_dec)
        low_dec = max(min(_money(low_px), open_dec, close_dec), _TWO_PLACES)

        bars.append(
            PriceBar(
                trade_date=day,
                open=open_dec,
                high=high_dec,
                low=low_dec,
                close=close_dec,
                volume=volume,
            )
        )
        price = close_dec
    return bars


def generate_index_bars(spec: MarketIndexSpec) -> list[IndexBar]:
    """Deterministically generate SIMULATED daily OHLC bars for one index."""
    rng = random.Random(f"{SIMULATION_SEED}:INDEX:{spec.symbol}")
    price = (
        spec.reference_value
        if spec.mean_reversion
        else spec.reference_value * Decimal("0.92")
    )
    daily_drift = Decimal("0.0004")
    wick_max = max(0.0035, spec.volatility * 0.75)
    wick_min = wick_max * 0.25

    bars: list[IndexBar] = []
    for day in TRADING_DAYS:
        gap = Decimal(str(rng.uniform(-0.003, 0.003)))
        open_px = price * (_ONE + gap)
        if spec.mean_reversion:
            reversion = (spec.reference_value - open_px) * Decimal(
                str(spec.mean_reversion)
            )
            noise = Decimal(str(rng.gauss(0.0, spec.volatility))) * open_px
            close_px = max(open_px + reversion + noise, spec.floor)
        else:
            shock = Decimal(str(rng.gauss(0.0, spec.volatility))) + daily_drift
            close_px = max(open_px * (_ONE + shock), spec.floor)

        high_px = max(open_px, close_px) * (
            _ONE + Decimal(str(rng.uniform(wick_min, wick_max)))
        )
        low_px = min(open_px, close_px) * (
            _ONE - Decimal(str(rng.uniform(wick_min, wick_max)))
        )

        open_dec = _money(open_px)
        close_dec = _money(close_px)
        high_dec = max(_money(high_px), open_dec, close_dec)
        low_dec = max(min(_money(low_px), open_dec, close_dec), spec.floor)

        bars.append(
            IndexBar(
                trade_date=day,
                open=open_dec,
                high=high_dec,
                low=low_dec,
                close=close_dec,
            )
        )
        price = close_dec
    return bars


def _change_pct(previous_close: Decimal, last_close: Decimal) -> Decimal:
    return (
        (last_close - previous_close) / previous_close * Decimal("100")
    ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _latest_price_metrics(bars: list[PriceBar]) -> tuple[Decimal, Decimal]:
    """Return the latest close and day-on-day change % for the series."""
    return bars[-1].close, _change_pct(bars[-2].close, bars[-1].close)


def _latest_index_metrics(bars: list[IndexBar]) -> tuple[Decimal, Decimal]:
    """Return the latest close and day-on-day change % for the index series."""
    return bars[-1].close, _change_pct(bars[-2].close, bars[-1].close)


def _row_count(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def seed_database(session: Session) -> SeedResult:
    """Seed SIMULATED demo data idempotently.

    Existing rows are never duplicated: companies are matched by
    ``(symbol, exchange)``, price bars by ``(company_id, trade_date)``,
    news/filings by title, indices by symbol and index bars by
    ``(index_id, trade_date)``. Legacy simulated companies seeded before
    multi-exchange support are aligned to their configured exchange, and
    missing 52-week fields are backfilled.
    """
    try:
        existing_companies = list(session.scalars(select(Company)).all())
        companies_by_key: dict[tuple[str, Exchange], Company] = {
            (company.symbol, company.exchange): company
            for company in existing_companies
        }
        existing_by_symbol: dict[str, list[Company]] = {}
        for company in existing_companies:
            existing_by_symbol.setdefault(company.symbol, []).append(company)

        existing_bars: set[tuple[int, date]] = {
            (company_id, trade_date)
            for company_id, trade_date in session.execute(
                select(PriceHistory.company_id, PriceHistory.trade_date)
            ).all()
        }
        existing_titles: set[str] = set(session.scalars(select(NewsFiling.title)).all())
        existing_indices: dict[str, MarketIndex] = {
            index.symbol: index for index in session.scalars(select(MarketIndex)).all()
        }
        existing_index_bars: set[tuple[int, date]] = {
            (index_id, trade_date)
            for index_id, trade_date in session.execute(
                select(IndexHistory.index_id, IndexHistory.trade_date)
            ).all()
        }

        companies_created = 0
        companies_updated = 0
        bars_created = 0
        news_created = 0
        indices_created = 0
        index_bars_created = 0

        for spec in COMPANY_SPECS:
            bars = generate_price_bars(spec)
            week_52_high = max(bar.high for bar in bars)
            week_52_low = min(bar.low for bar in bars)
            key = (spec.symbol, spec.exchange)
            company = companies_by_key.get(key)
            changed = False

            if company is None:
                # Upgrade path for databases seeded before companies were keyed
                # by (symbol, exchange): align a single simulated legacy row.
                legacy_candidates = [
                    candidate
                    for candidate in existing_by_symbol.get(spec.symbol, [])
                    if candidate.is_simulated
                ]
                if len(legacy_candidates) == 1:
                    candidate = legacy_candidates[0]
                    companies_by_key.pop((candidate.symbol, candidate.exchange), None)
                    candidate.exchange = spec.exchange
                    companies_by_key[key] = candidate
                    company = candidate
                    changed = True

            if company is None:
                last_price, change_pct = _latest_price_metrics(bars)
                company = Company(
                    symbol=spec.symbol,
                    name=spec.name,
                    exchange=spec.exchange,
                    sector=spec.sector,
                    industry=spec.industry,
                    market_cap_cr=spec.market_cap_cr,
                    pe_ratio=spec.pe_ratio,
                    pb_ratio=spec.pb_ratio,
                    roe_pct=spec.roe_pct,
                    dividend_yield_pct=spec.dividend_yield_pct,
                    last_price=last_price,
                    change_pct=change_pct,
                    week_52_high=week_52_high,
                    week_52_low=week_52_low,
                    is_simulated=True,
                )
                session.add(company)
                session.flush()  # Assign company.id before inserting price bars.
                companies_by_key[key] = company
                companies_created += 1
            else:
                if company.week_52_high is None:
                    company.week_52_high = week_52_high
                    changed = True
                if company.week_52_low is None:
                    company.week_52_low = week_52_low
                    changed = True
                if changed:
                    companies_updated += 1

            new_bars = [
                PriceHistory(
                    company_id=company.id,
                    trade_date=bar.trade_date,
                    open=bar.open,
                    high=bar.high,
                    low=bar.low,
                    close=bar.close,
                    volume=bar.volume,
                    is_simulated=True,
                )
                for bar in bars
                if (company.id, bar.trade_date) not in existing_bars
            ]
            if new_bars:
                session.add_all(new_bars)
                existing_bars.update((company.id, bar.trade_date) for bar in new_bars)
                bars_created += len(new_bars)

        for spec in NEWS_SPECS:
            if spec.title in existing_titles:
                continue
            company = None
            if spec.symbol is not None:
                exchange = spec.exchange or Exchange.NSE
                company = companies_by_key.get((spec.symbol, exchange))
                if company is None:
                    raise ValueError(
                        "News spec references unknown company: "
                        f"{spec.symbol} on {exchange.value}"
                    )
            session.add(
                NewsFiling(
                    company_id=company.id if company is not None else None,
                    title=spec.title,
                    category=spec.category,
                    source=spec.source,
                    summary=spec.summary,
                    published_at=spec.published_at,
                    is_simulated=True,
                )
            )
            existing_titles.add(spec.title)
            news_created += 1

        for spec in INDEX_SPECS:
            bars = generate_index_bars(spec)
            index = existing_indices.get(spec.symbol)
            if index is None:
                last_value, change_pct = _latest_index_metrics(bars)
                index = MarketIndex(
                    symbol=spec.symbol,
                    name=spec.name,
                    exchange=spec.exchange,
                    last_value=last_value,
                    change_pct=change_pct,
                    is_simulated=True,
                )
                session.add(index)
                session.flush()  # Assign index.id before inserting history.
                existing_indices[spec.symbol] = index
                indices_created += 1

            new_history = [
                IndexHistory(
                    index_id=index.id,
                    trade_date=bar.trade_date,
                    open=bar.open,
                    high=bar.high,
                    low=bar.low,
                    close=bar.close,
                    is_simulated=True,
                )
                for bar in bars
                if (index.id, bar.trade_date) not in existing_index_bars
            ]
            if new_history:
                session.add_all(new_history)
                existing_index_bars.update(
                    (index.id, bar.trade_date) for bar in new_history
                )
                index_bars_created += len(new_history)

        session.commit()
    except Exception:
        session.rollback()
        raise

    return SeedResult(
        companies_created=companies_created,
        companies_updated=companies_updated,
        price_history_created=bars_created,
        news_filings_created=news_created,
        indices_created=indices_created,
        index_history_created=index_bars_created,
        total_companies=_row_count(session, Company),
        total_price_history=_row_count(session, PriceHistory),
        total_news_filings=_row_count(session, NewsFiling),
        total_indices=_row_count(session, MarketIndex),
        total_index_history=_row_count(session, IndexHistory),
    )


def main() -> None:
    with SessionLocal() as session:
        result = seed_database(session)

    print("Bharat Terminal - SIMULATED demo data seed")
    print(
        "Created this run: "
        f"{result.companies_created} companies, "
        f"{result.price_history_created} price records, "
        f"{result.news_filings_created} news/filings, "
        f"{result.indices_created} indices, "
        f"{result.index_history_created} index history records"
    )
    print(f"Updated this run: {result.companies_updated} existing companies")
    print(
        "Database totals:  "
        f"{result.total_companies} companies, "
        f"{result.total_price_history} price records, "
        f"{result.total_news_filings} news/filings, "
        f"{result.total_indices} indices, "
        f"{result.total_index_history} index history records"
    )
    print(
        "All seeded market, index, price and news data is SIMULATED and is not live market data."
    )


if __name__ == "__main__":
    main()
