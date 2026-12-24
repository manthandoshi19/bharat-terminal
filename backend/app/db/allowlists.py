"""Explicit ORM column allowlists for future dynamic filtering and sorting.

No API routes accept dynamic filters or sort keys in Phase 2. Defining the
allowlists now ensures later screener/news endpoints map request parameters
only to these known ORM columns instead of interpolating arbitrary SQL.
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import Select, asc, desc
from sqlalchemy.orm import InstrumentedAttribute

from app.models import Company, NewsFiling

SORT_DIRECTIONS = {"asc": asc, "desc": desc}

COMPANY_FILTER_COLUMNS: dict[str, InstrumentedAttribute] = {
    "symbol": Company.symbol,
    "exchange": Company.exchange,
    "sector": Company.sector,
    "industry": Company.industry,
    "market_cap_cr": Company.market_cap_cr,
    "pe_ratio": Company.pe_ratio,
    "pb_ratio": Company.pb_ratio,
    "roe_pct": Company.roe_pct,
    "dividend_yield_pct": Company.dividend_yield_pct,
    "last_price": Company.last_price,
    "change_pct": Company.change_pct,
    "week_52_high": Company.week_52_high,
    "week_52_low": Company.week_52_low,
    "is_simulated": Company.is_simulated,
}

COMPANY_SORT_COLUMNS: dict[str, InstrumentedAttribute] = {
    "symbol": Company.symbol,
    "name": Company.name,
    "exchange": Company.exchange,
    "sector": Company.sector,
    "market_cap_cr": Company.market_cap_cr,
    "pe_ratio": Company.pe_ratio,
    "pb_ratio": Company.pb_ratio,
    "roe_pct": Company.roe_pct,
    "dividend_yield_pct": Company.dividend_yield_pct,
    "last_price": Company.last_price,
    "change_pct": Company.change_pct,
    "week_52_high": Company.week_52_high,
    "week_52_low": Company.week_52_low,
}

NEWS_FILTER_COLUMNS: dict[str, InstrumentedAttribute] = {
    "company_id": NewsFiling.company_id,
    "category": NewsFiling.category,
    "source": NewsFiling.source,
    "published_at": NewsFiling.published_at,
    "is_simulated": NewsFiling.is_simulated,
}

NEWS_SORT_COLUMNS: dict[str, InstrumentedAttribute] = {
    "published_at": NewsFiling.published_at,
    "title": NewsFiling.title,
    "category": NewsFiling.category,
    "id": NewsFiling.id,
}


def apply_ordering(
    stmt: Select,
    columns: Mapping[str, InstrumentedAttribute],
    sort_by: str,
    direction: str = "asc",
) -> Select:
    """Apply an allowlisted column ordering to a SELECT statement."""
    column = columns.get(sort_by)
    if column is None:
        raise ValueError(f"Unsupported sort column: {sort_by!r}")
    direction_key = direction.strip().lower()
    if direction_key not in SORT_DIRECTIONS:
        raise ValueError(f"Unsupported sort direction: {direction!r}")
    return stmt.order_by(SORT_DIRECTIONS[direction_key](column))
