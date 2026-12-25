from __future__ import annotations

from collections.abc import Generator
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.routes.assistant import get_gemini_service
from app.core.rate_limit import reset_assistant_rate_limit
from app.services.session_service import create_authenticated_session
from app.core.security import create_access_token
from app.main import app
from app.models.company import Company
from app.models.enums import Exchange, NewsCategory
from app.models.market_index import IndexHistory, MarketIndex
from app.models.news_filing import NewsFiling
from app.models.price_history import PriceHistory
from app.models.user import User
from app.services.assistant_context_service import build_financial_context
from app.services.provenance import provenance_is_simulated
from app.services.quote_service import RecentClose, resolve_latest_quote


class _FakeGeminiService:
    model = "gemini-2.5-flash"

    def __init__(self, reply: str = "Test reply") -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        self.prompts.append(prompt)
        return self.reply


@pytest.fixture()
def api_client(db_engine: Engine) -> Generator[TestClient, None, None]:
    reset_assistant_rate_limit()

    def override_get_db() -> Generator[Session, None, None]:
        with Session(db_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_gemini_service, None)
        reset_assistant_rate_limit()


def _dec(value: object) -> Decimal:
    return Decimal(str(value))


def _auth_headers(db_engine: Engine, email: str = "m67@example.com") -> dict[str, str]:
    with Session(db_engine) as session:
        user = User(
            email=email,
            full_name="Integrity Tester",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
        session.add(user)
        session.commit()
        user_id = user.id
        issued = create_authenticated_session(session, user_id=user_id)
    return {"Authorization": f"Bearer {create_access_token(user_id, session_id=str(issued.session.id))}"}


def _make_company(
    session: Session,
    symbol: str,
    *,
    name: str | None = None,
    exchange: Exchange = Exchange.NSE,
    last_price: str = "4125.00",
    change_pct: str = "0.50",
    is_simulated: bool = True,
    market_cap_cr: str = "1285000.00",
) -> Company:
    company = Company(
        symbol=symbol,
        name=name or f"{symbol} Limited",
        exchange=exchange,
        sector="Information Technology",
        industry="IT Services",
        market_cap_cr=Decimal(market_cap_cr),
        pe_ratio=Decimal("28.40"),
        pb_ratio=Decimal("13.80"),
        roe_pct=Decimal("50.20"),
        dividend_yield_pct=Decimal("1.60"),
        last_price=Decimal(last_price),
        change_pct=Decimal(change_pct),
        week_52_high=Decimal("4537.50"),
        week_52_low=Decimal("3712.50"),
        is_simulated=is_simulated,
    )
    session.add(company)
    session.flush()
    return company


def _add_price_bars(
    session: Session,
    company: Company,
    closes: list[str],
    *,
    is_simulated: bool = True,
) -> None:
    for index, close in enumerate(closes):
        value = Decimal(close)
        session.add(
            PriceHistory(
                company_id=company.id,
                trade_date=date(2026, 12, 1 + index),
                open=value,
                high=value,
                low=value,
                close=value,
                volume=1000,
                is_simulated=is_simulated,
            )
        )


def _make_index(
    session: Session,
    symbol: str,
    *,
    name: str | None = None,
    exchange: Exchange = Exchange.NSE,
    last_value: str = "1000.00",
    change_pct: str = "0.00",
    is_simulated: bool = True,
) -> MarketIndex:
    index = MarketIndex(
        symbol=symbol,
        name=name or symbol,
        exchange=exchange,
        last_value=Decimal(last_value),
        change_pct=Decimal(change_pct),
        is_simulated=is_simulated,
    )
    session.add(index)
    session.flush()
    return index


def _add_index_bars(
    session: Session,
    index: MarketIndex,
    closes: list[str],
    *,
    is_simulated: bool = True,
) -> None:
    for offset, close in enumerate(closes):
        value = Decimal(close)
        session.add(
            IndexHistory(
                index_id=index.id,
                trade_date=date(2026, 12, 1 + offset),
                open=value,
                high=value,
                low=value,
                close=value,
                is_simulated=is_simulated,
            )
        )


# ---------------------------------------------------------------------------
# M6: provenance
# ---------------------------------------------------------------------------


class _ProvenanceRecord:
    def __init__(self, flag: object) -> None:
        self.is_simulated = flag


def test_provenance_helper_handles_all_non_simulated_mixed_and_empty() -> None:
    # Empty/unclassifiable data is conservatively simulated.
    assert provenance_is_simulated([]) is True
    assert provenance_is_simulated([], []) is True
    assert provenance_is_simulated([object()]) is True
    assert provenance_is_simulated([_ProvenanceRecord(None)]) is True
    assert provenance_is_simulated([_ProvenanceRecord("unknown")]) is True

    # All simulated records -> simulated.
    assert provenance_is_simulated([True, True]) is True
    assert provenance_is_simulated([_ProvenanceRecord(True)]) is True

    # All explicitly non-simulated records -> not simulated.
    assert provenance_is_simulated([False, False]) is False
    assert provenance_is_simulated([], [_ProvenanceRecord(False)]) is False

    # Any simulated record in any nested group -> simulated.
    assert provenance_is_simulated([True, False]) is True
    assert provenance_is_simulated([False], [True]) is True
    assert provenance_is_simulated(
        [_ProvenanceRecord(False)], [_ProvenanceRecord(True)]
    ) is True
    assert provenance_is_simulated(
        [False], [_ProvenanceRecord(False)], [object()]
    ) is True


def test_resolve_latest_quote_uses_history_pair_and_decimal_rounding() -> None:
    quote = resolve_latest_quote(
        stored_price=Decimal("99.99"),
        stored_change_pct=Decimal("-5.00"),
        stored_is_simulated=True,
        recent_closes=[
            RecentClose(Decimal("123.45"), True),
            RecentClose(Decimal("120.00"), True),
        ],
    )
    assert quote.price == Decimal("123.45")
    assert quote.change_pct == Decimal("2.88")
    assert quote.is_simulated is True

    non_simulated = resolve_latest_quote(
        stored_price=Decimal("100.00"),
        stored_change_pct=Decimal("1.00"),
        stored_is_simulated=False,
        recent_closes=[
            RecentClose(Decimal("110.00"), False),
            RecentClose(Decimal("100.00"), False),
        ],
    )
    assert non_simulated.price == Decimal("110.00")
    assert non_simulated.change_pct == Decimal("10.00")
    assert non_simulated.is_simulated is False


def test_resolve_latest_quote_falls_back_to_coherent_stored_snapshot() -> None:
    no_history = resolve_latest_quote(
        stored_price=Decimal("50.00"),
        stored_change_pct=Decimal("-2.50"),
        stored_is_simulated=True,
        recent_closes=[],
    )
    assert (no_history.price, no_history.change_pct) == (
        Decimal("50.00"),
        Decimal("-2.50"),
    )
    assert no_history.is_simulated is True

    one_bar = resolve_latest_quote(
        stored_price=Decimal("50.00"),
        stored_change_pct=Decimal("0.00"),
        stored_is_simulated=False,
        recent_closes=[RecentClose(Decimal("60.00"), False)],
    )
    assert (one_bar.price, one_bar.change_pct) == (
        Decimal("50.00"),
        Decimal("0.00"),
    )
    assert one_bar.is_simulated is False


def test_non_simulated_records_are_reported_as_non_simulated_across_apis(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    headers = _auth_headers(db_engine, "m6.nonsim@example.com")
    with Session(db_engine) as session:
        company = _make_company(
            session,
            "NSIM",
            name="Non Simulated Company",
            last_price="210.00",
            change_pct="-0.50",
            is_simulated=False,
        )
        _add_price_bars(session, company, ["200.00", "210.00"], is_simulated=False)
        index = _make_index(
            session,
            "NIDX",
            name="Non Sim Index",
            last_value="1000.00",
            change_pct="0.00",
            is_simulated=False,
        )
        _add_index_bars(session, index, ["1000.00", "1010.00"], is_simulated=False)
        company_id = company.id
        session.commit()

    profile = api_client.get("/api/companies/NSIM", headers=headers)
    assert profile.status_code == 200
    profile_body = profile.json()
    assert profile_body["is_simulated"] is False
    assert _dec(profile_body["last_price"]) == Decimal("210.00")
    assert _dec(profile_body["change_pct"]) == Decimal("5.00")

    history = api_client.get(
        "/api/companies/NSIM/history", params={"days": 30}, headers=headers
    )
    assert history.status_code == 200
    history_body = history.json()
    assert history_body["is_simulated"] is False
    assert history_body["company"]["is_simulated"] is False
    assert _dec(history_body["company"]["last_price"]) == Decimal("210.00")
    assert _dec(history_body["company"]["change_pct"]) == Decimal("5.00")

    screener = api_client.get(
        "/api/screener", params={"q": "NSIM"}, headers=headers
    )
    assert screener.status_code == 200
    screener_body = screener.json()
    assert screener_body["is_simulated"] is False
    assert screener_body["items"][0]["is_simulated"] is False
    assert _dec(screener_body["items"][0]["last_price"]) == Decimal("210.00")
    assert _dec(screener_body["items"][0]["change_pct"]) == Decimal("5.00")

    dashboard = api_client.get("/api/market/dashboard", headers=headers)
    assert dashboard.status_code == 200
    dashboard_body = dashboard.json()
    assert dashboard_body["is_simulated"] is False
    dashboard_index = dashboard_body["indices"][0]
    assert dashboard_index["is_simulated"] is False
    assert _dec(dashboard_index["last_value"]) == Decimal("1010.00")
    assert _dec(dashboard_index["change_pct"]) == Decimal("1.00")
    movers = {
        item["symbol"]: item
        for item in dashboard_body["top_gainers"]
        + dashboard_body["top_losers"]
    }
    assert movers["NSIM"]["is_simulated"] is False
    assert _dec(movers["NSIM"]["last_price"]) == Decimal("210.00")
    assert _dec(movers["NSIM"]["change_pct"]) == Decimal("5.00")

    index_history = api_client.get(
        "/api/market/indices/NIDX/history",
        params={"days": 30},
        headers=headers,
    )
    assert index_history.status_code == 200
    index_history_body = index_history.json()
    assert index_history_body["is_simulated"] is False
    assert index_history_body["index"]["is_simulated"] is False
    assert _dec(index_history_body["index"]["last_value"]) == Decimal("1010.00")
    assert _dec(index_history_body["index"]["change_pct"]) == Decimal("1.00")

    watchlist = api_client.post(
        "/api/watchlists", json={"name": "Non-Sim List"}, headers=headers
    )
    assert watchlist.status_code == 201
    watchlist_id = watchlist.json()["id"]
    added = api_client.post(
        f"/api/watchlists/{watchlist_id}/items",
        json={"company_id": company_id},
        headers=headers,
    )
    assert added.status_code == 201
    assert added.json()["is_simulated"] is False
    assert _dec(added.json()["last_price"]) == Decimal("210.00")
    assert _dec(added.json()["change_pct"]) == Decimal("5.00")
    listed_items = api_client.get(
        f"/api/watchlists/{watchlist_id}/items", headers=headers
    )
    assert listed_items.json()[0]["is_simulated"] is False

    alert = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": "ABOVE",
            "target_price": "220.00",
        },
        headers=headers,
    )
    assert alert.status_code == 201
    assert alert.json()["is_simulated"] is False
    assert _dec(alert.json()["last_price"]) == Decimal("210.00")
    assert _dec(alert.json()["change_pct"]) == Decimal("5.00")
    listed_alerts = api_client.get("/api/alerts", headers=headers)
    assert listed_alerts.json()[0]["is_simulated"] is False

    with Session(db_engine) as session:
        context = build_financial_context(session, prompt="Analyse NSIM")
    assert context.is_simulated is False
    assert context.matched_company_count == 1
    assert "[NON-SIMULATED]" in context.text
    assert "price_inr=210.00, chg=5.00%" in context.text
    assert "last=1010.00, chg=1.00%" in context.text


