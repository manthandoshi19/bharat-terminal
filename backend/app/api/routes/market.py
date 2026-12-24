from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.market import IndexHistoryResponse, MarketDashboardResponse
from app.services.market_service import (
    IndexNotFoundError,
    get_index_history,
    get_market_dashboard,
)

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/dashboard", response_model=MarketDashboardResponse)
def market_dashboard(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MarketDashboardResponse:
    return get_market_dashboard(db)


@router.get(
    "/indices/{symbol}/history",
    response_model=IndexHistoryResponse,
)
def index_history(
    symbol: str,
    days: int = Query(default=90, ge=1, le=365),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndexHistoryResponse:
    try:
        return get_index_history(db, symbol=symbol, days=days)
    except IndexNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Index not found",
        ) from None
