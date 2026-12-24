from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.enums import Exchange
from app.models.price_history import PriceHistory
from app.schemas.company import (
    CompanyHistoryBar,
    CompanyHistoryResponse,
    CompanyProfileResponse,
)

_TWO_PLACES = Decimal("0.01")


class CompanyNotFoundError(Exception):
    """Raised when no company matches the requested symbol/exchange."""


class AmbiguousCompanySymbolError(Exception):
    """Raised when a symbol matches multiple companies across exchanges."""


def _as_decimal(value: Decimal | int | float | str | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _money(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _optional_money(value: Decimal | None) -> Decimal | None:
    decimal_value = _as_decimal(value)
    return _money(decimal_value) if decimal_value is not None else None


def _resolve_company(
    db: Session,
    *,
    symbol: str,
    exchange: Exchange | None,
) -> Company:
    normalized_symbol = (symbol or "").strip().upper()
    if not normalized_symbol or len(normalized_symbol) > 24:
        raise CompanyNotFoundError

    stmt = select(Company).where(func.upper(Company.symbol) == normalized_symbol)
    if exchange is not None:
        stmt = stmt.where(Company.exchange == exchange)
    matches = list(db.scalars(stmt.order_by(Company.id.asc())).all())

    if not matches:
        raise CompanyNotFoundError
    if len(matches) > 1:
        raise AmbiguousCompanySymbolError
    return matches[0]


def _profile_from_model(company: Company) -> CompanyProfileResponse:
    return CompanyProfileResponse(
        is_simulated=True,
        id=company.id,
        symbol=company.symbol,
        name=company.name,
        exchange=company.exchange,
        sector=company.sector,
        industry=company.industry,
        # The current Company model has no description/website columns.
        description=None,
        website=None,
        market_cap_cr=_money(_as_decimal(company.market_cap_cr) or Decimal("0")),
        pe_ratio=_optional_money(company.pe_ratio),
        pb_ratio=_optional_money(company.pb_ratio),
        roe_pct=_optional_money(company.roe_pct),
        dividend_yield_pct=_optional_money(company.dividend_yield_pct),
        last_price=_money(_as_decimal(company.last_price) or Decimal("0")),
        change_pct=_money(_as_decimal(company.change_pct) or Decimal("0")),
        week_52_high=_optional_money(company.week_52_high),
        week_52_low=_optional_money(company.week_52_low),
    )


def get_company_profile(
    db: Session,
    *,
    symbol: str,
    exchange: Exchange | None = None,
) -> CompanyProfileResponse:
    company = _resolve_company(db, symbol=symbol, exchange=exchange)
    return _profile_from_model(company)


def get_company_history(
    db: Session,
    *,
    symbol: str,
    days: int,
    exchange: Exchange | None = None,
) -> CompanyHistoryResponse:
    if days < 1 or days > 365:
        raise ValueError("days must be between 1 and 365")

    company = _resolve_company(db, symbol=symbol, exchange=exchange)

    rows = list(
        db.scalars(
            select(PriceHistory)
            .where(PriceHistory.company_id == company.id)
            .order_by(PriceHistory.trade_date.desc(), PriceHistory.id.desc())
            .limit(days)
        ).all()
    )
    rows.reverse()

    history = [
        CompanyHistoryBar(
            date=row.trade_date,
            open=_money(_as_decimal(row.open) or Decimal("0")),
            high=_money(_as_decimal(row.high) or Decimal("0")),
            low=_money(_as_decimal(row.low) or Decimal("0")),
            close=_money(_as_decimal(row.close) or Decimal("0")),
            volume=row.volume,
        )
        for row in rows
    ]

    return CompanyHistoryResponse(
        is_simulated=True,
        company=_profile_from_model(company),
        history=history,
    )
