from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.session_service import create_authenticated_session
from app.core.security import create_access_token
from app.main import app
from app.models.company import Company
from app.models.enums import Exchange
from app.models.user import User
from app.models.watchlist import Watchlist, WatchlistItem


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


def _dec(value: object) -> Decimal:
    return Decimal(str(value))


def _make_user(
    db_engine: Engine,
    *,
    email: str,
    full_name: str = "Watchlist Tester",
) -> tuple[int, dict[str, str]]:
    with Session(db_engine) as session:
        user = User(
            email=email,
            full_name=full_name,
            password_hash="test-only-placeholder-not-a-real-hash",
        )
        session.add(user)
        session.commit()
        user_id = user.id
        issued = create_authenticated_session(session, user_id=user_id)
    return user_id, {"Authorization": f"Bearer {create_access_token(user_id, session_id=str(issued.session.id))}"}


def _make_company(
    db_engine: Engine,
    symbol: str = "TCS",
    *,
    name: str = "Tata Consultancy Services",
    exchange: Exchange = Exchange.NSE,
    last_price: str = "4125.00",
    change_pct: str = "0.50",
) -> int:
    with Session(db_engine) as session:
        company = Company(
            symbol=symbol,
            name=name,
            exchange=exchange,
            sector="Information Technology",
            industry="IT Services",
            market_cap_cr=Decimal("1285000.00"),
            pe_ratio=Decimal("28.40"),
            pb_ratio=Decimal("13.80"),
            roe_pct=Decimal("50.20"),
            dividend_yield_pct=Decimal("1.60"),
            last_price=Decimal(last_price),
            change_pct=Decimal(change_pct),
            week_52_high=Decimal("4537.50"),
            week_52_low=Decimal("3712.50"),
            is_simulated=True,
        )
        session.add(company)
        session.commit()
        return company.id


