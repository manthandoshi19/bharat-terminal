from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.storage import StorageRoute
from app.models.user import User
from app.schemas.alert import (
    PriceAlertCreate,
    PriceAlertResponse,
    PriceAlertUpdate,
)
from app.services.alert_service import (
    AlertCompanyNotFoundError,
    AlertNotFoundError,
    InvalidAlertError,
    create_user_alert,
    delete_user_alert,
    list_user_alerts,
    update_user_alert,
)

router = APIRouter(prefix="/alerts", tags=["alerts"], route_class=StorageRoute)


def _alert_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Alert not found",
    )


@router.get("", response_model=list[PriceAlertResponse])
def get_alerts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PriceAlertResponse]:
    return list_user_alerts(db, user_id=current_user.id)


@router.post(
    "",
    response_model=PriceAlertResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_alert(
    payload: PriceAlertCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PriceAlertResponse:
    try:
        return create_user_alert(
            db,
            user_id=current_user.id,
            company_id=payload.company_id,
            condition=payload.condition,
            target_price=payload.target_price,
            is_active=payload.is_active,
        )
    except AlertCompanyNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found",
        ) from None
    except InvalidAlertError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None


@router.patch("/{alert_id}", response_model=PriceAlertResponse)
def update_alert(
    alert_id: int,
    payload: PriceAlertUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PriceAlertResponse:
    try:
        return update_user_alert(
            db,
            user_id=current_user.id,
            alert_id=alert_id,
            updates=payload.model_dump(exclude_unset=True),
        )
    except AlertNotFoundError:
        raise _alert_not_found() from None
    except AlertCompanyNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found",
        ) from None
    except InvalidAlertError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None


@router.delete(
    "/{alert_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_alert(
    alert_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    try:
        delete_user_alert(
            db,
            user_id=current_user.id,
            alert_id=alert_id,
        )
    except AlertNotFoundError:
        raise _alert_not_found() from None
