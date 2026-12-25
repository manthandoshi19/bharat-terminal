from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import InvalidAccessTokenError, decode_access_token
from app.db.base import utc_now
from app.db.session import get_db
from app.models.auth_session import AuthSession
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login",
    auto_error=False,
)

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def _credentials_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers=_UNAUTHORIZED_HEADERS,
    )


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated active user from a session-bound JWT."""
    if not token:
        raise _credentials_error()

    try:
        claims = decode_access_token(token)
    except InvalidAccessTokenError:
        raise _credentials_error() from None

    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.isdigit():
        raise _credentials_error()

    user_id = int(subject)
    try:
        session_id = UUID(claims["sid"])
    except (KeyError, TypeError, AttributeError, ValueError):
        raise _credentials_error() from None
    now = utc_now()
    user = db.scalar(
        select(User).join(AuthSession, AuthSession.user_id == User.id).where(
            User.id == user_id, User.is_active.is_(True),
            AuthSession.id == session_id, AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now, AuthSession.idle_expires_at > now,
        )
    )
    if user is None or not user.is_active:
        raise _credentials_error()

    return user