def _create_watchlist(
    client: TestClient,
    headers: dict[str, str],
    name: str,
) -> int:
    response = client.post(
        "/api/watchlists",
        json={"name": name},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/watchlists", None),
        ("POST", "/api/watchlists", {"name": "Core"}),
        ("PATCH", "/api/watchlists/1", {"name": "Renamed"}),
        ("DELETE", "/api/watchlists/1", None),
        ("GET", "/api/watchlists/1/items", None),
        ("POST", "/api/watchlists/1/items", {"company_id": 1}),
        ("DELETE", "/api/watchlists/1/items/1", None),
    ],
)
def test_watchlist_endpoints_require_authentication(
    api_client: TestClient,
    method: str,
    path: str,
    payload: dict[str, object] | None,
) -> None:
    response = api_client.request(method, path, json=payload)
    assert response.status_code == 401
    assert response.headers.get("WWW-Authenticate") == "Bearer"

    invalid = api_client.request(
        method,
        path,
        json=payload,
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert invalid.status_code == 401


def test_watchlist_crud_and_company_count(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="watch.crud@example.com")
    company_id = _make_company(db_engine)

    empty = api_client.get("/api/watchlists", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    created = api_client.post(
        "/api/watchlists",
        json={"name": "  Core Portfolio  "},
        headers=headers,
    )
    assert created.status_code == 201
    created_body = created.json()
    assert created_body["name"] == "Core Portfolio"
    assert created_body["company_count"] == 0
    assert created_body["created_at"]
    watchlist_id = int(created_body["id"])

    second = api_client.post(
        "/api/watchlists",
        json={"name": "Second List"},
        headers=headers,
    )
    assert second.status_code == 201
    second_id = int(second.json()["id"])

    added = api_client.post(
        f"/api/watchlists/{watchlist_id}/items",
        json={"company_id": company_id},
        headers=headers,
    )
    assert added.status_code == 201

    listed = api_client.get("/api/watchlists", headers=headers)
    assert listed.status_code == 200
    listed_body = listed.json()
    assert [item["name"] for item in listed_body] == [
        "Core Portfolio",
        "Second List",
    ]
    assert [item["company_count"] for item in listed_body] == [1, 0]

    renamed = api_client.patch(
        f"/api/watchlists/{watchlist_id}",
        json={"name": "  Renamed Portfolio  "},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renamed Portfolio"
    assert renamed.json()["company_count"] == 1
    assert renamed.json()["id"] == watchlist_id

    missing_patch = api_client.patch(
        "/api/watchlists/999999",
        json={"name": "Nope"},
        headers=headers,
    )
    assert missing_patch.status_code == 404

    deleted = api_client.delete(
        f"/api/watchlists/{second_id}",
        headers=headers,
    )
    assert deleted.status_code == 204
    assert deleted.content == b""

    remaining = api_client.get("/api/watchlists", headers=headers)
    assert remaining.status_code == 200
    assert [item["id"] for item in remaining.json()] == [watchlist_id]

    deleted_again = api_client.delete(
        f"/api/watchlists/{second_id}",
        headers=headers,
    )
    assert deleted_again.status_code == 404


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_watchlist_rejects_invalid_names(
    api_client: TestClient,
    db_engine: Engine,
    name: str,
) -> None:
    _user_id, headers = _make_user(db_engine, email="watch.names@example.com")
    response = api_client.post(
        "/api/watchlists",
        json={"name": name},
        headers=headers,
    )
    assert response.status_code == 422


def test_watchlist_duplicate_names_and_rename_conflict(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="watch.dupe@example.com")

    first = api_client.post(
        "/api/watchlists",
        json={"name": "Core"},
        headers=headers,
    )
    assert first.status_code == 201
    first_id = first.json()["id"]

    duplicate = api_client.post(
        "/api/watchlists",
        json={"name": "  Core  "},
        headers=headers,
    )
    assert duplicate.status_code == 409

    second = api_client.post(
        "/api/watchlists",
        json={"name": "Other"},
        headers=headers,
    )
    assert second.status_code == 201
    second_id = second.json()["id"]

    conflict_rename = api_client.patch(
        f"/api/watchlists/{second_id}",
        json={"name": "Core"},
        headers=headers,
    )
    assert conflict_rename.status_code == 409

    same_name = api_client.patch(
        f"/api/watchlists/{first_id}",
        json={"name": "Core"},
        headers=headers,
    )
    assert same_name.status_code == 200
    assert same_name.json()["name"] == "Core"


def test_watchlist_item_add_list_remove_and_errors(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="watch.items@example.com")
    company_id = _make_company(
        db_engine,
        "TCS",
        name="Tata Consultancy Services",
        exchange=Exchange.NSE,
        last_price="4125.00",
        change_pct="0.50",
    )
    watchlist_id = _create_watchlist(api_client, headers, "IT Picks")
    other_watchlist_id = _create_watchlist(api_client, headers, "Other")

    added = api_client.post(
        f"/api/watchlists/{watchlist_id}/items",
        json={"company_id": company_id},
        headers=headers,
    )
    assert added.status_code == 201
    added_body = added.json()
    item_id = int(added_body["id"])
    assert added_body["watchlist_id"] == watchlist_id
    assert added_body["company_id"] == company_id
    assert added_body["symbol"] == "TCS"
    assert added_body["name"] == "Tata Consultancy Services"
    assert added_body["exchange"] == "NSE"
    assert _dec(added_body["last_price"]) == Decimal("4125.00")
    assert _dec(added_body["change_pct"]) == Decimal("0.50")
    assert added_body["added_at"]
    assert added_body["is_simulated"] is True

    listed = api_client.get(
        f"/api/watchlists/{watchlist_id}/items",
        headers=headers,
    )
    assert listed.status_code == 200
    listed_body = listed.json()
    assert len(listed_body) == 1
    assert listed_body[0]["id"] == item_id
    assert listed_body[0]["symbol"] == "TCS"
    assert listed_body[0]["is_simulated"] is True

    duplicate = api_client.post(
        f"/api/watchlists/{watchlist_id}/items",
        json={"company_id": company_id},
        headers=headers,
    )
    assert duplicate.status_code == 409

    missing_company = api_client.post(
        f"/api/watchlists/{watchlist_id}/items",
        json={"company_id": 999999},
        headers=headers,
    )
    assert missing_company.status_code == 404

    wrong_watchlist = api_client.delete(
        f"/api/watchlists/{other_watchlist_id}/items/{item_id}",
        headers=headers,
    )
    assert wrong_watchlist.status_code == 404

    still_there = api_client.get(
        f"/api/watchlists/{watchlist_id}/items",
        headers=headers,
    )
    assert len(still_there.json()) == 1

    removed = api_client.delete(
        f"/api/watchlists/{watchlist_id}/items/{item_id}",
        headers=headers,
    )
    assert removed.status_code == 204

    removed_again = api_client.delete(
        f"/api/watchlists/{watchlist_id}/items/{item_id}",
        headers=headers,
    )
    assert removed_again.status_code == 404

    empty = api_client.get(
        f"/api/watchlists/{watchlist_id}/items",
        headers=headers,
    )
    assert empty.status_code == 200
    assert empty.json() == []


def test_watchlist_ownership_isolation(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _alice_id, alice_headers = _make_user(
        db_engine, email="alice.watch@example.com", full_name="Alice"
    )
    _bob_id, bob_headers = _make_user(
        db_engine, email="bob.watch@example.com", full_name="Bob"
    )
    company_id = _make_company(db_engine)

    alice_watchlist_id = _create_watchlist(
        api_client, alice_headers, "Alice List"
    )
    alice_item = api_client.post(
        f"/api/watchlists/{alice_watchlist_id}/items",
        json={"company_id": company_id},
        headers=alice_headers,
    )
    assert alice_item.status_code == 201
    alice_item_id = alice_item.json()["id"]

    bob_watchlist_id = _create_watchlist(api_client, bob_headers, "Bob List")

    bob_list = api_client.get("/api/watchlists", headers=bob_headers)
    assert bob_list.status_code == 200
    assert [item["id"] for item in bob_list.json()] == [bob_watchlist_id]

    bob_rename = api_client.patch(
        f"/api/watchlists/{alice_watchlist_id}",
        json={"name": "Hacked"},
        headers=bob_headers,
    )
    assert bob_rename.status_code == 404

    bob_delete = api_client.delete(
        f"/api/watchlists/{alice_watchlist_id}",
        headers=bob_headers,
    )
    assert bob_delete.status_code == 404

    bob_items = api_client.get(
        f"/api/watchlists/{alice_watchlist_id}/items",
        headers=bob_headers,
    )
    assert bob_items.status_code == 404

    bob_add = api_client.post(
        f"/api/watchlists/{alice_watchlist_id}/items",
        json={"company_id": company_id},
        headers=bob_headers,
    )
    assert bob_add.status_code == 404

    bob_remove = api_client.delete(
        f"/api/watchlists/{alice_watchlist_id}/items/{alice_item_id}",
        headers=bob_headers,
    )
    assert bob_remove.status_code == 404

    bob_remove_via_own = api_client.delete(
        f"/api/watchlists/{bob_watchlist_id}/items/{alice_item_id}",
        headers=bob_headers,
    )
    assert bob_remove_via_own.status_code == 404

    alice_list = api_client.get("/api/watchlists", headers=alice_headers)
    assert alice_list.status_code == 200
    assert alice_list.json()[0]["name"] == "Alice List"
    assert alice_list.json()[0]["company_count"] == 1

    alice_items = api_client.get(
        f"/api/watchlists/{alice_watchlist_id}/items",
        headers=alice_headers,
    )
    assert alice_items.status_code == 200
    assert [item["id"] for item in alice_items.json()] == [alice_item_id]


def test_deleting_watchlist_cascades_to_items(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="watch.cascade@example.com")
    company_id = _make_company(db_engine)
    watchlist_id = _create_watchlist(api_client, headers, "Cascade List")
    added = api_client.post(
        f"/api/watchlists/{watchlist_id}/items",
        json={"company_id": company_id},
        headers=headers,
    )
    assert added.status_code == 201
    item_id = int(added.json()["id"])

    with Session(db_engine) as session:
        assert (
            session.scalar(
                select(func.count(WatchlistItem.id)).where(
                    WatchlistItem.id == item_id
                )
            )
            == 1
        )

    deleted = api_client.delete(
        f"/api/watchlists/{watchlist_id}",
        headers=headers,
    )
    assert deleted.status_code == 204

    with Session(db_engine) as session:
        assert session.get(Watchlist, watchlist_id) is None
        assert session.get(WatchlistItem, item_id) is None
        assert (
            session.scalar(select(func.count(WatchlistItem.id))) == 0
        )
        assert session.get(Company, company_id) is not None
