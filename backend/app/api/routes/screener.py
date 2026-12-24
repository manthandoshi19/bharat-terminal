from __future__ import annotations

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.enums import Exchange
from app.models.user import User
from app.schemas.company import ScreenerResponse
from app.services.market_service import (
    InvalidScreenerQueryError,
    screen_companies,
)

router = APIRouter(tags=["screener"])


@router.get("/screener", response_model=ScreenerResponse)
def screener(
    q: str | None = Query(default=None, max_length=160),
    exchange: Exchange | None = Query(default=None),
    sector: str | None = Query(default=None, max_length=64),
    min_pe: Decimal | None = Query(default=None),
    max_pe: Decimal | None = Query(default=None),
    min_roe: Decimal | None = Query(default=None),
    min_market_cap: Decimal | None = Query(default=None),
    min_div_yield: Decimal | None = Query(default=None),
    sort_by: str = Query(default="market_cap_cr", max_length=64),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScreenerResponse:
    try:
        return screen_companies(
            db,
            q=q,
            exchange=exchange,
            sector=sector,
            min_pe=min_pe,
            max_pe=max_pe,
            min_roe=min_roe,
            min_market_cap=min_market_cap,
            min_div_yield=min_div_yield,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
        )
    except InvalidScreenerQueryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
