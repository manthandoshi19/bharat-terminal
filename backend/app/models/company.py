from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import Exchange, enum_type

if TYPE_CHECKING:
    from app.models.news_filing import NewsFiling
    from app.models.price_alert import PriceAlert
    from app.models.price_history import PriceHistory
    from app.models.watchlist import WatchlistItem


class Company(TimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint(
            "symbol", "exchange", name="uq_companies_symbol_exchange"
        ),
        CheckConstraint("last_price > 0", name="last_price_positive"),
        CheckConstraint(
            "week_52_high IS NULL OR week_52_high > 0",
            name="week_52_high_positive",
        ),
        CheckConstraint(
            "week_52_low IS NULL OR week_52_low > 0",
            name="week_52_low_positive",
        ),
        CheckConstraint(
            "week_52_high IS NULL OR week_52_low IS NULL OR week_52_high >= week_52_low",
            name="week_52_high_low",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    exchange: Mapped[Exchange] = mapped_column(
        enum_type(Exchange, "exchange"), nullable=False, index=True
    )
    sector: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    industry: Mapped[str] = mapped_column(String(96), nullable=False)
    market_cap_cr: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    pe_ratio: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    pb_ratio: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    roe_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    dividend_yield_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    last_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    change_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0")
    )
    week_52_high: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    week_52_low: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    price_history: Mapped[list[PriceHistory]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="PriceHistory.trade_date",
    )
    watchlist_items: Mapped[list[WatchlistItem]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    price_alerts: Mapped[list[PriceAlert]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # Deleting a company keeps its news/filings; the FK is ON DELETE SET NULL.
    news_filings: Mapped[list[NewsFiling]] = relationship(
        back_populates="company",
        passive_deletes=True,
    )
