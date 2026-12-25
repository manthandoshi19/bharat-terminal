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
from app.models.price_history import PriceHistory
from app.models.user import User


@pytest.fixture()
def company_client(db_engine: Engine) -> Generator[TestClient, None, None]:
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
            email="company.tester@example.com",
            full_name="Company Tester",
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
    market_cap_cr: str = "1285000.00",
    pe_ratio: str | None = "28.40",
    pb_ratio: str | None = "13.80",
    roe_pct: str | None = "50.20",
    dividend_yield_pct: str | None = "1.60",
    last_price: str = "4125.00",
    change_pct: str = "0.50",
    week_52_high: str | None = "4537.50",
    week_52_low: str | None = "3712.50",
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
        week_52_high=Decimal(week_52_high) if week_52_high is not None else None,
        week_52_low=Decimal(week_52_low) if week_52_low is not None else None,
        is_simulated=True,
    )
    session.add(company)
    session.flush()
    return company


def _add_price_bars(
    session: Session,
    company: Company,
    bars: list[tuple[date, str, str, str, str, int]],
) -> None:
    for trade_date, open_price, high, low, close, volume in bars:
        session.add(
            PriceHistory(
                company_id=company.id,
                trade_date=trade_date,
                open=Decimal(open_price),
                high=Decimal(high),
                low=Decimal(low),
                close=Decimal(close),
                volume=volume,
                is_simulated=True,
            )
        )


# ---------------------------------------------------------------------------
# Company profile
# ---------------------------------------------------------------------------


