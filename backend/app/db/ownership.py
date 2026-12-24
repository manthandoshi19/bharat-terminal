"""Owner-scoped database queries for user-owned child tables.

Phase 2 has no HTTP endpoints yet. These helpers establish the required
pattern for later phases: every query for a child resource joins through its
owning parent and filters on the authenticated ``user_id`` so one user can
never read another user's watchlists, alerts, conversations or messages.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AIConversation,
    AIMessage,
    PriceAlert,
    Watchlist,
    WatchlistItem,
)


def list_watchlists(session: Session, user_id: int) -> list[Watchlist]:
    stmt = select(Watchlist).where(Watchlist.user_id == user_id).order_by(Watchlist.id)
    return list(session.scalars(stmt).all())


def get_watchlist(session: Session, user_id: int, watchlist_id: int) -> Watchlist | None:
    stmt = select(Watchlist).where(
        Watchlist.id == watchlist_id, Watchlist.user_id == user_id
    )
    return session.scalar(stmt)


def list_watchlist_items(
    session: Session, user_id: int, watchlist_id: int
) -> list[WatchlistItem]:
    stmt = (
        select(WatchlistItem)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .where(Watchlist.id == watchlist_id, Watchlist.user_id == user_id)
        .order_by(WatchlistItem.id)
    )
    return list(session.scalars(stmt).all())


def get_watchlist_item(
    session: Session, user_id: int, item_id: int
) -> WatchlistItem | None:
    stmt = (
        select(WatchlistItem)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .where(WatchlistItem.id == item_id, Watchlist.user_id == user_id)
    )
    return session.scalar(stmt)


def list_price_alerts(session: Session, user_id: int) -> list[PriceAlert]:
    stmt = select(PriceAlert).where(PriceAlert.user_id == user_id).order_by(PriceAlert.id)
    return list(session.scalars(stmt).all())


def get_price_alert(
    session: Session, user_id: int, alert_id: int
) -> PriceAlert | None:
    stmt = select(PriceAlert).where(
        PriceAlert.id == alert_id, PriceAlert.user_id == user_id
    )
    return session.scalar(stmt)


def list_ai_conversations(session: Session, user_id: int) -> list[AIConversation]:
    stmt = (
        select(AIConversation)
        .where(AIConversation.user_id == user_id)
        .order_by(AIConversation.id)
    )
    return list(session.scalars(stmt).all())


def get_ai_conversation(
    session: Session, user_id: int, conversation_id: int
) -> AIConversation | None:
    stmt = select(AIConversation).where(
        AIConversation.id == conversation_id, AIConversation.user_id == user_id
    )
    return session.scalar(stmt)


def list_ai_messages(
    session: Session, user_id: int, conversation_id: int
) -> list[AIMessage]:
    stmt = (
        select(AIMessage)
        .join(AIConversation, AIMessage.conversation_id == AIConversation.id)
        .where(
            AIConversation.id == conversation_id,
            AIConversation.user_id == user_id,
        )
        .order_by(AIMessage.id)
    )
    return list(session.scalars(stmt).all())
