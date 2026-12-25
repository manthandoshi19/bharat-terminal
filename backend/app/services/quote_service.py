from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.provenance import provenance_is_simulated

_TWO_PLACES = Decimal("0.01")
_ONE_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class RecentClose:
    close: Decimal
    is_simulated: bool


@dataclass(frozen=True)
class LatestQuote:
    price: Decimal
    change_pct: Decimal
    is_simulated: bool


def _as_decimal(value: Decimal | int | float | str | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _money(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def resolve_latest_quote(
    *,
    stored_price: Decimal | int | float | str | None,
    stored_change_pct: Decimal | int | float | str | None,
    stored_is_simulated: bool,
    recent_closes: Iterable[RecentClose],
) -> LatestQuote:
    """Resolve one consistent price/change pair from history or stored data.

    The latest two historical closes are authoritative when both exist and the
    previous close is positive. When fewer than two usable closes exist, both
    stored snapshot fields are returned together so historical prices are never
    silently mixed with snapshot percentage changes.
    """
    closes = tuple(recent_closes)
    if len(closes) >= 2 and closes[1].close > 0:
        latest = closes[0]
        previous = closes[1]
        change_pct = (
            (latest.close - previous.close) / previous.close * _ONE_HUNDRED
        ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
        return LatestQuote(
            price=_money(latest.close),
            change_pct=change_pct,
            is_simulated=provenance_is_simulated(
                [stored_is_simulated, latest.is_simulated, previous.is_simulated]
            ),
        )

    stored_price_decimal = _money(_as_decimal(stored_price) or Decimal("0"))
    stored_change_decimal = _money(_as_decimal(stored_change_pct) or Decimal("0"))
    return LatestQuote(
        price=stored_price_decimal,
        change_pct=stored_change_decimal,
        is_simulated=provenance_is_simulated([stored_is_simulated]),
    )


def fetch_recent_closes(
    db: Session,
    *,
    history_model: type[Any],
    owner_column: Any,
    owner_ids: Iterable[int] | None = None,
) -> dict[int, tuple[RecentClose, ...]]:
    """Load the latest two closes per owner in one windowed query."""
    base = select(
        owner_column.label("owner_id"),
        history_model.close.label("close"),
        history_model.is_simulated.label("is_simulated"),
        func.row_number()
        .over(
            partition_by=owner_column,
            order_by=(history_model.trade_date.desc(), history_model.id.desc()),
        )
        .label("row_num"),
    )
    if owner_ids is not None:
        ids = [int(owner_id) for owner_id in owner_ids]
        if not ids:
            return {}
        base = base.where(owner_column.in_(ids))
    ranked = base.subquery()

    rows = db.execute(
        select(
            ranked.c.owner_id,
            ranked.c.close,
            ranked.c.is_simulated,
            ranked.c.row_num,
        )
        .where(ranked.c.row_num <= 2)
        .order_by(ranked.c.owner_id.asc(), ranked.c.row_num.asc())
    ).all()

    grouped: dict[int, list[tuple[int, RecentClose]]] = {}
    for owner_id, close, is_simulated, row_num in rows:
        close_decimal = _as_decimal(close)
        if close_decimal is None:
            continue
        grouped.setdefault(int(owner_id), []).append(
            (
                int(row_num),
                RecentClose(
                    close=close_decimal,
                    is_simulated=bool(is_simulated),
                ),
            )
        )

    return {
        owner_id: tuple(
            close for _, close in sorted(values, key=lambda item: item[0])
        )
        for owner_id, values in grouped.items()
    }
