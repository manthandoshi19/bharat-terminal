from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Exchange


class CompanyScreenerItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    name: str
    exchange: Exchange
    sector: str
    industry: str
    market_cap_cr: Decimal
    pe_ratio: Decimal | None
    pb_ratio: Decimal | None
    roe_pct: Decimal | None
    dividend_yield_pct: Decimal | None
    last_price: Decimal
    change_pct: Decimal
    week_52_high: Decimal | None
    week_52_low: Decimal | None
    is_simulated: bool


class ScreenerResponse(BaseModel):
    is_simulated: bool = True
    total: int
    page: int
    page_size: int
    items: list[CompanyScreenerItem]


class CompanyProfileResponse(BaseModel):
    is_simulated: bool = True
    id: int
    symbol: str
    name: str
    exchange: Exchange
    sector: str
    industry: str
    description: str | None = None
    website: str | None = None
    market_cap_cr: Decimal
    pe_ratio: Decimal | None
    pb_ratio: Decimal | None
    roe_pct: Decimal | None
    dividend_yield_pct: Decimal | None
    last_price: Decimal
    change_pct: Decimal
    week_52_high: Decimal | None
    week_52_low: Decimal | None


class CompanyHistoryBar(BaseModel):
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


class CompanyHistoryResponse(BaseModel):
    is_simulated: bool = True
    company: CompanyProfileResponse
    history: list[CompanyHistoryBar] = Field(default_factory=list)
