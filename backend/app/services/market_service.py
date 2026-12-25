from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.allowlists import (
    COMPANY_FILTER_COLUMNS,
    COMPANY_SORT_COLUMNS,
    SORT_DIRECTIONS,
    apply_ordering,
)
from app.models.company import Company
from app.models.enums import Exchange
from app.models.market_index import IndexHistory, MarketIndex
from app.models.price_history import PriceHistory
from app.schemas.company import CompanyScreenerItem, ScreenerResponse
from app.schemas.market import (
    IndexHistoryBar,
    IndexHistoryResponse,
    MarketDashboardResponse,
    MarketIndexSummary,
    MarketMover,
    SectorOverview,
)
from app.services.provenance import provenance_is_simulated
from app.services.quote_service import (
    LatestQuote,
    fetch_recent_closes,
    resolve_latest_quote,
)

_TWO_PLACES = Decimal("0.01")
_ZERO = Decimal("0")
_ONE_HUNDRED = Decimal("100")
_TOP_MOVERS_LIMIT = 5


class IndexNotFoundError(Exception):
    """Raised when a requested market index symbol does not exist."""


class InvalidScreenerQueryError(ValueError):
    """Raised when screener query parameters fail validation."""


def _as_decimal(value: Decimal | int | float | str | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _money(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def get_market_dashboard(db: Session) -> MarketDashboardResponse:
    companies = list(db.scalars(select(Company).order_by(Company.id.asc())).all())
    index_rows = list(
        db.scalars(select(MarketIndex).order_by(MarketIndex.id.asc())).all()
    )

    price_closes = fetch_recent_closes(
        db,
        history_model=PriceHistory,
        owner_column=PriceHistory.company_id,
    )
    index_closes = fetch_recent_closes(
        db,
        history_model=IndexHistory,
        owner_column=IndexHistory.index_id,
    )

    indices: list[MarketIndexSummary] = []
    index_quotes: list[bool] = []
    for index in index_rows:
        quote = resolve_latest_quote(
            stored_price=index.last_value,
            stored_change_pct=index.change_pct,
            stored_is_simulated=bool(index.is_simulated),
            recent_closes=index_closes.get(index.id, ()),
        )
        index_quotes.append(quote.is_simulated)
        indices.append(
            MarketIndexSummary(
                id=index.id,
                symbol=index.symbol,
                name=index.name,
                exchange=index.exchange,
                last_value=quote.price,
                change_pct=quote.change_pct,
                is_simulated=quote.is_simulated,
            )
        )

    movers: list[MarketMover] = []
    mover_quotes: list[bool] = []
    sector_totals: dict[str, dict[str, Any]] = {}

    for company in companies:
        quote = resolve_latest_quote(
            stored_price=company.last_price,
            stored_change_pct=company.change_pct,
            stored_is_simulated=bool(company.is_simulated),
            recent_closes=price_closes.get(company.id, ()),
        )
        mover_quotes.append(quote.is_simulated)
        change_pct = quote.change_pct

        movers.append(
            MarketMover(
                id=company.id,
                symbol=company.symbol,
                name=company.name,
                exchange=company.exchange,
                sector=company.sector,
                last_price=quote.price,
                change_pct=change_pct,
                is_simulated=quote.is_simulated,
            )
        )

        sector = sector_totals.setdefault(
            company.sector,
            {
                "company_count": 0,
                "total_market_cap_cr": _ZERO,
                "total_change_pct": _ZERO,
                "advancers": 0,
                "decliners": 0,
            },
        )
        sector["company_count"] += 1
        sector["total_market_cap_cr"] += _as_decimal(company.market_cap_cr) or _ZERO
        sector["total_change_pct"] += change_pct
        if change_pct > 0:
            sector["advancers"] += 1
        elif change_pct < 0:
            sector["decliners"] += 1

    sectors = [
        SectorOverview(
            sector=sector_name,
            company_count=values["company_count"],
            total_market_cap_cr=_money(values["total_market_cap_cr"]),
            avg_change_pct=_money(
                values["total_change_pct"] / Decimal(values["company_count"])
            ),
            advancers=values["advancers"],
            decliners=values["decliners"],
        )
        for sector_name, values in sorted(sector_totals.items())
    ]

    top_gainers = sorted(
        movers,
        key=lambda item: (-item.change_pct, item.symbol.upper(), item.id),
    )[:_TOP_MOVERS_LIMIT]
    top_losers = sorted(
        movers,
        key=lambda item: (item.change_pct, item.symbol.upper(), item.id),
    )[:_TOP_MOVERS_LIMIT]

    return MarketDashboardResponse(
        is_simulated=provenance_is_simulated(index_quotes, mover_quotes),
        indices=indices,
        sectors=sectors,
        top_gainers=top_gainers,
        top_losers=top_losers,
    )


def _index_summary(index: MarketIndex, quote: LatestQuote) -> MarketIndexSummary:
    return MarketIndexSummary(
        id=index.id,
        symbol=index.symbol,
        name=index.name,
        exchange=index.exchange,
        last_value=quote.price,
        change_pct=quote.change_pct,
        is_simulated=quote.is_simulated,
    )


def get_index_history(
    db: Session,
    *,
    symbol: str,
    days: int,
) -> IndexHistoryResponse:
    if days < 1 or days > 365:
        raise ValueError("days must be between 1 and 365")

    normalized_symbol = (symbol or "").strip().upper()
    if not normalized_symbol or len(normalized_symbol) > 24:
        raise IndexNotFoundError

    index = db.scalar(
        select(MarketIndex).where(
            func.upper(MarketIndex.symbol) == normalized_symbol
        )
    )
    if index is None:
        raise IndexNotFoundError

    rows = list(
        db.scalars(
            select(IndexHistory)
            .where(IndexHistory.index_id == index.id)
            .order_by(IndexHistory.trade_date.desc(), IndexHistory.id.desc())
            .limit(days)
        ).all()
    )
    rows.reverse()

    history = [
        IndexHistoryBar(
            date=row.trade_date,
            open=_money(_as_decimal(row.open) or _ZERO),
            high=_money(_as_decimal(row.high) or _ZERO),
            low=_money(_as_decimal(row.low) or _ZERO),
            close=_money(_as_decimal(row.close) or _ZERO),
        )
        for row in rows
    ]
    quote = resolve_latest_quote(
        stored_price=index.last_value,
        stored_change_pct=index.change_pct,
        stored_is_simulated=bool(index.is_simulated),
        recent_closes=fetch_recent_closes(
            db,
            history_model=IndexHistory,
            owner_column=IndexHistory.index_id,
            owner_ids=[index.id],
        ).get(index.id, ()),
    )

    return IndexHistoryResponse(
        is_simulated=provenance_is_simulated(rows, [quote.is_simulated]),
        index=_index_summary(index, quote),
        history=history,
    )


def _escape_like(term: str) -> str:
    return (
        term.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def _validate_optional_finite(name: str, value: Decimal | None) -> None:
    if value is not None and not value.is_finite():
        raise InvalidScreenerQueryError(f"{name} must be a finite number")


def screen_companies(
    db: Session,
    *,
    q: str | None = None,
    exchange: Exchange | None = None,
    sector: str | None = None,
    min_pe: Decimal | None = None,
    max_pe: Decimal | None = None,
    min_roe: Decimal | None = None,
    min_market_cap: Decimal | None = None,
    min_div_yield: Decimal | None = None,
    sort_by: str = "market_cap_cr",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> ScreenerResponse:
    if page < 1:
        raise InvalidScreenerQueryError("page must be at least 1")
    if page_size < 1 or page_size > 100:
        raise InvalidScreenerQueryError("page_size must be between 1 and 100")
    if sort_by not in COMPANY_SORT_COLUMNS:
        raise InvalidScreenerQueryError(f"Invalid sort_by: {sort_by!r}")
    if sort_dir.strip().lower() not in SORT_DIRECTIONS:
        raise InvalidScreenerQueryError(f"Invalid sort_dir: {sort_dir!r}")

    for name, value in (
        ("min_pe", min_pe),
        ("max_pe", max_pe),
        ("min_roe", min_roe),
        ("min_market_cap", min_market_cap),
        ("min_div_yield", min_div_yield),
    ):
        _validate_optional_finite(name, value)

    if min_pe is not None and max_pe is not None and min_pe > max_pe:
        raise InvalidScreenerQueryError("min_pe cannot be greater than max_pe")
    if min_market_cap is not None and min_market_cap < 0:
        raise InvalidScreenerQueryError("min_market_cap cannot be negative")
    if min_div_yield is not None and min_div_yield < 0:
        raise InvalidScreenerQueryError("min_div_yield cannot be negative")

    if exchange is not None and not isinstance(exchange, Exchange):
        try:
            exchange = Exchange(str(exchange).upper())
        except ValueError as exc:
            raise InvalidScreenerQueryError(f"Invalid exchange: {exchange!r}") from exc

    filters: list[Any] = []
    symbol_column = COMPANY_FILTER_COLUMNS["symbol"]

    if q is not None:
        search_term = q.strip()
        if search_term:
            pattern = f"%{_escape_like(search_term)}%"
            filters.append(
                or_(
                    symbol_column.ilike(pattern, escape="\\"),
                    Company.name.ilike(pattern, escape="\\"),
                )
            )

    if exchange is not None:
        filters.append(COMPANY_FILTER_COLUMNS["exchange"] == exchange)

    if sector is not None:
        sector_term = sector.strip()
        if sector_term:
            filters.append(COMPANY_FILTER_COLUMNS["sector"] == sector_term)

    if min_pe is not None:
        pe_column = COMPANY_FILTER_COLUMNS["pe_ratio"]
        filters.append(pe_column.is_not(None))
        filters.append(pe_column >= min_pe)

    if max_pe is not None:
        pe_column = COMPANY_FILTER_COLUMNS["pe_ratio"]
        filters.append(pe_column.is_not(None))
        filters.append(pe_column <= max_pe)

    if min_roe is not None:
        roe_column = COMPANY_FILTER_COLUMNS["roe_pct"]
        filters.append(roe_column.is_not(None))
        filters.append(roe_column >= min_roe)

    if min_market_cap is not None:
        filters.append(COMPANY_FILTER_COLUMNS["market_cap_cr"] >= min_market_cap)

    if min_div_yield is not None:
        div_column = COMPANY_FILTER_COLUMNS["dividend_yield_pct"]
        filters.append(div_column.is_not(None))
        filters.append(div_column >= min_div_yield)

    count_stmt = select(func.count()).select_from(Company)
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    items_stmt = select(Company)
    if filters:
        items_stmt = items_stmt.where(*filters)
    items_stmt = apply_ordering(
        items_stmt,
        COMPANY_SORT_COLUMNS,
        sort_by,
        sort_dir,
    )
    items_stmt = items_stmt.order_by(Company.id.asc())
    items_stmt = items_stmt.offset((page - 1) * page_size).limit(page_size)

    companies = list(db.scalars(items_stmt).all())
    price_closes = fetch_recent_closes(
        db,
        history_model=PriceHistory,
        owner_column=PriceHistory.company_id,
        owner_ids=[company.id for company in companies],
    )
    items: list[CompanyScreenerItem] = []
    for company in companies:
        quote = resolve_latest_quote(
            stored_price=company.last_price,
            stored_change_pct=company.change_pct,
            stored_is_simulated=bool(company.is_simulated),
            recent_closes=price_closes.get(company.id, ()),
        )
        item = CompanyScreenerItem.model_validate(company)
        items.append(
            item.model_copy(
                update={
                    "last_price": quote.price,
                    "change_pct": quote.change_pct,
                    "is_simulated": quote.is_simulated,
                }
            )
        )

    return ScreenerResponse(
        is_simulated=provenance_is_simulated(
            [item.is_simulated for item in items]
        ),
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )
