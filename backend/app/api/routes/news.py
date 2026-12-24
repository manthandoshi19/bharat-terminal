from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.enums import NewsCategory
from app.models.user import User
from app.schemas.news import NewsItemResponse, NewsListResponse
from app.services.news_service import (
    InvalidNewsQueryError,
    NewsNotFoundError,
    get_news_detail,
    list_news,
)

router = APIRouter(prefix="/news", tags=["news"])


@router.get("", response_model=NewsListResponse)
def get_news_list(
    q: str | None = Query(default=None, max_length=240),
    category: NewsCategory | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NewsListResponse:
    try:
        return list_news(
            db,
            q=q,
            category=category,
            company_id=company_id,
            page=page,
            page_size=page_size,
            sort_dir=sort_dir,
        )
    except InvalidNewsQueryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None


@router.get("/{news_id}", response_model=NewsItemResponse)
def get_single_news(
    news_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NewsItemResponse:
    try:
        return get_news_detail(db, news_id=news_id)
    except NewsNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="News item not found",
        ) from None
