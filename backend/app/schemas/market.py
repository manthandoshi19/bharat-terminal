from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Exchange


class MarketIndexSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    name: str
    exchange: Exchange
    last_value: Decimal
    change_pct: Decimal
    is_simulated: bool


class SectorOverview(BaseModel):
    sector: str
    company_count: int
    total_market_cap_cr: Decimal
    avg_change_pct: Decimal
    advancers: int
    decliners: int


class MarketMover(BaseModel):
    id: int
    symbol: str
    name: str
    exchange: Exchange
    sector: str
    last_price: Decimal
    change_pct: Decimal
    is_simulated: bool


class MarketDashboardResponse(BaseModel):
    is_simulated: bool = True
    indices: list[MarketIndexSummary]
    sectors: list[SectorOverview] = Field(default_factory=list)
    top_gainers: list[MarketMover] = Field(default_factory=list)
    top_losers: list[MarketMover] = Field(default_factory=list)


class IndexHistoryBar(BaseModel):
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


class IndexHistoryResponse(BaseModel):
    is_simulated: bool = True
    index: MarketIndexSummary
    history: list[IndexHistoryBar] = Field(default_factory=list)
