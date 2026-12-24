from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.enums import Exchange
from app.models.user import User
from app.schemas.company import CompanyHistoryResponse, CompanyProfileResponse
from app.services.company_service import (
    AmbiguousCompanySymbolError,
    CompanyNotFoundError,
    get_company_history,
    get_company_profile,
)

router = APIRouter(prefix="/companies", tags=["companies"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Company not found",
    )


def _ambiguous() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Multiple companies match this symbol; specify exchange",
    )


@router.get("/{symbol}", response_model=CompanyProfileResponse)
def company_profile(
    symbol: str,
    exchange: Exchange | None = Query(default=None),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyProfileResponse:
    try:
        return get_company_profile(db, symbol=symbol, exchange=exchange)
    except CompanyNotFoundError:
        raise _not_found() from None
    except AmbiguousCompanySymbolError:
        raise _ambiguous() from None


@router.get("/{symbol}/history", response_model=CompanyHistoryResponse)
def company_history(
    symbol: str,
    days: int = Query(default=90, ge=1, le=365),
    exchange: Exchange | None = Query(default=None),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyHistoryResponse:
    try:
        return get_company_history(
            db,
            symbol=symbol,
            days=days,
            exchange=exchange,
        )
    except CompanyNotFoundError:
        raise _not_found() from None
    except AmbiguousCompanySymbolError:
        raise _ambiguous() from None
