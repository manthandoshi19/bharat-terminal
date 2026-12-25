from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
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
from app.models.enums import Exchange, NewsCategory
from app.models.news_filing import NewsFiling
from app.models.user import User


@pytest.fixture()
def api_client(db_engine: Engine) -> Generator[TestClient, None, None]:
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
            email="news.tester@example.com",
            full_name="News Tester",
            password_hash="test-only-placeholder-not-a-real-hash",
        )
        session.add(user)
        session.commit()
        user_id = user.id
        issued = create_authenticated_session(session, user_id=user_id)
    return {"Authorization": f"Bearer {create_access_token(user_id, session_id=str(issued.session.id))}"}


def _make_company(
    db_engine: Engine,
    symbol: str,
    *,
    name: str | None = None,
    exchange: Exchange = Exchange.NSE,
) -> int:
    with Session(db_engine) as session:
        company = Company(
            symbol=symbol,
            name=name or f"{symbol} Limited",
            exchange=exchange,
            sector="Information Technology",
            industry="IT Services",
            market_cap_cr=Decimal("100000.00"),
            pe_ratio=Decimal("24.50"),
            pb_ratio=Decimal("6.10"),
            roe_pct=Decimal("21.40"),
            dividend_yield_pct=Decimal("1.20"),
            last_price=Decimal("1500.00"),
            change_pct=Decimal("0.85"),
            week_52_high=Decimal("1650.00"),
            week_52_low=Decimal("1220.00"),
            is_simulated=True,
        )
        session.add(company)
        session.commit()
        return company.id


def _add_news(
    db_engine: Engine,
    *,
    title: str,
    category: NewsCategory = NewsCategory.NEWS,
    source: str = "SIMULATED - Bharat Terminal News Desk",
    summary: str = "Simulated test summary content.",
    published_at: datetime | None = None,
    company_id: int | None = None,
    is_simulated: bool = True,
) -> int:
    with Session(db_engine) as session:
        record = NewsFiling(
            company_id=company_id,
            title=title,
            category=category,
            source=source,
            summary=summary,
            published_at=published_at
            or datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc),
            is_simulated=is_simulated,
        )
        session.add(record)
        session.commit()
        return record.id


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_news_endpoints_require_authentication(api_client: TestClient) -> None:
    for path in ("/api/news", "/api/news/1"):
        response = api_client.get(path)
        assert response.status_code == 401, path
        assert response.headers.get("WWW-Authenticate") == "Bearer"

        invalid = api_client.get(
            path,
            headers={"Authorization": "Bearer invalid-token"},
        )
        assert invalid.status_code == 401, path


