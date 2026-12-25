"""SQLAlchemy ORM models for Bharat Terminal.

Importing this package registers every model on ``Base.metadata`` so that
Alembic autogenerate and ``Base.metadata.create_all`` see the full schema.
"""

from app.db.base import Base
from app.models.ai_conversation import AIConversation, AIMessage
from app.models.auth_session import AuthRefreshToken, AuthSession
from app.models.company import Company
from app.models.enums import AlertCondition, Exchange, MessageRole, NewsCategory
from app.models.market_index import IndexHistory, MarketIndex
from app.models.news_filing import NewsFiling
from app.models.price_alert import PriceAlert
from app.models.price_history import PriceHistory
from app.models.user import User, normalize_email
from app.models.watchlist import Watchlist, WatchlistItem

__all__ = [
    "AIConversation",
    "AIMessage",
    "AlertCondition",
    "AuthRefreshToken",
    "AuthSession",
    "Base",
    "Company",
    "Exchange",
    "IndexHistory",
    "MarketIndex",
    "MessageRole",
    "NewsCategory",
    "NewsFiling",
    "PriceAlert",
    "PriceHistory",
    "User",
    "Watchlist",
    "WatchlistItem",
    "normalize_email",
]
