from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import Exchange


class _WatchlistNamePayload(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class WatchlistCreate(_WatchlistNamePayload):
    pass


class WatchlistUpdate(_WatchlistNamePayload):
    pass


class WatchlistResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime
    company_count: int


class WatchlistItemCreate(BaseModel):
    company_id: int


class WatchlistItemResponse(BaseModel):
    id: int
    watchlist_id: int
    company_id: int
    symbol: str
    name: str
    exchange: Exchange
    last_price: Decimal
    change_pct: Decimal
    added_at: datetime
    is_simulated: bool = True