def test_news_listing_pagination_and_default_ordering(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    company_id = _make_company(
        db_engine,
        "TCS",
        name="Tata Consultancy Services",
    )
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    for index in range(23):
        _add_news(
            db_engine,
            title=f"Simulated headline {index:02d}",
            summary=f"Simulated summary {index:02d}",
            category=(
                NewsCategory.NEWS
                if index % 2 == 0
                else NewsCategory.FILING
            ),
            published_at=base + timedelta(hours=index),
            company_id=company_id if index == 22 else None,
        )

    default_page = api_client.get("/api/news", headers=auth_headers)
    assert default_page.status_code == 200
    body = default_page.json()
    assert body["is_simulated"] is True
    assert body["total"] == 23
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert len(body["items"]) == 20
    assert [item["headline"] for item in body["items"][:3]] == [
        "Simulated headline 22",
        "Simulated headline 21",
        "Simulated headline 20",
    ]
    timestamps = [_parse_dt(item["published_at"]) for item in body["items"]]
    assert timestamps == sorted(timestamps, reverse=True)

    first = body["items"][0]
    assert set(first) == {
        "id",
        "headline",
        "summary",
        "category",
        "source",
        "published_at",
        "company_id",
        "company",
        "is_simulated",
    }
    assert first["id"] > 0
    assert first["summary"] == "Simulated summary 22"
    assert first["category"] == "NEWS"
    assert first["source"] == "SIMULATED - Bharat Terminal News Desk"
    assert first["company_id"] == company_id
    assert first["company"] == {
        "id": company_id,
        "symbol": "TCS",
        "name": "Tata Consultancy Services",
        "exchange": "NSE",
    }
    assert first["is_simulated"] is True

    second_page = api_client.get(
        "/api/news",
        params={"page": 2, "page_size": 20},
        headers=auth_headers,
    )
    assert second_page.status_code == 200
    second_body = second_page.json()
    assert second_body["total"] == 23
    assert second_body["page"] == 2
    assert second_body["page_size"] == 20
    assert [item["headline"] for item in second_body["items"]] == [
        "Simulated headline 02",
        "Simulated headline 01",
        "Simulated headline 00",
    ]

    custom_page = api_client.get(
        "/api/news",
        params={"page": 2, "page_size": 5},
        headers=auth_headers,
    )
    assert custom_page.status_code == 200
    custom_body = custom_page.json()
    assert custom_body["total"] == 23
    assert custom_body["page"] == 2
    assert custom_body["page_size"] == 5
    assert [item["headline"] for item in custom_body["items"]] == [
        "Simulated headline 17",
        "Simulated headline 16",
        "Simulated headline 15",
        "Simulated headline 14",
        "Simulated headline 13",
    ]


def test_news_search_matches_headline_and_summary(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    _add_news(
        db_engine,
        title="Jamnagar expansion plan announced",
        summary="Simulated refinery update.",
    )
    _add_news(
        db_engine,
        title="Quarterly operating update",
        summary="Simulated summary mentions Jamnagar commissioning timeline.",
    )
    _add_news(
        db_engine,
        title="Unrelated simulated headline",
        summary="No matching words here.",
    )

    headline_search = api_client.get(
        "/api/news",
        params={"q": "jamnagar"},
        headers=auth_headers,
    )
    assert headline_search.status_code == 200
    headline_body = headline_search.json()
    assert headline_body["total"] == 2
    assert {item["headline"] for item in headline_body["items"]} == {
        "Jamnagar expansion plan announced",
        "Quarterly operating update",
    }

    summary_search = api_client.get(
        "/api/news",
        params={"q": "commissioning"},
        headers=auth_headers,
    )
    assert summary_search.status_code == 200
    summary_body = summary_search.json()
    assert summary_body["total"] == 1
    assert summary_body["items"][0]["headline"] == "Quarterly operating update"

    blank_search = api_client.get(
        "/api/news",
        params={"q": "   "},
        headers=auth_headers,
    )
    assert blank_search.status_code == 200
    assert blank_search.json()["total"] == 3


def test_news_category_and_company_filters(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    tcs_id = _make_company(db_engine, "TCS", name="Tata Consultancy Services")
    infy_id = _make_company(db_engine, "INFY", name="Infosys Limited")
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

    _add_news(
        db_engine,
        title="TCS news headline",
        category=NewsCategory.NEWS,
        company_id=tcs_id,
        published_at=base,
    )
    _add_news(
        db_engine,
        title="TCS filing headline",
        category=NewsCategory.FILING,
        company_id=tcs_id,
        published_at=base + timedelta(hours=1),
    )
    _add_news(
        db_engine,
        title="Infosys news headline",
        category=NewsCategory.NEWS,
        company_id=infy_id,
        published_at=base + timedelta(hours=2),
    )
    _add_news(
        db_engine,
        title="Macro headline",
        category=NewsCategory.MACRO,
        company_id=None,
        published_at=base + timedelta(hours=3),
    )

    news = api_client.get(
        "/api/news",
        params={"category": "NEWS"},
        headers=auth_headers,
    )
    assert news.status_code == 200
    assert news.json()["total"] == 2
    assert {item["headline"] for item in news.json()["items"]} == {
        "TCS news headline",
        "Infosys news headline",
    }

    filings = api_client.get(
        "/api/news",
        params={"category": "FILING"},
        headers=auth_headers,
    )
    assert filings.status_code == 200
    assert [item["headline"] for item in filings.json()["items"]] == [
        "TCS filing headline"
    ]
    assert filings.json()["items"][0]["company"]["symbol"] == "TCS"

    macro = api_client.get(
        "/api/news",
        params={"category": "MACRO"},
        headers=auth_headers,
    )
    assert macro.status_code == 200
    assert macro.json()["total"] == 1
    assert macro.json()["items"][0]["company_id"] is None
    assert macro.json()["items"][0]["company"] is None

    company_news = api_client.get(
        "/api/news",
        params={"company_id": tcs_id},
        headers=auth_headers,
    )
    assert company_news.status_code == 200
    assert company_news.json()["total"] == 2
    assert {
        item["company_id"] for item in company_news.json()["items"]
    } == {tcs_id}

    combined = api_client.get(
        "/api/news",
        params={"company_id": tcs_id, "category": "FILING"},
        headers=auth_headers,
    )
    assert combined.status_code == 200
    assert combined.json()["total"] == 1
    assert combined.json()["items"][0]["headline"] == "TCS filing headline"

    unknown_company = api_client.get(
        "/api/news",
        params={"company_id": 999999},
        headers=auth_headers,
    )
    assert unknown_company.status_code == 200
    assert unknown_company.json()["total"] == 0
    assert unknown_company.json()["items"] == []


def test_news_sorting_asc_desc_with_deterministic_tie_breaker(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    first_id = _add_news(
        db_engine,
        title="Tie A",
        published_at=base + timedelta(hours=2),
    )
    second_id = _add_news(
        db_engine,
        title="Tie B",
        published_at=base + timedelta(hours=2),
    )
    oldest_id = _add_news(
        db_engine,
        title="Oldest",
        published_at=base,
    )

    descending = api_client.get(
        "/api/news",
        params={"sort_dir": "desc"},
        headers=auth_headers,
    )
    assert descending.status_code == 200
    assert [item["id"] for item in descending.json()["items"]] == [
        second_id,
        first_id,
        oldest_id,
    ]

    ascending = api_client.get(
        "/api/news",
        params={"sort_dir": "asc"},
        headers=auth_headers,
    )
    assert ascending.status_code == 200
    assert [item["id"] for item in ascending.json()["items"]] == [
        oldest_id,
        first_id,
        second_id,
    ]


@pytest.mark.parametrize(
    "params",
    [
        {"category": "INVALID"},
        {"category": "news"},
        {"page": "0"},
        {"page": "-1"},
        {"page": "abc"},
        {"page_size": "0"},
        {"page_size": "101"},
        {"page_size": "abc"},
        {"sort_dir": "sideways"},
        {"sort_dir": ""},
        {"company_id": "0"},
        {"company_id": "-5"},
        {"company_id": "abc"},
        {"q": "x" * 241},
    ],
)
def test_news_rejects_invalid_query_parameters(
    api_client: TestClient,
    auth_headers: dict[str, str],
    params: dict[str, str],
) -> None:
    response = api_client.get(
        "/api/news",
        params=params,
        headers=auth_headers,
    )
    assert response.status_code == 422, params


def test_news_search_escapes_like_wildcards(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    _add_news(
        db_engine,
        title="Growth 50% Limited",
        summary="Simulated margin 25% improvement.",
    )
    _add_news(
        db_engine,
        title="Growth 500 Limited",
        summary="Simulated margin 255 improvement.",
    )
    _add_news(
        db_engine,
        title="Alpha_Corp update",
        summary="Simulated underscore test.",
    )
    _add_news(
        db_engine,
        title="AlphaXCorp update",
        summary="Simulated wildcard test.",
    )

    percent_title = api_client.get(
        "/api/news",
        params={"q": "50%"},
        headers=auth_headers,
    )
    assert percent_title.status_code == 200
    assert [item["headline"] for item in percent_title.json()["items"]] == [
        "Growth 50% Limited"
    ]

    percent_summary = api_client.get(
        "/api/news",
        params={"q": "25%"},
        headers=auth_headers,
    )
    assert percent_summary.status_code == 200
    assert [
        item["headline"] for item in percent_summary.json()["items"]
    ] == ["Growth 50% Limited"]

    underscore = api_client.get(
        "/api/news",
        params={"q": "Alpha_Corp"},
        headers=auth_headers,
    )
    assert underscore.status_code == 200
    assert [
        item["headline"] for item in underscore.json()["items"]
    ] == ["Alpha_Corp update"]

    literal_percent = api_client.get(
        "/api/news",
        params={"q": "%"},
        headers=auth_headers,
    )
    assert literal_percent.status_code == 200
    assert [
        item["headline"] for item in literal_percent.json()["items"]
    ] == ["Growth 50% Limited"]


def test_news_detail_returns_company_and_preserves_nullable_fields(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    company_id = _make_company(
        db_engine,
        "TCS",
        name="Tata Consultancy Services",
        exchange=Exchange.NSE,
    )
    published_at = datetime(2026, 12, 22, 9, 15, tzinfo=timezone.utc)
    with_company_id = _add_news(
        db_engine,
        title="TCS reports simulated deal wins",
        category=NewsCategory.NEWS,
        source="SIMULATED - Bharat Terminal News Desk",
        summary="Simulated full summary for detail lookup.",
        published_at=published_at,
        company_id=company_id,
    )
    without_company_id = _add_news(
        db_engine,
        title="Simulated macro update",
        category=NewsCategory.MACRO,
        source="SIMULATED - Bharat Terminal Macro Desk",
        summary="Simulated macro summary.",
        published_at=published_at,
        company_id=None,
    )

    with_company = api_client.get(
        f"/api/news/{with_company_id}",
        headers=auth_headers,
    )
    assert with_company.status_code == 200
    body = with_company.json()
    assert body["id"] == with_company_id
    assert body["headline"] == "TCS reports simulated deal wins"
    assert body["summary"] == "Simulated full summary for detail lookup."
    assert body["category"] == "NEWS"
    assert body["source"] == "SIMULATED - Bharat Terminal News Desk"
    assert _parse_dt(body["published_at"]) == published_at
    assert body["company_id"] == company_id
    assert body["company"] == {
        "id": company_id,
        "symbol": "TCS",
        "name": "Tata Consultancy Services",
        "exchange": "NSE",
    }
    assert body["is_simulated"] is True

    without_company = api_client.get(
        f"/api/news/{without_company_id}",
        headers=auth_headers,
    )
    assert without_company.status_code == 200
    nullable_body = without_company.json()
    assert nullable_body["category"] == "MACRO"
    assert nullable_body["company_id"] is None
    assert nullable_body["company"] is None
    assert nullable_body["is_simulated"] is True


def test_news_detail_unknown_id_returns_404(
    api_client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    response = api_client.get("/api/news/999999", headers=auth_headers)
    assert response.status_code == 404


def test_news_search_handles_literal_backslash(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    _add_news(
        db_engine,
        title="Simulated path C:\\Reports\\TCS update",
        summary="Simulated report path with literal backslashes.",
    )
    _add_news(
        db_engine,
        title="Simulated path C:ReportsTCS update",
        summary="Simulated report path without backslashes.",
    )

    response = api_client.get(
        "/api/news",
        params={"q": "C:\\Reports"},
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["headline"] for item in body["items"]] == [
        "Simulated path C:\\Reports\\TCS update"
    ]
    assert body["is_simulated"] is True


def test_news_envelope_flag_reflects_returned_records(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    simulated_id = _add_news(
        db_engine,
        title="Simulated news record",
        category=NewsCategory.NEWS,
        is_simulated=True,
    )
    non_simulated_id = _add_news(
        db_engine,
        title="Non-simulated filing record",
        category=NewsCategory.FILING,
        is_simulated=False,
    )

    mixed = api_client.get("/api/news", headers=auth_headers)
    assert mixed.status_code == 200
    mixed_body = mixed.json()
    # Any simulated record in a mixed page keeps the simulated envelope flag.
    assert mixed_body["is_simulated"] is True
    items_by_id = {item["id"]: item for item in mixed_body["items"]}
    assert items_by_id[simulated_id]["is_simulated"] is True
    assert items_by_id[non_simulated_id]["is_simulated"] is False

    only_simulated = api_client.get(
        "/api/news",
        params={"category": "NEWS"},
        headers=auth_headers,
    )
    assert only_simulated.status_code == 200
    assert only_simulated.json()["is_simulated"] is True
    assert [item["id"] for item in only_simulated.json()["items"]] == [
        simulated_id
    ]

    only_non_simulated = api_client.get(
        "/api/news",
        params={"category": "FILING"},
        headers=auth_headers,
    )
    assert only_non_simulated.status_code == 200
    assert only_non_simulated.json()["is_simulated"] is False
    assert only_non_simulated.json()["items"][0]["is_simulated"] is False

    detail = api_client.get(
        f"/api/news/{non_simulated_id}",
        headers=auth_headers,
    )
    assert detail.status_code == 200
    assert detail.json()["is_simulated"] is False


def test_news_page_beyond_last_page_returns_empty_items(
    api_client: TestClient,
    db_engine: Engine,
    auth_headers: dict[str, str],
) -> None:
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    for index in range(3):
        _add_news(
            db_engine,
            title=f"Simulated page record {index}",
            published_at=base + timedelta(hours=index),
        )

    response = api_client.get(
        "/api/news",
        params={"page": 5, "page_size": 2},
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["page"] == 5
    assert body["page_size"] == 2
    assert body["items"] == []
    # An empty payload must not be presented as live/non-simulated data.
    assert body["is_simulated"] is True
