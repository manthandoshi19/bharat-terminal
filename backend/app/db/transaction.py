from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session


@contextmanager
def session_transaction(db: Session) -> Iterator[None]:
    """Run one service operation in a single commit/rollback boundary.

    The caller owns the unit of work. Any exception, including a failed
    commit, rolls the session back before being propagated so the session is
    clean for reuse and partial changes are never left pending.
    """
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise
