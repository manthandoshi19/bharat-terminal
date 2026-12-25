import logging
import sqlite3
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRoute
from sqlalchemy.exc import DBAPIError, SQLAlchemyError, TimeoutError

logger = logging.getLogger(__name__)


def _temporary(exc: SQLAlchemyError) -> bool:
    if isinstance(exc, TimeoutError):  # SQLAlchemy connection pool exhaustion
        return True
    if not isinstance(exc, DBAPIError):
        return False
    if exc.connection_invalidated:
        return True
    cause = exc.orig
    if isinstance(cause, sqlite3.Error):
        # SQLite extended codes retain the primary result in the low byte.
        code = getattr(cause, "sqlite_errorcode", 0)
        return (code & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    state = getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)
    # PostgreSQL connection loss, too many connections, shutdown or startup.
    return state in {"08006", "53300", "57P01", "57P02", "57P03"}


class StorageRoute(APIRoute):
    """Translate only unmapped storage errors on the selected API routers."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            try:
                return await handle(request)
            except SQLAlchemyError as exc:
                temporary = _temporary(exc)
                status = 503 if temporary else 500
                # Log the route name, never the URL, exception, SQL or parameters.
                logger.error("Storage failure operation=%s status=%d", self.name, status)
                detail = (
                    "Storage temporarily unavailable."
                    if temporary else "Internal storage error."
                )
                raise HTTPException(status_code=status, detail=detail) from None

        return guarded
