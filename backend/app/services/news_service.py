from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.allowlists import (
    NEWS_FILTER_COLUMNS,
    NEWS_SORT_COLUMNS,
    SORT_DIRECTIONS,
    apply_ordering,
)
from app.models.company import Company
from app.models.enums import NewsCategory
from app.models.news_filing import NewsFiling
from app.schemas.news import (
    NewsCompanySummary,
    NewsItemResponse,
    NewsListResponse,
)


class InvalidNewsQueryError(ValueError):
    """Raised when news listing query parameters fail validation."""


class NewsNotFoundError(Exception):
    """Raised when a requested news or filing record does not exist."""


def _escape_like(term: str) -> str:
    return (
        term.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def _to_news_response(
    record: NewsFiling,
    company: Company | None,
) -> NewsItemResponse:
    company_summary = None
    if company is not None:
        company_summary = NewsCompanySummary(
            id=company.id,
            symbol=company.symbol,
            name=company.name,
            exchange=company.exchange,
        )
    return NewsItemResponse(
        id=record.id,
        headline=record.title,
        summary=record.summary,
        category=record.category,
        source=record.source,
        published_at=record.published_at,
        company_id=record.company_id,
        company=company_summary,
        is_simulated=bool(record.is_simulated),
    )


def list_news(
    db: Session,
    *,
    q: str | None = None,
    category: NewsCategory | None = None,
    company_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
    sort_dir: str = "desc",
) -> NewsListResponse:
    if page < 1:
        raise InvalidNewsQueryError("page must be at least 1")
    if page_size < 1 or page_size > 100:
        raise InvalidNewsQueryError("page_size must be between 1 and 100")
    if company_id is not None and company_id < 1:
        raise InvalidNewsQueryError("company_id must be a positive integer")

    direction = sort_dir.strip().lower()
    if direction not in SORT_DIRECTIONS:
        raise InvalidNewsQueryError(f"Invalid sort_dir: {sort_dir!r}")

    if category is not None and not isinstance(category, NewsCategory):
        try:
            category = NewsCategory(str(category).upper())
        except ValueError as exc:
            raise InvalidNewsQueryError(f"Invalid category: {category!r}") from exc

    filters = []

    if q is not None:
        search_term = q.strip()
        if search_term:
            pattern = f"%{_escape_like(search_term)}%"
            filters.append(
                or_(
                    NewsFiling.title.ilike(pattern, escape="\\"),
                    NewsFiling.summary.ilike(pattern, escape="\\"),
                )
            )

    if category is not None:
        filters.append(NEWS_FILTER_COLUMNS["category"] == category)

    if company_id is not None:
        filters.append(NEWS_FILTER_COLUMNS["company_id"] == company_id)

    count_stmt = select(func.count()).select_from(NewsFiling)
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    items_stmt = select(NewsFiling, Company).outerjoin(
        Company, NewsFiling.company_id == Company.id
    )
    if filters:
        items_stmt = items_stmt.where(*filters)
    items_stmt = apply_ordering(
        items_stmt,
        NEWS_SORT_COLUMNS,
        "published_at",
        direction,
    )
    items_stmt = items_stmt.order_by(
        SORT_DIRECTIONS[direction](NewsFiling.id)
    )
    items_stmt = items_stmt.offset((page - 1) * page_size).limit(page_size)

    rows = db.execute(items_stmt).all()
    items = [_to_news_response(record, company) for record, company in rows]

    # The envelope is simulated only when this page returned records and every
    # returned record is marked simulated. An empty page has no returned
    # content to classify, so it is not labelled as simulated.
    envelope_is_simulated = bool(items) and all(
        item.is_simulated for item in items
    )

    return NewsListResponse(
        is_simulated=envelope_is_simulated,
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )


def get_news_detail(
    db: Session,
    *,
    news_id: int,
) -> NewsItemResponse:
    row = db.execute(
        select(NewsFiling, Company)
        .outerjoin(Company, NewsFiling.company_id == Company.id)
        .where(NewsFiling.id == news_id)
    ).one_or_none()
    if row is None:
        raise NewsNotFoundError
    record, company = row
    return _to_news_response(record, company)
