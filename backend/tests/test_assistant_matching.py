from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.enums import Exchange
from app.services.assistant_context_service import build_financial_context


def _add_company(
    session: Session,
    symbol: str,
    name: str,
    *,
    exchange: Exchange = Exchange.NSE,
    market_cap_cr: str = "100000.00",
) -> Company:
    company = Company(
        symbol=symbol,
        name=name,
        exchange=exchange,
        sector="Information Technology",
        industry="IT Services",
        market_cap_cr=Decimal(market_cap_cr),
        pe_ratio=Decimal("20.00"),
        pb_ratio=Decimal("5.00"),
        roe_pct=Decimal("15.00"),
        dividend_yield_pct=Decimal("1.00"),
        last_price=Decimal("100.00"),
        change_pct=Decimal("0.50"),
        week_52_high=Decimal("150.00"),
        week_52_low=Decimal("80.00"),
        is_simulated=True,
    )
    session.add(company)
    session.flush()
    return company


def _seed_companies(db_engine: Engine) -> None:
    with Session(db_engine) as session:
        _add_company(session, "TCS", "Tata Consultancy Services", market_cap_cr="1285000.00")
        _add_company(session, "INFY", "Infosys", market_cap_cr="742000.00")
        _add_company(
            session,
            "TATAMOTORS",
            "Tata Motors",
            exchange=Exchange.BSE,
            market_cap_cr="284000.00",
        )
        _add_company(session, "ITC", "ITC", exchange=Exchange.BSE, market_cap_cr="542000.00")
        _add_company(
            session,
            "ITCHOTELS",
            "ITC Hotels",
            exchange=Exchange.BSE,
            market_cap_cr="50000.00",
        )
        _add_company(session, "HDFCBANK", "HDFC Bank", market_cap_cr="1412000.00")
        _add_company(
            session,
            "SBIN",
            "State Bank of India",
            market_cap_cr="718000.00",
        )
        _add_company(
            session,
            "ONGC",
            "Oil and Natural Gas Corporation",
            market_cap_cr="312000.00",
        )
        _add_company(
            session,
            "DUPE",
            "Dupe NSE Limited",
            exchange=Exchange.NSE,
            market_cap_cr="200000.00",
        )
        _add_company(
            session,
            "DUPE",
            "Dupe BSE Limited",
            exchange=Exchange.BSE,
            market_cap_cr="100000.00",
        )
        _add_company(
            session,
            "ALPHA",
            "Shared Name Limited",
            exchange=Exchange.NSE,
            market_cap_cr="200000.00",
        )
        _add_company(
            session,
            "BETA",
            "Shared Name Limited",
            exchange=Exchange.BSE,
            market_cap_cr="100000.00",
        )
        session.commit()


def test_exact_ticker_and_exact_normalized_name_match(
    db_engine: Engine,
) -> None:
    _seed_companies(db_engine)
    with Session(db_engine) as session:
        ticker = build_financial_context(session, prompt="analyse tcs valuation")
        assert ticker.matched_company_count == 1
        assert "Tata Consultancy Services (TCS, NSE)" in ticker.text

        exact_name = build_financial_context(
            session, prompt="Compare tata   consultancy services, please"
        )
        assert exact_name.matched_company_count == 1
        assert "Tata Consultancy Services (TCS, NSE)" in exact_name.text
        assert "Tata Motors" not in exact_name.text


def test_partial_or_generic_names_do_not_attach_unrelated_companies(
    db_engine: Engine,
) -> None:
    _seed_companies(db_engine)
    prompts = [
        "Tell me about Tata",
        "Tell me about Tata Consultancy",
        "What is the outlook for Indian banks and IT services?",
        "Analyse Oil prices",
        "Analyse State of the market",
        "Analyse witches",
    ]
    with Session(db_engine) as session:
        for prompt in prompts:
            context = build_financial_context(session, prompt=prompt)
            assert context.matched_company_count == 0, prompt
            assert "No specific company" in context.text, prompt
            for company_name in (
                "Tata Consultancy Services",
                "Tata Motors",
                "ITC",
                "State Bank of India",
                "Oil and Natural Gas Corporation",
            ):
                assert company_name not in context.text, (prompt, company_name)


def test_ambiguous_symbol_and_name_matches_are_not_resolved_arbitrarily(
    db_engine: Engine,
) -> None:
    _seed_companies(db_engine)
    with Session(db_engine) as session:
        duplicate_symbol = build_financial_context(session, prompt="Analyse DUPE")
        assert duplicate_symbol.matched_company_count == 0

        duplicate_name = build_financial_context(
            session, prompt="Analyse Shared Name Limited"
        )
        assert duplicate_name.matched_company_count == 0

        mixed = build_financial_context(
            session, prompt="Compare TCS and DUPE"
        )
        assert mixed.matched_company_count == 1
        assert "Tata Consultancy Services (TCS, NSE)" in mixed.text
        assert "Dupe NSE Limited" not in mixed.text
        assert "Dupe BSE Limited" not in mixed.text


def test_similar_and_contained_names_only_match_longest_exact_name(
    db_engine: Engine,
) -> None:
    _seed_companies(db_engine)
    with Session(db_engine) as session:
        hotels = build_financial_context(session, prompt="Analyse ITC Hotels")
        assert hotels.matched_company_count == 1
        assert "ITC Hotels (ITCHOTELS, BSE)" in hotels.text
        assert "(ITC, BSE)" not in hotels.text

        itc = build_financial_context(session, prompt="Analyse ITC")
        assert itc.matched_company_count == 1
        assert "ITC (ITC, BSE)" in itc.text
        assert "ITC Hotels" not in itc.text

        bank = build_financial_context(session, prompt="Analyse HDFC Bank")
        assert bank.matched_company_count == 1
        assert "HDFC Bank (HDFCBANK, NSE)" in bank.text


def test_unknown_company_attaches_no_company_context(db_engine: Engine) -> None:
    _seed_companies(db_engine)
    with Session(db_engine) as session:
        context = build_financial_context(
            session, prompt="Analyse ZZZUNKNOWN company"
        )
    assert context.matched_company_count == 0
    assert "No specific company" in context.text


def test_multiple_explicitly_mentioned_companies_are_all_attached(
    db_engine: Engine,
) -> None:
    _seed_companies(db_engine)
    with Session(db_engine) as session:
        context = build_financial_context(
            session,
            prompt="Compare TCS, Infosys and ITC Hotels",
        )
    assert context.matched_company_count == 3
    assert "Tata Consultancy Services (TCS, NSE)" in context.text
    assert "Infosys (INFY, NSE)" in context.text
    assert "ITC Hotels (ITCHOTELS, BSE)" in context.text
    assert context.text.index("Tata Consultancy Services (TCS") < context.text.index(
        "Infosys (INFY"
    ) < context.text.index("ITC Hotels (ITCHOTELS")
