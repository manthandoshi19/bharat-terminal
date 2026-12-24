from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Numeric,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.company import Company


class PriceHistory(TimestampMixin, Base):
    __tablename__ = "price_history"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "trade_date", name="uq_price_history_company_date"
        ),
        CheckConstraint("open > 0", name="open_positive"),
        CheckConstraint("high > 0", name="high_positive"),
        CheckConstraint("low > 0", name="low_positive"),
        CheckConstraint("close > 0", name="close_positive"),
        CheckConstraint("high >= low", name="high_low"),
        CheckConstraint("high >= open", name="high_open"),
        CheckConstraint("high >= close", name="high_close"),
        CheckConstraint("low <= open", name="low_open"),
        CheckConstraint("low <= close", name="low_close"),
        CheckConstraint("volume >= 0", name="volume_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    volume: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    company: Mapped[Company] = relationship(back_populates="price_history")
