from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import AlertCondition, Exchange

_CENT = Decimal("0.01")
_MAX_TARGET_PRICE = Decimal("9999999999.99")


def validate_target_price(value: Decimal) -> Decimal:
    """Ensure a target price is finite, positive, and fits the DB column."""
    if not value.is_finite():
        raise ValueError("target_price must be a finite number")
    if value <= 0:
        raise ValueError("target_price must be positive")
    if value > _MAX_TARGET_PRICE:
        raise ValueError("target_price is too large")
    quantized = value.quantize(_CENT, rounding=ROUND_HALF_UP)
    if quantized <= 0:
        raise ValueError("target_price must be at least 0.01")
    return quantized


class PriceAlertCreate(BaseModel):
    company_id: int
    condition: AlertCondition
    target_price: Decimal
    is_active: bool = True

    @field_validator("target_price")
    @classmethod
    def _target_price(cls, value: Decimal) -> Decimal:
        return validate_target_price(value)


class PriceAlertUpdate(BaseModel):
    target_price: Decimal | None = None
    condition: AlertCondition | None = None
    is_active: bool | None = None

    @field_validator("target_price")
    @classmethod
    def _target_price(cls, value: Decimal | None) -> Decimal:
        if value is None:
            raise ValueError("target_price cannot be null")
        return validate_target_price(value)

    @field_validator("condition")
    @classmethod
    def _condition(cls, value: AlertCondition | None) -> AlertCondition:
        if value is None:
            raise ValueError("condition cannot be null")
        return value

    @field_validator("is_active")
    @classmethod
    def _is_active(cls, value: bool | None) -> bool:
        if value is None:
            raise ValueError("is_active cannot be null")
        return value


class PriceAlertResponse(BaseModel):
    id: int
    company_id: int
    symbol: str
    name: str
    exchange: Exchange
    last_price: Decimal
    change_pct: Decimal
    condition: AlertCondition = Field(description="ABOVE or BELOW")
    target_price: Decimal
    is_active: bool
    is_triggered: bool
    triggered_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_simulated: bool = True