def test_mixed_provenance_returns_simulated_true_across_apis_and_ai(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    headers = _auth_headers(db_engine, "m6.mixed@example.com")
    with Session(db_engine) as session:
        mixed_company = _make_company(
            session,
            "MIXA",
            name="Mixed Asset Limited",
            last_price="99.99",
            change_pct="-5.00",
            is_simulated=True,
        )
        _add_price_bars(
            session, mixed_company, ["100.00", "110.00"], is_simulated=False
        )
        real_company = _make_company(
            session,
            "REALA",
            name="Real Asset Limited",
            last_price="190.00",
            change_pct="0.00",
            is_simulated=False,
        )
        _add_price_bars(
            session, real_company, ["200.00", "210.00"], is_simulated=False
        )
        mixed_index = _make_index(
            session,
            "MIXIDX",
            name="Mixed Index",
            last_value="999.00",
            change_pct="0.00",
            is_simulated=True,
        )
        _add_index_bars(
            session, mixed_index, ["1000.00", "1010.00"], is_simulated=False
        )
        real_index = _make_index(
            session,
            "REALIDX",
            name="Real Index",
            last_value="1999.00",
            change_pct="0.00",
            is_simulated=False,
        )
        _add_index_bars(
            session, real_index, ["2000.00", "2020.00"], is_simulated=False
        )
        mixed_id = mixed_company.id
        real_id = real_company.id
        session.commit()

    mixed_profile = api_client.get("/api/companies/MIXA", headers=headers)
    assert mixed_profile.status_code == 200
    assert mixed_profile.json()["is_simulated"] is True
    assert _dec(mixed_profile.json()["last_price"]) == Decimal("110.00")
    real_profile = api_client.get("/api/companies/REALA", headers=headers)
    assert real_profile.status_code == 200
    assert real_profile.json()["is_simulated"] is False
    assert _dec(real_profile.json()["last_price"]) == Decimal("210.00")

    mixed_history = api_client.get(
        "/api/companies/MIXA/history", params={"days": 30}, headers=headers
    )
    assert mixed_history.status_code == 200
    assert mixed_history.json()["is_simulated"] is True
    real_history = api_client.get(
        "/api/companies/REALA/history", params={"days": 30}, headers=headers
    )
    assert real_history.status_code == 200
    assert real_history.json()["is_simulated"] is False

    dashboard = api_client.get("/api/market/dashboard", headers=headers)
    assert dashboard.status_code == 200
    dashboard_body = dashboard.json()
    assert dashboard_body["is_simulated"] is True
    indices = {item["symbol"]: item for item in dashboard_body["indices"]}
    assert indices["MIXIDX"]["is_simulated"] is True
    assert indices["REALIDX"]["is_simulated"] is False
    movers = {
        item["symbol"]: item
        for item in dashboard_body["top_gainers"]
        + dashboard_body["top_losers"]
    }
    assert movers["MIXA"]["is_simulated"] is True
    assert movers["REALA"]["is_simulated"] is False

    screener = api_client.get("/api/screener", headers=headers)
    assert screener.status_code == 200
    screener_body = screener.json()
    assert screener_body["is_simulated"] is True
    screened = {item["symbol"]: item for item in screener_body["items"]}
    assert screened["MIXA"]["is_simulated"] is True
    assert screened["REALA"]["is_simulated"] is False

    watchlist = api_client.post(
        "/api/watchlists", json={"name": "Mixed List"}, headers=headers
    )
    assert watchlist.status_code == 201
    watchlist_id = watchlist.json()["id"]
    for company_id, expected in ((mixed_id, True), (real_id, False)):
        added = api_client.post(
            f"/api/watchlists/{watchlist_id}/items",
            json={"company_id": company_id},
            headers=headers,
        )
        assert added.status_code == 201
        assert added.json()["is_simulated"] is expected
    listed_items = {
        item["symbol"]: item
        for item in api_client.get(
            f"/api/watchlists/{watchlist_id}/items", headers=headers
        ).json()
    }
    assert listed_items["MIXA"]["is_simulated"] is True
    assert listed_items["REALA"]["is_simulated"] is False

    for company_id, expected in ((mixed_id, True), (real_id, False)):
        created = api_client.post(
            "/api/alerts",
            json={
                "company_id": company_id,
                "condition": "ABOVE",
                "target_price": "250.00",
            },
            headers=headers,
        )
        assert created.status_code == 201
        assert created.json()["is_simulated"] is expected
    listed_alerts = {
        item["symbol"]: item
        for item in api_client.get("/api/alerts", headers=headers).json()
    }
    assert listed_alerts["MIXA"]["is_simulated"] is True
    assert listed_alerts["REALA"]["is_simulated"] is False

    with Session(db_engine) as session:
        context = build_financial_context(
            session, prompt="Compare MIXA and REALA"
        )
    assert context.is_simulated is True
    assert context.matched_company_count == 2
    assert "Mixed Asset Limited (MIXA, NSE) [MIXED PROVENANCE]" in context.text
    assert "Real Asset Limited (REALA, NSE) [NON-SIMULATED]" in context.text

    fake = _FakeGeminiService()
    app.dependency_overrides[get_gemini_service] = lambda: fake
    chat = api_client.post(
        "/api/assistant/chat",
        json={"message": "Compare MIXA and REALA"},
        headers=headers,
    )
    assert chat.status_code == 200
    assert chat.json()["is_simulated"] is True


def test_context_provenance_labels_mixed_and_ignores_unused_history(
    db_engine: Engine,
) -> None:
    with Session(db_engine) as session:
        company = _make_company(
            session,
            "MIXD",
            name="Mixed Provenance Limited",
            last_price="99.99",
            change_pct="-5.00",
            is_simulated=True,
        )
        _add_price_bars(
            session, company, ["100.00", "110.00"], is_simulated=False
        )
        index = _make_index(
            session,
            "FALLBACK",
            name="Fallback Index",
            last_value="456.78",
            change_pct="-0.50",
            is_simulated=False,
        )
        # Only one history bar exists, so the quote must fall back to the
        # stored snapshot and must not classify the unused simulated bar as
        # part of the displayed quote provenance.
        _add_index_bars(session, index, ["100.00"], is_simulated=True)
        session.commit()

    with Session(db_engine) as session:
        context = build_financial_context(session, prompt="Analyse MIXD")
    # Mixed context contains simulated records, so the response is simulated.
    assert context.is_simulated is True
    assert context.matched_company_count == 1
    assert "Mixed Provenance Limited (MIXD, NSE) [MIXED PROVENANCE]" in context.text
    assert "price_inr=110.00, chg=10.00%" in context.text
    assert "Fallback Index (FALLBACK, NSE) [NON-SIMULATED]" in context.text
    assert "last=456.78, chg=-0.50%" in context.text


def test_empty_responses_do_not_claim_live_data(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    headers = _auth_headers(db_engine, "m6.empty@example.com")

    dashboard = api_client.get("/api/market/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["indices"] == []
    assert dashboard.json()["is_simulated"] is True

    screener = api_client.get("/api/screener", headers=headers)
    assert screener.status_code == 200
    assert screener.json()["items"] == []
    assert screener.json()["is_simulated"] is True

    news = api_client.get("/api/news", headers=headers)
    assert news.status_code == 200
    assert news.json()["items"] == []
    assert news.json()["is_simulated"] is True

    with Session(db_engine) as session:
        context = build_financial_context(session, prompt="Tell me about TCS")
    assert context.is_simulated is True
    assert "No market index records" in context.text


# ---------------------------------------------------------------------------
# M7: unified latest price/change
# ---------------------------------------------------------------------------


def _seed_quote_scenario(db_engine: Engine) -> dict[str, int]:
    with Session(db_engine) as session:
        tcs = _make_company(
            session,
            "TCS",
            name="Tata Consultancy Services",
            last_price="99.99",
            change_pct="-5.00",
        )
        _add_price_bars(session, tcs, ["120.00", "123.45"])
        onehist = _make_company(
            session,
            "ONEHIST",
            name="One History Limited",
            last_price="50.00",
            change_pct="0.75",
        )
        _add_price_bars(session, onehist, ["60.00"])
        nohist = _make_company(
            session,
            "NOHIST",
            name="No History Limited",
            last_price="70.00",
            change_pct="-1.50",
        )

        nifty = _make_index(
            session,
            "NIFTY50",
            name="NIFTY 50",
            last_value="20000.00",
            change_pct="1.00",
        )
        _add_index_bars(session, nifty, ["100.00", "101.25"])
        sensex = _make_index(
            session,
            "SENSEX",
            name="SENSEX",
            exchange=Exchange.BSE,
            last_value="456.78",
            change_pct="-0.50",
        )
        _add_index_bars(session, sensex, ["460.00"])
        session.add(
            NewsFiling(
                company_id=tcs.id,
                title="TCS simulated update",
                category=NewsCategory.NEWS,
                source="SIMULATED - Bharat Terminal News Desk",
                summary="Simulated update.",
                published_at=datetime(2026, 12, 22, 9, 15, tzinfo=timezone.utc),
                is_simulated=True,
            )
        )
        session.commit()
        return {"tcs": tcs.id, "onehist": onehist.id}


def test_latest_price_and_change_are_consistent_across_apis_and_ai_context(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    headers = _auth_headers(db_engine, "m7.consistent@example.com")
    ids = _seed_quote_scenario(db_engine)

    expected_company_values = {
        "TCS": (Decimal("123.45"), Decimal("2.88")),
        "ONEHIST": (Decimal("50.00"), Decimal("0.75")),
        "NOHIST": (Decimal("70.00"), Decimal("-1.50")),
    }

    dashboard = api_client.get("/api/market/dashboard", headers=headers)
    assert dashboard.status_code == 200
    dashboard_body = dashboard.json()
    indices = {item["symbol"]: item for item in dashboard_body["indices"]}
    assert _dec(indices["NIFTY50"]["last_value"]) == Decimal("101.25")
    assert _dec(indices["NIFTY50"]["change_pct"]) == Decimal("1.25")
    assert _dec(indices["SENSEX"]["last_value"]) == Decimal("456.78")
    assert _dec(indices["SENSEX"]["change_pct"]) == Decimal("-0.50")
    movers = {
        item["symbol"]: item
        for item in dashboard_body["top_gainers"]
        + dashboard_body["top_losers"]
    }
    for symbol, (price, change) in expected_company_values.items():
        assert _dec(movers[symbol]["last_price"]) == price
        assert _dec(movers[symbol]["change_pct"]) == change

    screener = api_client.get(
        "/api/screener",
        params={"sort_by": "symbol", "sort_dir": "asc", "page_size": 100},
        headers=headers,
    )
    assert screener.status_code == 200
    screened = {item["symbol"]: item for item in screener.json()["items"]}
    for symbol, (price, change) in expected_company_values.items():
        assert _dec(screened[symbol]["last_price"]) == price
        assert _dec(screened[symbol]["change_pct"]) == change

    profile = api_client.get("/api/companies/TCS", headers=headers)
    assert profile.status_code == 200
    assert _dec(profile.json()["last_price"]) == Decimal("123.45")
    assert _dec(profile.json()["change_pct"]) == Decimal("2.88")
    history_one_day = api_client.get(
        "/api/companies/TCS/history", params={"days": 1}, headers=headers
    )
    assert history_one_day.status_code == 200
    history_body = history_one_day.json()
    assert _dec(history_body["company"]["last_price"]) == Decimal("123.45")
    assert _dec(history_body["company"]["change_pct"]) == Decimal("2.88")
    assert _dec(history_body["history"][-1]["close"]) == Decimal("123.45")

    for symbol, (price, change) in expected_company_values.items():
        response = api_client.get(f"/api/companies/{symbol}", headers=headers)
        assert response.status_code == 200
        assert _dec(response.json()["last_price"]) == price
        assert _dec(response.json()["change_pct"]) == change

    nifty_history = api_client.get(
        "/api/market/indices/NIFTY50/history",
        params={"days": 30},
        headers=headers,
    )
    assert nifty_history.status_code == 200
    assert _dec(nifty_history.json()["index"]["last_value"]) == Decimal("101.25")
    assert _dec(nifty_history.json()["index"]["change_pct"]) == Decimal("1.25")
    sensex_history = api_client.get(
        "/api/market/indices/SENSEX/history",
        params={"days": 30},
        headers=headers,
    )
    assert sensex_history.status_code == 200
    assert _dec(sensex_history.json()["index"]["last_value"]) == Decimal("456.78")
    assert _dec(sensex_history.json()["index"]["change_pct"]) == Decimal("-0.50")

    watchlist = api_client.post(
        "/api/watchlists", json={"name": "Quote Consistency"}, headers=headers
    )
    assert watchlist.status_code == 201
    watchlist_id = watchlist.json()["id"]
    for symbol in ("TCS", "ONEHIST"):
        added = api_client.post(
            f"/api/watchlists/{watchlist_id}/items",
            json={"company_id": ids[symbol.lower()]},
            headers=headers,
        )
        assert added.status_code == 201
        price, change = expected_company_values[symbol]
        assert _dec(added.json()["last_price"]) == price
        assert _dec(added.json()["change_pct"]) == change
    listed_items = api_client.get(
        f"/api/watchlists/{watchlist_id}/items", headers=headers
    )
    items_by_symbol = {item["symbol"]: item for item in listed_items.json()}
    for symbol in ("TCS", "ONEHIST"):
        price, change = expected_company_values[symbol]
        assert _dec(items_by_symbol[symbol]["last_price"]) == price
        assert _dec(items_by_symbol[symbol]["change_pct"]) == change

    for symbol, target in (("TCS", "130.00"), ("ONEHIST", "60.00")):
        created = api_client.post(
            "/api/alerts",
            json={
                "company_id": ids[symbol.lower()],
                "condition": "ABOVE",
                "target_price": target,
            },
            headers=headers,
        )
        assert created.status_code == 201
        price, change = expected_company_values[symbol]
        assert _dec(created.json()["last_price"]) == price
        assert _dec(created.json()["change_pct"]) == change
    listed_alerts = api_client.get("/api/alerts", headers=headers)
    alerts_by_symbol = {item["symbol"]: item for item in listed_alerts.json()}
    for symbol in ("TCS", "ONEHIST"):
        price, change = expected_company_values[symbol]
        assert _dec(alerts_by_symbol[symbol]["last_price"]) == price
        assert _dec(alerts_by_symbol[symbol]["change_pct"]) == change

    with Session(db_engine) as session:
        context = build_financial_context(
            session, prompt="Compare TCS, ONEHIST and NOHIST"
        )
    assert context.is_simulated is True
    assert context.matched_company_count == 3
    assert "NIFTY 50 (NIFTY50, NSE) [SIMULATED]: last=101.25, chg=1.25%" in context.text
    assert "SENSEX (SENSEX, BSE) [SIMULATED]: last=456.78, chg=-0.50%" in context.text
    assert "price_inr=123.45, chg=2.88%" in context.text
    assert "price_inr=50.00, chg=0.75%" in context.text
    assert "price_inr=70.00, chg=-1.50%" in context.text

    fake = _FakeGeminiService()
    app.dependency_overrides[get_gemini_service] = lambda: fake
    chat = api_client.post(
        "/api/assistant/chat",
        json={"message": "Compare TCS and ONEHIST"},
        headers=headers,
    )
    assert chat.status_code == 200
    assert chat.json()["is_simulated"] is True
    assert fake.prompts
    assert "price_inr=123.45, chg=2.88%" in fake.prompts[0]
    assert "price_inr=50.00, chg=0.75%" in fake.prompts[0]


def test_chat_response_provenance_follows_non_simulated_context(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    headers = _auth_headers(db_engine, "m6.chat.nonsim@example.com")
    with Session(db_engine) as session:
        company = _make_company(
            session,
            "NSIM",
            name="Non Simulated Company",
            last_price="210.00",
            change_pct="0.00",
            is_simulated=False,
        )
        _add_price_bars(session, company, ["200.00", "210.00"], is_simulated=False)
        session.commit()

    fake = _FakeGeminiService()
    app.dependency_overrides[get_gemini_service] = lambda: fake
    chat = api_client.post(
        "/api/assistant/chat",
        json={"message": "Analyse NSIM"},
        headers=headers,
    )
    assert chat.status_code == 200
    assert chat.json()["is_simulated"] is False
    assert "[NON-SIMULATED]" in fake.prompts[0]
