from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.storage import StorageRoute
from app.models.user import User
from app.schemas.watchlist import (
    WatchlistCreate,
    WatchlistItemCreate,
    WatchlistItemResponse,
    WatchlistResponse,
    WatchlistUpdate,
)
from app.services.watchlist_service import (
    DuplicateWatchlistItemError,
    InvalidWatchlistNameError,
    WatchlistCompanyNotFoundError,
    WatchlistItemNotFoundError,
    WatchlistNameConflictError,
    WatchlistNotFoundError,
    add_company_to_watchlist,
    create_user_watchlist,
    delete_user_watchlist,
    list_owned_watchlist_items,
    list_user_watchlists,
    remove_watchlist_item,
    rename_user_watchlist,
)

router = APIRouter(prefix="/watchlists", tags=["watchlists"], route_class=StorageRoute)


def _watchlist_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Watchlist not found",
    )


def _name_conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="A watchlist with this name already exists",
    )


@router.get("", response_model=list[WatchlistResponse])
def get_watchlists(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WatchlistResponse]:
    return list_user_watchlists(db, user_id=current_user.id)


@router.post(
    "",
    response_model=WatchlistResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_watchlist(
    payload: WatchlistCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WatchlistResponse:
    try:
        return create_user_watchlist(
            db,
            user_id=current_user.id,
            name=payload.name,
        )
    except InvalidWatchlistNameError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    except WatchlistNameConflictError:
        raise _name_conflict() from None


@router.patch("/{watchlist_id}", response_model=WatchlistResponse)
def rename_watchlist(
    watchlist_id: int,
    payload: WatchlistUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WatchlistResponse:
    try:
        return rename_user_watchlist(
            db,
            user_id=current_user.id,
            watchlist_id=watchlist_id,
            name=payload.name,
        )
    except InvalidWatchlistNameError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from None
    except WatchlistNotFoundError:
        raise _watchlist_not_found() from None
    except WatchlistNameConflictError:
        raise _name_conflict() from None


@router.delete(
    "/{watchlist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_watchlist(
    watchlist_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    try:
        delete_user_watchlist(
            db,
            user_id=current_user.id,
            watchlist_id=watchlist_id,
        )
    except WatchlistNotFoundError:
        raise _watchlist_not_found() from None


@router.get(
    "/{watchlist_id}/items",
    response_model=list[WatchlistItemResponse],
)
def get_watchlist_items(
    watchlist_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WatchlistItemResponse]:
    try:
        return list_owned_watchlist_items(
            db,
            user_id=current_user.id,
            watchlist_id=watchlist_id,
        )
    except WatchlistNotFoundError:
        raise _watchlist_not_found() from None


@router.post(
    "/{watchlist_id}/items",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist_item(
    watchlist_id: int,
    payload: WatchlistItemCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WatchlistItemResponse:
    try:
        return add_company_to_watchlist(
            db,
            user_id=current_user.id,
            watchlist_id=watchlist_id,
            company_id=payload.company_id,
        )
    except WatchlistNotFoundError:
        raise _watchlist_not_found() from None
    except WatchlistCompanyNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found",
        ) from None
    except DuplicateWatchlistItemError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Company is already in this watchlist",
        ) from None


@router.delete(
    "/{watchlist_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_watchlist_item(
    watchlist_id: int,
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    try:
        remove_watchlist_item(
            db,
            user_id=current_user.id,
            watchlist_id=watchlist_id,
            item_id=item_id,
        )
    except WatchlistItemNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Watchlist item not found",
        ) from None
