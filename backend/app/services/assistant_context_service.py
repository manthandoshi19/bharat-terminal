from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.market_index import IndexHistory, MarketIndex
from app.models.news_filing import NewsFiling
from app.models.price_history import PriceHistory
from app.services.provenance import provenance_is_simulated
from app.services.quote_service import (
    LatestQuote,
    fetch_recent_closes,
    resolve_latest_quote,
)

_MAX_PRICE_BARS_PER_COMPANY = 5
_MAX_INDICES = 4
_MAX_NEWS_ITEMS = 5
_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")

SYSTEM_INSTRUCTION = (
    "You are the Bharat Terminal AI Research Assistant for Indian equities. "
    "IMPORTANT: Database records carry explicit provenance labels (SIMULATED or "
    "NON-SIMULATED). Preserve those labels accurately and never claim data is "
    "live, real-time, or externally verified. Always clearly distinguish verified "
    "database facts provided in the context from your own analytical commentary. "
    "Never invent prices, ratios, filings, dates, or sources. If requested data is "
    "not present in the database context, explicitly state that it is unavailable "
    "in the current database."
)


@dataclass(frozen=True)
class GroundedFinancialContext:
    text: str
    is_simulated: bool
    matched_company_count: int
    index_count: int
    news_count: int


def _tokenize(value: str) -> tuple[str, ...]:
    return tuple(_TOKEN_PATTERN.findall(value.casefold()))


def _find_sequence_positions(
    tokens: tuple[str, ...],
    sequence: tuple[str, ...],
) -> list[int]:
    if not sequence or len(sequence) > len(tokens):
        return []
    return [
        index
        for index in range(len(tokens) - len(sequence) + 1)
        if tokens[index : index + len(sequence)] == sequence
    ]


def _match_companies(db: Session, prompt: str) -> list[Company]:
    """Match only reliable exact symbol or full normalized company-name mentions.

    Ambiguous token sequences shared by multiple companies are ignored rather
    than resolved by market cap or database order. When exact matches overlap
    (for example a shorter name inside a longer name), the longer exact match
    wins so substrings never attach unrelated company context.
    """
    prompt_tokens = _tokenize(prompt)
    if not prompt_tokens:
        return []

    all_companies = list(
        db.scalars(select(Company).order_by(Company.id.asc())).all()
    )
    company_by_id = {company.id: company for company in all_companies}

    sequence_company_ids: dict[tuple[str, ...], set[int]] = {}
    for company in all_companies:
        for sequence in (_tokenize(company.symbol), _tokenize(company.name)):
            if sequence:
                sequence_company_ids.setdefault(sequence, set()).add(company.id)

    candidates: list[tuple[int, int, Company]] = []
    for sequence, company_ids in sequence_company_ids.items():
        if len(company_ids) != 1:
            continue
        company = company_by_id[next(iter(company_ids))]
        for start in _find_sequence_positions(prompt_tokens, sequence):
            candidates.append((start, start + len(sequence), company))

    if not candidates:
        return []

    candidates.sort(
        key=lambda item: (-(item[1] - item[0]), item[0], item[2].id)
    )
    accepted: list[tuple[int, int, Company]] = []
    for start, end, company in candidates:
        if any(
            start < accepted_end and accepted_start < end
            for accepted_start, accepted_end, _ in accepted
        ):
            continue
        accepted.append((start, end, company))

    accepted.sort(key=lambda item: (item[0], item[2].id))
    matched: list[Company] = []
    seen_company_ids: set[int] = set()
    for _, _, company in accepted:
        if company.id in seen_company_ids:
            continue
        seen_company_ids.add(company.id)
        matched.append(company)
    return matched


def _provenance_label(flags: list[bool]) -> str:
    if all(flags):
        return "SIMULATED"
    if not any(flags):
        return "NON-SIMULATED"
    return "MIXED PROVENANCE"


@dataclass(frozen=True)
class _IndexContext:
    index: MarketIndex
    quote: LatestQuote
    label: str


@dataclass(frozen=True)
class _CompanyContext:
    company: Company
    quote: LatestQuote
    recent_bars: list[PriceHistory]
    label: str


