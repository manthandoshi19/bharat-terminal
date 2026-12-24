from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Exchange, NewsCategory


class NewsCompanySummary(BaseModel):
    id: int
    symbol: str
    name: str
    exchange: Exchange


class NewsItemResponse(BaseModel):
    id: int
    headline: str
    summary: str
    category: NewsCategory
    source: str
    published_at: datetime
    company_id: int | None
    company: NewsCompanySummary | None
    is_simulated: bool


class NewsListResponse(BaseModel):
    is_simulated: bool = True
    total: int
    page: int
    page_size: int
    items: list[NewsItemResponse] = Field(default_factory=list)
