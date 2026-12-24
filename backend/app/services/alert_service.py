from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import ownership
from app.models.company import Company
from app.models.enums import AlertCondition
from app.models.price_alert import PriceAlert
from app.schemas.alert import (
    PriceAlertResponse,
    validate_target_price,
)


class AlertNotFoundError(Exception):
    """Raised when an alert is missing or not owned by the current user."""


class AlertCompanyNotFoundError(Exception):
    """Raised when an alert references a company ID that does not exist."""


class InvalidAlertError(ValueError):
    """Raised when alert fields fail service-level validation."""


def _to_alert_response(
    alert: PriceAlert,
    company: Company,
) -> PriceAlertResponse:
    return PriceAlertResponse(
        id=alert.id,
        company_id=company.id,
        symbol=company.symbol,
        name=company.name,
        exchange=company.exchange,
        last_price=company.last_price,
        change_pct=company.change_pct,
        condition=alert.condition,
        target_price=alert.target_price,
        is_active=alert.is_active,
        is_triggered=alert.is_triggered,
        triggered_at=alert.triggered_at,
        created_at=alert.created_at,
        updated_at=alert.updated_at,
        is_simulated=True,
    )


def list_user_alerts(
    db: Session,
    *,
    user_id: int,
) -> list[PriceAlertResponse]:
    rows = db.execute(
        select(PriceAlert, Company)
        .join(Company, PriceAlert.company_id == Company.id)
        .where(PriceAlert.user_id == user_id)
        .order_by(PriceAlert.id.asc())
    ).all()
    return [_to_alert_response(alert, company) for alert, company in rows]


def create_user_alert(
    db: Session,
    *,
    user_id: int,
    company_id: int,
    condition: AlertCondition,
    target_price: Decimal,
    is_active: bool = True,
) -> PriceAlertResponse:
    company = db.get(Company, company_id)
    if company is None:
        raise AlertCompanyNotFoundError
    if not isinstance(condition, AlertCondition):
        raise InvalidAlertError("Invalid alert condition")
    try:
        normalized_price = validate_target_price(target_price)
    except ValueError as exc:
        raise InvalidAlertError(str(exc)) from exc

    alert = PriceAlert(
        user_id=user_id,
        company_id=company.id,
        condition=condition,
        target_price=normalized_price,
        is_active=is_active,
        is_triggered=False,
        triggered_at=None,
    )
    try:
        db.add(alert)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvalidAlertError("Alert could not be created") from exc

    db.refresh(alert)
    return _to_alert_response(alert, company)


def update_user_alert(
    db: Session,
    *,
    user_id: int,
    alert_id: int,
    updates: dict[str, Any],
) -> PriceAlertResponse:
    alert = ownership.get_price_alert(db, user_id, alert_id)
    if alert is None:
        raise AlertNotFoundError

    allowed_fields = {"target_price", "condition", "is_active"}
    if not set(updates).issubset(allowed_fields):
        raise InvalidAlertError("Unsupported alert field")

    if "target_price" in updates:
        raw_price = updates["target_price"]
        if not isinstance(raw_price, Decimal):
            raise InvalidAlertError("target_price must be a decimal number")
        try:
            alert.target_price = validate_target_price(raw_price)
        except ValueError as exc:
            raise InvalidAlertError(str(exc)) from exc

    if "condition" in updates:
        condition = updates["condition"]
        if not isinstance(condition, AlertCondition):
            raise InvalidAlertError("Invalid alert condition")
        alert.condition = condition

    if "is_active" in updates:
        is_active = updates["is_active"]
        if not isinstance(is_active, bool):
            raise InvalidAlertError("is_active must be a boolean")
        alert.is_active = is_active

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise InvalidAlertError("Alert could not be updated") from exc

    db.refresh(alert)
    company = db.get(Company, alert.company_id)
    if company is None:
        raise AlertCompanyNotFoundError
    return _to_alert_response(alert, company)


def delete_user_alert(
    db: Session,
    *,
    user_id: int,
    alert_id: int,
) -> None:
    alert = ownership.get_price_alert(db, user_id, alert_id)
    if alert is None:
        raise AlertNotFoundError
    db.delete(alert)
    db.commit()