def build_financial_context(
    db: Session,
    *,
    prompt: str,
) -> GroundedFinancialContext:
    """Retrieve a bounded, grounded snapshot from existing SQLAlchemy models."""
    indices = list(
        db.scalars(
            select(MarketIndex).order_by(MarketIndex.id.asc()).limit(_MAX_INDICES)
        ).all()
    )
    index_closes = fetch_recent_closes(
        db,
        history_model=IndexHistory,
        owner_column=IndexHistory.index_id,
        owner_ids=[index.id for index in indices],
    )

    index_entries: list[_IndexContext] = []
    index_quote_flags: list[bool] = []
    for index in indices:
        closes = index_closes.get(index.id, ())
        quote = resolve_latest_quote(
            stored_price=index.last_value,
            stored_change_pct=index.change_pct,
            stored_is_simulated=bool(index.is_simulated),
            recent_closes=closes,
        )
        # Match resolve_latest_quote: only include history closes in the
        # label when those closes actually supplied the displayed quote.
        label_flags = [bool(index.is_simulated)]
        if len(closes) >= 2 and closes[1].close > 0:
            label_flags.extend(
                [closes[0].is_simulated, closes[1].is_simulated]
            )
        label = _provenance_label(label_flags)
        index_entries.append(_IndexContext(index=index, quote=quote, label=label))
        index_quote_flags.append(quote.is_simulated)

    companies = _match_companies(db, prompt)
    company_closes = fetch_recent_closes(
        db,
        history_model=PriceHistory,
        owner_column=PriceHistory.company_id,
        owner_ids=[company.id for company in companies],
    )

    company_entries: list[_CompanyContext] = []
    company_quote_flags: list[bool] = []
    company_bar_flags: list[bool] = []
    for company in companies:
        recent_bars = list(
            db.scalars(
                select(PriceHistory)
                .where(PriceHistory.company_id == company.id)
                .order_by(PriceHistory.trade_date.desc(), PriceHistory.id.desc())
                .limit(_MAX_PRICE_BARS_PER_COMPANY)
            ).all()
        )
        quote = resolve_latest_quote(
            stored_price=company.last_price,
            stored_change_pct=company.change_pct,
            stored_is_simulated=bool(company.is_simulated),
            recent_closes=company_closes.get(company.id, ()),
        )
        flags = [bool(company.is_simulated)] + [
            bool(bar.is_simulated) for bar in recent_bars
        ]
        company_entries.append(
            _CompanyContext(
                company=company,
                quote=quote,
                recent_bars=recent_bars,
                label=_provenance_label(flags),
            )
        )
        company_quote_flags.append(quote.is_simulated)
        company_bar_flags.extend(
            bool(bar.is_simulated) for bar in recent_bars
        )

    news_stmt = select(NewsFiling).order_by(
        NewsFiling.published_at.desc(), NewsFiling.id.desc()
    )
    if companies:
        company_ids = [company.id for company in companies]
        company_news = list(
            db.scalars(
                news_stmt.where(NewsFiling.company_id.in_(company_ids)).limit(
                    _MAX_NEWS_ITEMS
                )
            ).all()
        )
        if len(company_news) < _MAX_NEWS_ITEMS:
            existing_ids = {item.id for item in company_news}
            extra_news = list(
                db.scalars(news_stmt.limit(_MAX_NEWS_ITEMS)).all()
            )
            for item in extra_news:
                if item.id not in existing_ids:
                    company_news.append(item)
                if len(company_news) >= _MAX_NEWS_ITEMS:
                    break
        news_items = company_news
    else:
        news_items = list(db.scalars(news_stmt.limit(_MAX_NEWS_ITEMS)).all())

    sections: list[str] = [
        "DATABASE CONTEXT (PROVENANCE LABELLED SIMULATED/NON-SIMULATED; "
        "NOT LIVE DATA):"
    ]

    if index_entries:
        index_lines = ["Market Indices:"]
        for entry in index_entries:
            idx = entry.index
            index_lines.append(
                f"- {idx.name} ({idx.symbol}, {idx.exchange.value}) "
                f"[{entry.label}]: last={entry.quote.price}, "
                f"chg={entry.quote.change_pct}%"
            )
        sections.append("\n".join(index_lines))
    else:
        sections.append("Market Indices: No market index records in database.")

    if company_entries:
        company_lines = ["Matched Companies:"]
        for entry in company_entries:
            company = entry.company
            quote = entry.quote
            company_lines.append(
                f"- {company.name} ({company.symbol}, {company.exchange.value}) "
                f"[{entry.label}]: "
                f"sector={company.sector}, industry={company.industry}, "
                f"price_inr={quote.price}, chg={quote.change_pct}%, "
                f"mcap_cr={company.market_cap_cr}, pe={company.pe_ratio}, "
                f"pb={company.pb_ratio}, roe_pct={company.roe_pct}, "
                f"div_yield_pct={company.dividend_yield_pct}, "
                f"52w_high={company.week_52_high}, 52w_low={company.week_52_low}"
            )
            if entry.recent_bars:
                bars_summary = "; ".join(
                    f"{bar.trade_date.isoformat()}: O={bar.open} H={bar.high} "
                    f"L={bar.low} C={bar.close} V={bar.volume}"
                    for bar in reversed(entry.recent_bars)
                )
                company_lines.append(f"  Recent OHLCV: {bars_summary}")
            else:
                company_lines.append("  Recent OHLCV: No price history records.")
        sections.append("\n".join(company_lines))
    else:
        sections.append(
            "Matched Companies: No specific company in the database matched the query."
        )

    if news_items:
        news_lines = ["Recent News & Filings:"]
        for item in news_items:
            sim_label = "SIMULATED" if item.is_simulated else "NON-SIMULATED"
            news_lines.append(
                f"- [{item.published_at.date().isoformat()} | {item.category.value} | "
                f"{item.source} | {sim_label}] {item.title}: {item.summary}"
            )
        sections.append("\n".join(news_lines))
    else:
        sections.append("Recent News & Filings: No news or filing records in database.")

    is_simulated = provenance_is_simulated(
        index_quote_flags,
        company_quote_flags,
        company_bar_flags,
        [bool(item.is_simulated) for item in news_items],
    )

    return GroundedFinancialContext(
        text="\n\n".join(sections),
        is_simulated=is_simulated,
        matched_company_count=len(companies),
        index_count=len(indices),
        news_count=len(news_items),
    )
