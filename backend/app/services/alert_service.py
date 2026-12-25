from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import ownership
from app.db.transaction import session_transaction
from app.models.company import Company
from app.models.enums import AlertCondition
from app.models.price_alert import PriceAlert
from app.models.price_history import PriceHistory
from app.schemas.alert import (
    PriceAlertResponse,
    validate_target_price,
)
from app.services.quote_service import (
    LatestQuote,
    fetch_recent_closes,
    resolve_latest_quote,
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
    quote: LatestQuote,
) -> PriceAlertResponse:
    return PriceAlertResponse(
        id=alert.id,
        company_id=company.id,
        symbol=company.symbol,
        name=company.name,
        exchange=company.exchange,
        last_price=quote.price,
        change_pct=quote.change_pct,
        condition=alert.condition,
        target_price=alert.target_price,
        is_active=alert.is_active,
        is_triggered=alert.is_triggered,
        triggered_at=alert.triggered_at,
        created_at=alert.created_at,
        updated_at=alert.updated_at,
        is_simulated=quote.is_simulated,
    )


def _company_quote(db: Session, company: Company) -> LatestQuote:
    return resolve_latest_quote(
        stored_price=company.last_price,
        stored_change_pct=company.change_pct,
        stored_is_simulated=bool(company.is_simulated),
        recent_closes=fetch_recent_closes(
            db,
            history_model=PriceHistory,
            owner_column=PriceHistory.company_id,
            owner_ids=[company.id],
        ).get(company.id, ()),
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
    price_closes = fetch_recent_closes(
        db,
        history_model=PriceHistory,
        owner_column=PriceHistory.company_id,
        owner_ids=[company.id for _, company in rows],
    )
    responses: list[PriceAlertResponse] = []
    for alert, company in rows:
        quote = resolve_latest_quote(
            stored_price=company.last_price,
            stored_change_pct=company.change_pct,
            stored_is_simulated=bool(company.is_simulated),
            recent_closes=price_closes.get(company.id, ()),
        )
        responses.append(_to_alert_response(alert, company, quote))
    return responses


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
        with session_transaction(db):
            db.add(alert)
            db.flush()
            response = _to_alert_response(
                alert, company, _company_quote(db, company)
            )
    except IntegrityError as exc:
        raise InvalidAlertError("Alert could not be created") from exc

    return response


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

    new_target_price: Decimal | None = None
    new_condition: AlertCondition | None = None
    new_is_active: bool | None = None

    if "target_price" in updates:
        raw_price = updates["target_price"]
        if not isinstance(raw_price, Decimal):
            raise InvalidAlertError("target_price must be a decimal number")
        try:
            new_target_price = validate_target_price(raw_price)
        except ValueError as exc:
            raise InvalidAlertError(str(exc)) from exc

    if "condition" in updates:
        condition = updates["condition"]
        if not isinstance(condition, AlertCondition):
            raise InvalidAlertError("Invalid alert condition")
        new_condition = condition

    if "is_active" in updates:
        is_active = updates["is_active"]
        if not isinstance(is_active, bool):
            raise InvalidAlertError("is_active must be a boolean")
        new_is_active = is_active

    company = db.get(Company, alert.company_id)
    if company is None:
        raise AlertCompanyNotFoundError

    try:
        with session_transaction(db):
            if new_target_price is not None:
                alert.target_price = new_target_price
            if new_condition is not None:
                alert.condition = new_condition
            if new_is_active is not None:
                alert.is_active = new_is_active
            db.flush()
            response = _to_alert_response(
                alert, company, _company_quote(db, company)
            )
    except IntegrityError as exc:
        raise InvalidAlertError("Alert could not be updated") from exc

    return response


def delete_user_alert(
    db: Session,
    *,
    user_id: int,
    alert_id: int,
) -> None:
    alert = ownership.get_price_alert(db, user_id, alert_id)
    if alert is None:
        raise AlertNotFoundError
    with session_transaction(db):
        db.delete(alert)
