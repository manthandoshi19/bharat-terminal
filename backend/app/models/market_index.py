from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import Exchange, enum_type


class MarketIndex(TimestampMixin, Base):
    """SIMULATED market index master (NIFTY 50, SENSEX, NIFTY BANK, INDIA VIX)."""

    __tablename__ = "market_indices"
    __table_args__ = (
        CheckConstraint("last_value > 0", name="last_value_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    exchange: Mapped[Exchange] = mapped_column(
        enum_type(Exchange, "exchange"), nullable=False, index=True
    )
    last_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    change_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0")
    )
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    history: Mapped[list[IndexHistory]] = relationship(
        back_populates="market_index",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="IndexHistory.trade_date",
    )


class IndexHistory(TimestampMixin, Base):
    """SIMULATED daily OHLC history for a market index."""

    __tablename__ = "index_history"
    __table_args__ = (
        UniqueConstraint("index_id", "trade_date", name="uq_index_history_index_date"),
        CheckConstraint("open > 0", name="open_positive"),
        CheckConstraint("high > 0", name="high_positive"),
        CheckConstraint("low > 0", name="low_positive"),
        CheckConstraint("close > 0", name="close_positive"),
        CheckConstraint("high >= low", name="high_low"),
        CheckConstraint("high >= open", name="high_open"),
        CheckConstraint("high >= close", name="high_close"),
        CheckConstraint("low <= open", name="low_open"),
        CheckConstraint("low <= close", name="low_close"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    index_id: Mapped[int] = mapped_column(
        ForeignKey("market_indices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    market_index: Mapped[MarketIndex] = relationship(back_populates="history")