def test_company_profile_and_history_require_authentication(
    company_client: TestClient,
) -> None:
    for path in (
        "/api/companies/TCS",
        "/api/companies/TCS/history",
    ):
        response = company_client.get(path)
        assert response.status_code == 401, path
        assert response.headers.get("WWW-Authenticate") == "Bearer"

        invalid = company_client.get(
            path,
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        assert invalid.status_code == 401, path


def test_company_profile_returns_all_fields_and_decimal_values(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_company(
            session,
            "TCS",
            name="Tata Consultancy Services",
            exchange=Exchange.NSE,
            sector="Information Technology",
            industry="IT Services",
            market_cap_cr="1285000.00",
            pe_ratio="28.40",
            pb_ratio="13.80",
            roe_pct="50.20",
            dividend_yield_pct="1.60",
            last_price="4125.00",
            change_pct="0.50",
            week_52_high="4537.50",
            week_52_low="3712.50",
        )
        session.commit()

    response = company_client.get("/api/companies/TCS", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["is_simulated"] is True
    assert body["symbol"] == "TCS"
    assert body["name"] == "Tata Consultancy Services"
    assert body["exchange"] == "NSE"
    assert body["sector"] == "Information Technology"
    assert body["industry"] == "IT Services"
    assert body["description"] is None
    assert body["website"] is None
    assert _dec(body["market_cap_cr"]) == Decimal("1285000.00")
    assert _dec(body["pe_ratio"]) == Decimal("28.40")
    assert _dec(body["pb_ratio"]) == Decimal("13.80")
    assert _dec(body["roe_pct"]) == Decimal("50.20")
    assert _dec(body["dividend_yield_pct"]) == Decimal("1.60")
    assert _dec(body["last_price"]) == Decimal("4125.00")
    assert _dec(body["change_pct"]) == Decimal("0.50")
    assert _dec(body["week_52_high"]) == Decimal("4537.50")
    assert _dec(body["week_52_low"]) == Decimal("3712.50")


def test_company_profile_handles_nullable_financial_fields(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_company(
            session,
            "NULLCO",
            name="Null Financials Limited",
            pe_ratio=None,
            pb_ratio=None,
            roe_pct=None,
            dividend_yield_pct=None,
            week_52_high=None,
            week_52_low=None,
        )
        session.commit()

    response = company_client.get(
        "/api/companies/nullco",
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "NULLCO"
    assert body["is_simulated"] is True
    assert body["pe_ratio"] is None
    assert body["pb_ratio"] is None
    assert body["roe_pct"] is None
    assert body["dividend_yield_pct"] is None
    assert body["week_52_high"] is None
    assert body["week_52_low"] is None
    assert _dec(body["market_cap_cr"]) == Decimal("1285000.00")
    assert _dec(body["last_price"]) == Decimal("4125.00")


def test_company_profile_unknown_symbol_returns_404(
    company_client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    response = company_client.get(
        "/api/companies/DOESNOTEXIST",
        headers=auth_headers,
    )
    assert response.status_code == 404


def test_company_profile_duplicate_symbol_returns_409_without_exchange(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_company(
            session,
            "DUPE",
            name="Dupe NSE Limited",
            exchange=Exchange.NSE,
            last_price="100.00",
        )
        _make_company(
            session,
            "DUPE",
            name="Dupe BSE Limited",
            exchange=Exchange.BSE,
            last_price="200.00",
        )
        session.commit()

    ambiguous = company_client.get(
        "/api/companies/DUPE",
        headers=auth_headers,
    )
    assert ambiguous.status_code == 409

    nse = company_client.get(
        "/api/companies/DUPE",
        params={"exchange": "NSE"},
        headers=auth_headers,
    )
    assert nse.status_code == 200
    assert nse.json()["name"] == "Dupe NSE Limited"
    assert nse.json()["exchange"] == "NSE"
    assert _dec(nse.json()["last_price"]) == Decimal("100.00")

    bse = company_client.get(
        "/api/companies/DUPE",
        params={"exchange": "BSE"},
        headers=auth_headers,
    )
    assert bse.status_code == 200
    assert bse.json()["name"] == "Dupe BSE Limited"
    assert bse.json()["exchange"] == "BSE"
    assert _dec(bse.json()["last_price"]) == Decimal("200.00")


def test_company_profile_rejects_invalid_exchange(
    company_client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    response = company_client.get(
        "/api/companies/TCS",
        params={"exchange": "NYSE"},
        headers=auth_headers,
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Company price history
# ---------------------------------------------------------------------------


def test_company_history_returns_latest_bars_in_ascending_order(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        company = _make_company(session, "TCS", name="Tata Consultancy Services")
        _add_price_bars(
            session,
            company,
            [
                (date(2026, 12, 1), "4100.00", "4130.00", "4090.00", "4125.00", 1000),
                (date(2026, 12, 2), "4125.00", "4160.00", "4110.00", "4150.00", 1100),
                (date(2026, 12, 3), "4150.00", "4190.00", "4140.00", "4180.00", 1200),
                (date(2026, 12, 4), "4180.00", "4210.00", "4170.00", "4200.00", 1300),
                (date(2026, 12, 5), "4200.00", "4230.00", "4190.00", "4225.00", 1400),
            ],
        )
        session.commit()

    response = company_client.get(
        "/api/companies/TCS/history",
        params={"days": 3},
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["is_simulated"] is True
    assert body["company"]["symbol"] == "TCS"
    history = body["history"]
    assert len(history) == 3
    assert [bar["date"] for bar in history] == [
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
    ]
    assert [_dec(bar["open"]) for bar in history] == [
        Decimal("4150.00"),
        Decimal("4180.00"),
        Decimal("4200.00"),
    ]
    assert [_dec(bar["high"]) for bar in history] == [
        Decimal("4190.00"),
        Decimal("4210.00"),
        Decimal("4230.00"),
    ]
    assert [_dec(bar["low"]) for bar in history] == [
        Decimal("4140.00"),
        Decimal("4170.00"),
        Decimal("4190.00"),
    ]
    assert [_dec(bar["close"]) for bar in history] == [
        Decimal("4180.00"),
        Decimal("4200.00"),
        Decimal("4225.00"),
    ]
    assert [bar["volume"] for bar in history] == [1200, 1300, 1400]
    assert set(history[0]) == {
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    }


def test_company_history_defaults_to_90_days(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        company = _make_company(session, "LONGHIST")
        start = date(2026, 1, 1)
        _add_price_bars(
            session,
            company,
            [
                (
                    start + timedelta(days=offset),
                    "100.00",
                    "101.00",
                    "99.00",
                    "100.50",
                    500 + offset,
                )
                for offset in range(100)
            ],
        )
        session.commit()

    response = company_client.get(
        "/api/companies/LONGHIST/history",
        headers=auth_headers,
    )

    assert response.status_code == 200
    history = response.json()["history"]
    assert len(history) == 90
    assert history[0]["date"] == (date(2026, 1, 1) + timedelta(days=10)).isoformat()
    assert history[-1]["date"] == (date(2026, 1, 1) + timedelta(days=99)).isoformat()
    assert [bar["date"] for bar in history] == sorted(
        bar["date"] for bar in history
    )


def test_company_history_long_ranges_return_distinct_latest_periods(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    start = date(2026, 1, 1)
    with Session(db_engine) as session:
        company = _make_company(session, "LONGRANGE")
        _add_price_bars(
            session,
            company,
            [
                (
                    start + timedelta(days=offset),
                    "100.00",
                    "101.00",
                    "99.00",
                    "100.50",
                    100 + offset,
                )
                for offset in range(200)
            ],
        )
        session.commit()

    response_180 = company_client.get(
        "/api/companies/LONGRANGE/history",
        params={"days": 180},
        headers=auth_headers,
    )
    response_365 = company_client.get(
        "/api/companies/LONGRANGE/history",
        params={"days": 365},
        headers=auth_headers,
    )

    assert response_180.status_code == 200
    assert response_365.status_code == 200
    history_180 = response_180.json()["history"]
    history_365 = response_365.json()["history"]
    assert len(history_180) == 180
    assert len(history_365) == 200
    assert history_180[0]["date"] == (start + timedelta(days=20)).isoformat()
    assert history_180[-1]["date"] == (start + timedelta(days=199)).isoformat()
    assert history_365[0]["date"] == start.isoformat()
    assert history_365[-1]["date"] == (start + timedelta(days=199)).isoformat()


@pytest.mark.parametrize("days", ["0", "366", "-1", "abc"])
def test_company_history_rejects_invalid_days(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
    days: str,
) -> None:
    with Session(db_engine) as session:
        _make_company(session, "TCS")
        session.commit()

    response = company_client.get(
        "/api/companies/TCS/history",
        params={"days": days},
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_company_history_unknown_symbol_returns_404(
    company_client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    response = company_client.get(
        "/api/companies/DOESNOTEXIST/history",
        headers=auth_headers,
    )
    assert response.status_code == 404


def test_company_history_returns_empty_list_when_no_history(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        _make_company(session, "NOHIST", name="No History Limited")
        session.commit()

    response = company_client.get(
        "/api/companies/NOHIST/history",
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["is_simulated"] is True
    assert body["company"]["symbol"] == "NOHIST"
    assert body["history"] == []


def test_company_history_duplicate_symbol_requires_exchange(
    company_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    with Session(db_engine) as session:
        nse = _make_company(
            session,
            "DUPE",
            name="Dupe NSE Limited",
            exchange=Exchange.NSE,
            last_price="100.00",
        )
        bse = _make_company(
            session,
            "DUPE",
            name="Dupe BSE Limited",
            exchange=Exchange.BSE,
            last_price="200.00",
        )
        _add_price_bars(
            session,
            nse,
            [(date(2026, 12, 1), "100.00", "105.00", "95.00", "102.00", 100)],
        )
        _add_price_bars(
            session,
            bse,
            [(date(2026, 12, 1), "200.00", "205.00", "195.00", "202.00", 200)],
        )
        session.commit()

    ambiguous = company_client.get(
        "/api/companies/DUPE/history",
        headers=auth_headers,
    )
    assert ambiguous.status_code == 409

    nse_response = company_client.get(
        "/api/companies/DUPE/history",
        params={"exchange": "NSE"},
        headers=auth_headers,
    )
    assert nse_response.status_code == 200
    assert nse_response.json()["company"]["exchange"] == "NSE"
    assert nse_response.json()["history"][0]["volume"] == 100

    bse_response = company_client.get(
        "/api/companies/DUPE/history",
        params={"exchange": "BSE"},
        headers=auth_headers,
    )
    assert bse_response.status_code == 200
    assert bse_response.json()["company"]["exchange"] == "BSE"
    assert bse_response.json()["history"][0]["volume"] == 200
