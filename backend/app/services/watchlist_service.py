from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import ownership
from app.db.transaction import session_transaction
from app.models.company import Company
from app.models.price_history import PriceHistory
from app.models.watchlist import Watchlist, WatchlistItem
from app.schemas.watchlist import (
    WatchlistItemResponse,
    WatchlistResponse,
)
from app.services.quote_service import (
    LatestQuote,
    fetch_recent_closes,
    resolve_latest_quote,
)

_MAX_WATCHLIST_NAME_LENGTH = 80


class InvalidWatchlistNameError(ValueError):
    """Raised when a watchlist name is blank or exceeds the column limit."""


class WatchlistNotFoundError(Exception):
    """Raised when a watchlist is missing or not owned by the current user."""


class WatchlistNameConflictError(Exception):
    """Raised when the user already has a watchlist with the same name."""


class WatchlistCompanyNotFoundError(Exception):
    """Raised when adding a company ID that does not exist."""


class DuplicateWatchlistItemError(Exception):
    """Raised when the company is already in the watchlist."""


class WatchlistItemNotFoundError(Exception):
    """Raised when an item is missing or outside the owned watchlist."""


def _normalize_name(name: str) -> str:
    if not isinstance(name, str):
        raise InvalidWatchlistNameError("Watchlist name must be a string")
    normalized = name.strip()
    if not normalized:
        raise InvalidWatchlistNameError("Watchlist name must not be blank")
    if len(normalized) > _MAX_WATCHLIST_NAME_LENGTH:
        raise InvalidWatchlistNameError(
            f"Watchlist name must be at most {_MAX_WATCHLIST_NAME_LENGTH} characters"
        )
    return normalized


def _company_count(db: Session, watchlist_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(WatchlistItem.id)).where(
                WatchlistItem.watchlist_id == watchlist_id
            )
        )
        or 0
    )


def _to_watchlist_response(
    db: Session, watchlist: Watchlist
) -> WatchlistResponse:
    return WatchlistResponse(
        id=watchlist.id,
        name=watchlist.name,
        created_at=watchlist.created_at,
        company_count=_company_count(db, watchlist.id),
    )


def _to_item_response(
    item: WatchlistItem,
    company: Company,
    quote: LatestQuote,
) -> WatchlistItemResponse:
    return WatchlistItemResponse(
        id=item.id,
        watchlist_id=item.watchlist_id,
        company_id=company.id,
        symbol=company.symbol,
        name=company.name,
        exchange=company.exchange,
        last_price=quote.price,
        change_pct=quote.change_pct,
        added_at=item.added_at,
        is_simulated=quote.is_simulated,
    )


def list_user_watchlists(
    db: Session,
    *,
    user_id: int,
) -> list[WatchlistResponse]:
    rows = db.execute(
        select(Watchlist, func.count(WatchlistItem.id))
        .outerjoin(
            WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id
        )
        .where(Watchlist.user_id == user_id)
        .group_by(Watchlist.id)
        .order_by(Watchlist.id.asc())
    ).all()
    return [
        WatchlistResponse(
            id=watchlist.id,
            name=watchlist.name,
            created_at=watchlist.created_at,
            company_count=int(item_count),
        )
        for watchlist, item_count in rows
    ]


def create_user_watchlist(
    db: Session,
    *,
    user_id: int,
    name: str,
) -> WatchlistResponse:
    normalized_name = _normalize_name(name)
    existing = db.scalar(
        select(Watchlist.id).where(
            Watchlist.user_id == user_id,
            Watchlist.name == normalized_name,
        )
    )
    if existing is not None:
        raise WatchlistNameConflictError

    watchlist = Watchlist(user_id=user_id, name=normalized_name)
    try:
        with session_transaction(db):
            db.add(watchlist)
            db.flush()
            response = _to_watchlist_response(db, watchlist)
    except IntegrityError as exc:
        raise WatchlistNameConflictError from exc

    return response


def rename_user_watchlist(
    db: Session,
    *,
    user_id: int,
    watchlist_id: int,
    name: str,
) -> WatchlistResponse:
    normalized_name = _normalize_name(name)
    watchlist = ownership.get_watchlist(db, user_id, watchlist_id)
    if watchlist is None:
        raise WatchlistNotFoundError

    conflict = db.scalar(
        select(Watchlist.id).where(
            Watchlist.user_id == user_id,
            Watchlist.name == normalized_name,
            Watchlist.id != watchlist.id,
        )
    )
    if conflict is not None:
        raise WatchlistNameConflictError

    try:
        with session_transaction(db):
            watchlist.name = normalized_name
            db.flush()
            response = _to_watchlist_response(db, watchlist)
    except IntegrityError as exc:
        raise WatchlistNameConflictError from exc

    return response


def delete_user_watchlist(
    db: Session,
    *,
    user_id: int,
    watchlist_id: int,
) -> None:
    watchlist = ownership.get_watchlist(db, user_id, watchlist_id)
    if watchlist is None:
        raise WatchlistNotFoundError
    with session_transaction(db):
        db.delete(watchlist)


def list_owned_watchlist_items(
    db: Session,
    *,
    user_id: int,
    watchlist_id: int,
) -> list[WatchlistItemResponse]:
    watchlist = ownership.get_watchlist(db, user_id, watchlist_id)
    if watchlist is None:
        raise WatchlistNotFoundError

    rows = db.execute(
        select(WatchlistItem, Company)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .join(Company, WatchlistItem.company_id == Company.id)
        .where(
            Watchlist.id == watchlist_id,
            Watchlist.user_id == user_id,
        )
        .order_by(WatchlistItem.id.asc())
    ).all()
    price_closes = fetch_recent_closes(
        db,
        history_model=PriceHistory,
        owner_column=PriceHistory.company_id,
        owner_ids=[company.id for _, company in rows],
    )
    responses: list[WatchlistItemResponse] = []
    for item, company in rows:
        quote = resolve_latest_quote(
            stored_price=company.last_price,
            stored_change_pct=company.change_pct,
            stored_is_simulated=bool(company.is_simulated),
            recent_closes=price_closes.get(company.id, ()),
        )
        responses.append(_to_item_response(item, company, quote))
    return responses


def add_company_to_watchlist(
    db: Session,
    *,
    user_id: int,
    watchlist_id: int,
    company_id: int,
) -> WatchlistItemResponse:
    watchlist = ownership.get_watchlist(db, user_id, watchlist_id)
    if watchlist is None:
        raise WatchlistNotFoundError

    company = db.get(Company, company_id)
    if company is None:
        raise WatchlistCompanyNotFoundError

    existing = db.scalar(
        select(WatchlistItem.id).where(
            WatchlistItem.watchlist_id == watchlist.id,
            WatchlistItem.company_id == company.id,
        )
    )
    if existing is not None:
        raise DuplicateWatchlistItemError

    item = WatchlistItem(watchlist_id=watchlist.id, company_id=company.id)
    try:
        with session_transaction(db):
            db.add(item)
            db.flush()
            quote = resolve_latest_quote(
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
            response = _to_item_response(item, company, quote)
    except IntegrityError as exc:
        raise DuplicateWatchlistItemError from exc

    return response


def remove_watchlist_item(
    db: Session,
    *,
    user_id: int,
    watchlist_id: int,
    item_id: int,
) -> None:
    item = db.scalar(
        select(WatchlistItem)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .where(
            WatchlistItem.id == item_id,
            WatchlistItem.watchlist_id == watchlist_id,
            Watchlist.user_id == user_id,
        )
    )
    if item is None:
        raise WatchlistItemNotFoundError
    with session_transaction(db):
        db.delete(item)
