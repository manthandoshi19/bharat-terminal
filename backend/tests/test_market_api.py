from __future__ import annotations

from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.session_service import create_authenticated_session
from app.core.security import create_access_token
from app.main import app
from app.models.company import Company
from app.models.enums import Exchange
from app.models.market_index import IndexHistory, MarketIndex
from app.models.price_history import PriceHistory
from app.models.user import User


@pytest.fixture()
def market_client(db_engine: Engine) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        with Session(db_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture()
def auth_headers(db_engine: Engine) -> dict[str, str]:
    with Session(db_engine) as session:
        user = User(
            email="market.tester@example.com",
            full_name="Market Tester",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
        session.add(user)
        session.commit()
        user_id = user.id
        issued = create_authenticated_session(session, user_id=user_id)
    return {"Authorization": f"Bearer {create_access_token(user_id, session_id=str(issued.session.id))}"}


def _dec(value: object) -> Decimal:
    return Decimal(str(value))


def _make_company(
    session: Session,
    symbol: str,
    *,
    name: str | None = None,
    exchange: Exchange = Exchange.NSE,
    sector: str = "Information Technology",
    industry: str = "IT Services",
    market_cap_cr: str = "100000.00",
    pe_ratio: str | None = "20.00",
    pb_ratio: str | None = "4.00",
    roe_pct: str | None = "18.00",
    dividend_yield_pct: str | None = "1.50",
    last_price: str = "100.00",
    change_pct: str = "0.00",
) -> Company:
    company = Company(
        symbol=symbol,
        name=name or f"{symbol} Limited",
        exchange=exchange,
        sector=sector,
        industry=industry,
        market_cap_cr=Decimal(market_cap_cr),
        pe_ratio=Decimal(pe_ratio) if pe_ratio is not None else None,
        pb_ratio=Decimal(pb_ratio) if pb_ratio is not None else None,
        roe_pct=Decimal(roe_pct) if roe_pct is not None else None,
        dividend_yield_pct=(
            Decimal(dividend_yield_pct) if dividend_yield_pct is not None else None
        ),
        last_price=Decimal(last_price),
        change_pct=Decimal(change_pct),
        week_52_high=Decimal(last_price) * Decimal("1.10"),
        week_52_low=Decimal(last_price) * Decimal("0.90"),
        is_simulated=True,
    )
    session.add(company)
    session.flush()
    return company


def _make_index(
    session: Session,
    symbol: str,
    name: str,
    *,
    exchange: Exchange = Exchange.NSE,
    last_value: str = "100.00",
    change_pct: str = "0.00",
) -> MarketIndex:
    index = MarketIndex(
        symbol=symbol,
        name=name,
        exchange=exchange,
        last_value=Decimal(last_value),
        change_pct=Decimal(change_pct),
        is_simulated=True,
    )
    session.add(index)
    session.flush()
    return index


def _add_price_bars(
    session: Session,
    company: Company,
    closes: list[str | Decimal],
    *,
    start_date: date = date(2026, 12, 1),
) -> None:
    for offset, raw_close in enumerate(closes):
        close = Decimal(str(raw_close))
        session.add(
            PriceHistory(
                company_id=company.id,
                trade_date=start_date + timedelta(days=offset),
                open=close,
                high=close + Decimal("1.00"),
                low=max(close - Decimal("1.00"), Decimal("0.01")),
                close=close,
                volume=1000 + offset,
                is_simulated=True,
            )
        )


def _add_index_bars(
    session: Session,
    index: MarketIndex,
    closes: list[str | Decimal],
    *,
    start_date: date = date(2026, 12, 1),
) -> None:
    for offset, raw_close in enumerate(closes):
        close = Decimal(str(raw_close))
        session.add(
            IndexHistory(
                index_id=index.id,
                trade_date=start_date + timedelta(days=offset),
                open=close,
                high=close + Decimal("1.00"),
                low=max(close - Decimal("1.00"), Decimal("0.01")),
                close=close,
                is_simulated=True,
            )
        )


# ---------------------------------------------------------------------------
# Market dashboard
# ---------------------------------------------------------------------------


def test_dashboard_requires_authentication(market_client: TestClient) -> None:
    assert market_client.get("/api/market/dashboard").status_code == 401
    assert (
        market_client.get(
            "/api/market/dashboard",
            headers={"Authorization": "Bearer not-a-jwt"},
        ).status_code
        == 401
    )


def test_dashboard_returns_indices_sectors_and_ordered_movers(
    market_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        index_specs = [
            ("NIFTY50", "NIFTY 50", Exchange.NSE, ["100", "110"]),
            ("SENSEX", "SENSEX", Exchange.BSE, ["200", "190"]),
            ("NIFTYBANK", "NIFTY BANK", Exchange.NSE, ["300", "300"]),
            ("INDIAVIX", "INDIA VIX", Exchange.NSE, ["20", "25"]),
        ]
        for symbol, name, exchange, closes in index_specs:
            index = _make_index(
                session,
                symbol,
                name,
                exchange=exchange,
                last_value="999.00",
                change_pct="0.00",
            )
            _add_index_bars(session, index, closes)

        company_specs = [
            ("GAIN7", "7.00", "IT"),
            ("GAIN6", "6.00", "IT"),
            ("GAIN5", "5.00", "Banking"),
            ("GAIN4", "4.00", "Banking"),
            ("GAIN3", "3.00", "IT"),
            ("GAIN2", "2.00", "Banking"),
            ("GAIN1", "1.00", "IT"),
            ("FLAT0", "0.00", "Banking"),
            ("LOSE1", "-1.00", "IT"),
            ("LOSE2", "-2.00", "Banking"),
            ("LOSE4", "-4.00", "IT"),
            ("LOSE6", "-6.00", "Banking"),
        ]
        for symbol, change, sector in company_specs:
            company = _make_company(
                session,
                symbol,
                sector=sector,
                last_price="100.00",
                change_pct="0.00",
            )
            latest = Decimal("100.00") + Decimal(change)
            _add_price_bars(session, company, ["100.00", latest])
        session.commit()

    response = market_client.get("/api/market/dashboard", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["is_simulated"] is True

    indices = {item["symbol"]: item for item in body["indices"]}
    assert set(indices) == {"NIFTY50", "SENSEX", "NIFTYBANK", "INDIAVIX"}
    assert indices["NIFTY50"]["name"] == "NIFTY 50"
    assert _dec(indices["NIFTY50"]["last_value"]) == Decimal("110.00")
    assert _dec(indices["NIFTY50"]["change_pct"]) == Decimal("10.00")
    assert _dec(indices["SENSEX"]["change_pct"]) == Decimal("-5.00")
    assert _dec(indices["NIFTYBANK"]["change_pct"]) == Decimal("0.00")
    assert _dec(indices["INDIAVIX"]["last_value"]) == Decimal("25.00")
    assert _dec(indices["INDIAVIX"]["change_pct"]) == Decimal("25.00")

    sectors = {item["sector"]: item for item in body["sectors"]}
    assert list(sectors) == ["Banking", "IT"]
    assert sectors["Banking"]["company_count"] == 6
    assert _dec(sectors["Banking"]["total_market_cap_cr"]) == Decimal("600000.00")
    assert _dec(sectors["Banking"]["avg_change_pct"]) == Decimal("0.50")
    assert sectors["Banking"]["advancers"] == 3
    assert sectors["Banking"]["decliners"] == 2
    assert sectors["IT"]["company_count"] == 6
    assert _dec(sectors["IT"]["avg_change_pct"]) == Decimal("2.00")
    assert sectors["IT"]["advancers"] == 4
    assert sectors["IT"]["decliners"] == 2

    assert [item["symbol"] for item in body["top_gainers"]] == [
        "GAIN7",
        "GAIN6",
        "GAIN5",
        "GAIN4",
        "GAIN3",
    ]
    assert [_dec(item["change_pct"]) for item in body["top_gainers"]] == [
        Decimal("7.00"),
        Decimal("6.00"),
        Decimal("5.00"),
        Decimal("4.00"),
        Decimal("3.00"),
    ]
    assert [item["symbol"] for item in body["top_losers"]] == [
        "LOSE6",
        "LOSE4",
        "LOSE2",
        "LOSE1",
        "FLAT0",
    ]
    assert [_dec(item["change_pct"]) for item in body["top_losers"]] == [
        Decimal("-6.00"),
        Decimal("-4.00"),
        Decimal("-2.00"),
        Decimal("-1.00"),
        Decimal("0.00"),
    ]


def test_dashboard_handles_missing_and_partial_history_safely(
    market_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_index(
            session,
            "NIFTY50",
            "NIFTY 50",
            last_value="123.45",
            change_pct="1.25",
        )
        partial_index = _make_index(
            session,
            "SENSEX",
            "SENSEX",
            exchange=Exchange.BSE,
            last_value="456.78",
            change_pct="-0.50",
        )
        _add_index_bars(session, partial_index, ["460.00"])

        _make_company(
            session,
            "NOHIST",
            last_price="50.00",
            change_pct="-2.50",
        )
        partial_history = _make_company(
            session,
            "ONEHIST",
            last_price="50.00",
            change_pct="0.00",
        )
        _add_price_bars(session, partial_history, ["60.00"])
        session.commit()

    response = market_client.get("/api/market/dashboard", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    indices = {item["symbol"]: item for item in body["indices"]}
    assert _dec(indices["NIFTY50"]["last_value"]) == Decimal("123.45")
    assert _dec(indices["NIFTY50"]["change_pct"]) == Decimal("1.25")
    # Insufficient history falls back to the paired stored snapshot; never mix
    # one historical close with the stored percentage change.
    assert _dec(indices["SENSEX"]["last_value"]) == Decimal("456.78")
    assert _dec(indices["SENSEX"]["change_pct"]) == Decimal("-0.50")

    movers = {
        item["symbol"]: item
        for item in body["top_gainers"] + body["top_losers"]
    }
    assert _dec(movers["NOHIST"]["last_price"]) == Decimal("50.00")
    assert _dec(movers["NOHIST"]["change_pct"]) == Decimal("-2.50")
    assert _dec(movers["ONEHIST"]["last_price"]) == Decimal("50.00")
    assert _dec(movers["ONEHIST"]["change_pct"]) == Decimal("0.00")


# ---------------------------------------------------------------------------
# Index history
# ---------------------------------------------------------------------------


def test_index_history_returns_ascending_bars_and_index_info(
    market_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        index = _make_index(
            session,
            "NIFTY50",
            "NIFTY 50",
            last_value="25000.00",
            change_pct="0.75",
        )
        _add_index_bars(session, index, ["100", "101", "102", "103", "104"])
        session.commit()

    response = market_client.get(
        "/api/market/indices/NIFTY50/history",
        params={"days": 3},
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["is_simulated"] is True
    assert body["index"]["symbol"] == "NIFTY50"
    assert body["index"]["name"] == "NIFTY 50"
    assert _dec(body["index"]["last_value"]) == Decimal("104.00")
    assert _dec(body["index"]["change_pct"]) == Decimal("0.97")
    history = body["history"]
    assert len(history) == 3
    assert [bar["date"] for bar in history] == [
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
    ]
    assert [_dec(bar["close"]) for bar in history] == [
        Decimal("102.00"),
        Decimal("103.00"),
        Decimal("104.00"),
    ]
    assert set(history[0]) == {"date", "open", "high", "low", "close"}

    lowercase = market_client.get(
        "/api/market/indices/nifty50/history",
        headers=auth_headers,
    )
    assert lowercase.status_code == 200
    assert len(lowercase.json()["history"]) == 5


@pytest.mark.parametrize("days", ["0", "366", "-1", "abc"])
def test_index_history_rejects_invalid_days(
    market_client: TestClient,
    auth_headers: dict[str, str],
    days: str,
) -> None:
    response = market_client.get(
        "/api/market/indices/NIFTY50/history",
        params={"days": days},
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_index_history_unknown_index_returns_404(
    market_client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    response = market_client.get(
        "/api/market/indices/DOESNOTEXIST/history",
        headers=auth_headers,
    )
    assert response.status_code == 404


def test_index_history_missing_history_returns_empty_list(
    market_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_index(session, "NIFTYBANK", "NIFTY BANK", last_value="56800.00")
        session.commit()

    response = market_client.get(
        "/api/market/indices/NIFTYBANK/history",
        params={"days": 365},
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["is_simulated"] is True
    assert body["index"]["symbol"] == "NIFTYBANK"
    assert body["history"] == []


def test_index_history_requires_authentication(
    market_client: TestClient,
) -> None:
    response = market_client.get("/api/market/indices/NIFTY50/history")
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Screener
# ---------------------------------------------------------------------------


@pytest.fixture()
def screener_data(db_engine: Engine) -> None:
    with Session(db_engine) as session:
        specs = [
            ("TCS", "Tata Consultancy Services", Exchange.NSE, "Information Technology", "IT Services", "1285000.00", "28.40", "50.20", "1.60", "4125.00", "0.50"),
            ("INFY", "Infosys", Exchange.NSE, "Information Technology", "IT Services", "742000.00", "25.60", "31.80", "2.40", "1860.00", "1.20"),
            ("WIPRO", "Wipro", Exchange.NSE, "Information Technology", "IT Services", "268000.00", "23.40", "16.20", "2.10", "256.00", "-0.80"),
            ("HDFCBANK", "HDFC Bank", Exchange.NSE, "Banking", "Private Sector Bank", "1412000.00", "19.80", "16.40", "1.20", "1985.00", "0.30"),
            ("SBIN", "State Bank of India", Exchange.NSE, "Banking", "Public Sector Bank", "718000.00", "11.20", "17.60", "1.60", "812.00", "-0.40"),
            ("ITC", "ITC", Exchange.BSE, "FMCG", "Diversified Consumer Products", "542000.00", "25.80", "28.90", "3.40", "434.00", "0.90"),
            ("MARUTI", "Maruti Suzuki India", Exchange.BSE, "Automobile", "Passenger Vehicles", "368000.00", "27.40", "15.60", "1.00", "11340.00", "-1.10"),
        ]
        for (
            symbol,
            name,
            exchange,
            sector,
            industry,
            market_cap,
            pe,
            roe,
            dividend,
            last_price,
            change,
        ) in specs:
            _make_company(
                session,
                symbol,
                name=name,
                exchange=exchange,
                sector=sector,
                industry=industry,
                market_cap_cr=market_cap,
                pe_ratio=pe,
                roe_pct=roe,
                dividend_yield_pct=dividend,
                last_price=last_price,
                change_pct=change,
            )

        _make_company(
            session,
            "NULLCO",
            name="Null Financials",
            exchange=Exchange.NSE,
            sector="Information Technology",
            industry="IT Services",
            market_cap_cr="100000.00",
            pe_ratio=None,
            pb_ratio=None,
            roe_pct=None,
            dividend_yield_pct=None,
            last_price="100.00",
            change_pct="0.00",
        )
        session.commit()


def test_screener_requires_authentication(market_client: TestClient) -> None:
    assert market_client.get("/api/screener").status_code == 401
    assert (
        market_client.get(
            "/api/screener",
            headers={"Authorization": "Bearer not-a-jwt"},
        ).status_code
        == 401
    )


def test_screener_search_and_filters(
    market_client: TestClient,
    auth_headers: dict[str, str],
    screener_data: None,
) -> None:
    cases = [
        ({"q": "tcs"}, {"TCS"}),
        ({"q": "infosys"}, {"INFY"}),
        ({"exchange": "BSE"}, {"ITC", "MARUTI"}),
        ({"sector": "Banking"}, {"HDFCBANK", "SBIN"}),
        ({"min_pe": "25", "max_pe": "26"}, {"INFY", "ITC"}),
        ({"min_roe": "30"}, {"INFY", "TCS"}),
        ({"min_market_cap": "1000000"}, {"HDFCBANK", "TCS"}),
        ({"min_div_yield": "2.0"}, {"INFY", "ITC", "WIPRO"}),
    ]

    for params, expected_symbols in cases:
        response = market_client.get(
            "/api/screener",
            params={
                **params,
                "sort_by": "symbol",
                "sort_dir": "asc",
                "page_size": 100,
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, params
        body = response.json()
        assert body["is_simulated"] is True
        assert {item["symbol"] for item in body["items"]} == expected_symbols
        assert body["total"] == len(expected_symbols)

    nullable = market_client.get(
        "/api/screener",
        params={"q": "NULLCO"},
        headers=auth_headers,
    )
    assert nullable.status_code == 200
    null_item = nullable.json()["items"][0]
    assert null_item["pe_ratio"] is None
    assert null_item["pb_ratio"] is None
    assert null_item["roe_pct"] is None
    assert null_item["dividend_yield_pct"] is None


def test_screener_sorting_ascending_and_descending(
    market_client: TestClient,
    auth_headers: dict[str, str],
    screener_data: None,
) -> None:
    ascending = market_client.get(
        "/api/screener",
        params={
            "sort_by": "market_cap_cr",
            "sort_dir": "asc",
            "page_size": 100,
        },
        headers=auth_headers,
    )
    assert ascending.status_code == 200
    body = ascending.json()
    assert body["is_simulated"] is True
    assert [item["symbol"] for item in body["items"]] == [
        "NULLCO",
        "WIPRO",
        "MARUTI",
        "ITC",
        "SBIN",
        "INFY",
        "TCS",
        "HDFCBANK",
    ]

    descending = market_client.get(
        "/api/screener",
        params={
            "sort_by": "market_cap_cr",
            "sort_dir": "desc",
            "page_size": 100,
        },
        headers=auth_headers,
    )
    assert descending.status_code == 200
    assert [item["symbol"] for item in descending.json()["items"]] == [
        "HDFCBANK",
        "TCS",
        "INFY",
        "SBIN",
        "ITC",
        "MARUTI",
        "WIPRO",
        "NULLCO",
    ]


def test_screener_rejects_invalid_query_parameters(
    market_client: TestClient,
    auth_headers: dict[str, str],
    screener_data: None,
) -> None:
    invalid_param_sets = [
        {"sort_by": "password_hash"},
        {"sort_by": "not_a_column"},
        {"sort_dir": "sideways"},
        {"exchange": "NYSE"},
        {"min_pe": "30", "max_pe": "20"},
        {"min_pe": "abc"},
        {"min_market_cap": "not-a-number"},
        {"min_market_cap": "-1"},
        {"min_div_yield": "-0.1"},
        {"page": "0"},
        {"page_size": "0"},
        {"page_size": "101"},
    ]

    for params in invalid_param_sets:
        response = market_client.get(
            "/api/screener",
            params=params,
            headers=auth_headers,
        )
        assert response.status_code == 422, params


def test_screener_pagination_and_page_size_limits(
    market_client: TestClient,
    auth_headers: dict[str, str],
    screener_data: None,
) -> None:
    page1 = market_client.get(
        "/api/screener",
        params={
            "sort_by": "symbol",
            "sort_dir": "asc",
            "page": 1,
            "page_size": 3,
        },
        headers=auth_headers,
    )
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total"] == 8
    assert body1["page"] == 1
    assert body1["page_size"] == 3
    assert [item["symbol"] for item in body1["items"]] == [
        "HDFCBANK",
        "INFY",
        "ITC",
    ]

    page2 = market_client.get(
        "/api/screener",
        params={
            "sort_by": "symbol",
            "sort_dir": "asc",
            "page": 2,
            "page_size": 3,
        },
        headers=auth_headers,
    )
    assert page2.status_code == 200
    assert [item["symbol"] for item in page2.json()["items"]] == [
        "MARUTI",
        "NULLCO",
        "SBIN",
    ]

    page3 = market_client.get(
        "/api/screener",
        params={
            "sort_by": "symbol",
            "sort_dir": "asc",
            "page": 3,
            "page_size": 3,
        },
        headers=auth_headers,
    )
    assert page3.status_code == 200
    assert [item["symbol"] for item in page3.json()["items"]] == ["TCS", "WIPRO"]

    max_size = market_client.get(
        "/api/screener",
        params={"page_size": 100},
        headers=auth_headers,
    )
    assert max_size.status_code == 200
    assert len(max_size.json()["items"]) == 8
    assert max_size.json()["page_size"] == 100


def test_screener_search_escapes_like_wildcards(
    market_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_company(session, "A_CORP", name="Alpha Corp")
        _make_company(session, "AXCORP", name="AX Corp")
        _make_company(session, "PCT50", name="Growth 50% Ltd")
        _make_company(session, "PCT500", name="Growth 500 Ltd")
        session.commit()

    cases = [
        ("A_CORP", {"A_CORP"}),
        ("_", {"A_CORP"}),
        ("50%", {"PCT50"}),
    ]
    for query, expected in cases:
        response = market_client.get(
            "/api/screener",
            params={"q": query, "sort_by": "symbol", "sort_dir": "asc"},
            headers=auth_headers,
        )
        assert response.status_code == 200, query
        assert {
            item["symbol"] for item in response.json()["items"]
        } == expected
