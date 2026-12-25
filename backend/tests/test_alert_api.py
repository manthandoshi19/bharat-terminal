from __future__ import annotations

from collections.abc import Generator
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


def _dec(value: object) -> Decimal:
    return Decimal(str(value))


def _make_user(
    db_engine: Engine,
    *,
    email: str,
    full_name: str = "Alert Tester",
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


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/alerts", None),
        (
            "POST",
            "/api/alerts",
            {"company_id": 1, "condition": "ABOVE", "target_price": "4200.00"},
        ),
        ("PATCH", "/api/alerts/1", {"target_price": "4300.00"}),
        ("DELETE", "/api/alerts/1", None),
    ],
)
def test_alert_endpoints_require_authentication(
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


def test_alert_create_list_update_delete(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="alert.crud@example.com")
    company_id = _make_company(db_engine)

    empty = api_client.get("/api/alerts", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    created = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": "ABOVE",
            "target_price": "4200.00",
        },
        headers=headers,
    )
    assert created.status_code == 201
    body = created.json()
    alert_id = int(body["id"])
    assert body["company_id"] == company_id
    assert body["symbol"] == "TCS"
    assert body["name"] == "Tata Consultancy Services"
    assert body["exchange"] == "NSE"
    assert _dec(body["last_price"]) == Decimal("4125.00")
    assert _dec(body["change_pct"]) == Decimal("0.50")
    assert body["condition"] == "ABOVE"
    assert _dec(body["target_price"]) == Decimal("4200.00")
    assert body["is_active"] is True
    assert body["is_triggered"] is False
    assert body["triggered_at"] is None
    assert body["created_at"]
    assert body["updated_at"]
    assert body["is_simulated"] is True

    listed = api_client.get("/api/alerts", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == alert_id
    assert listed.json()[0]["is_simulated"] is True

    updated = api_client.patch(
        f"/api/alerts/{alert_id}",
        json={
            "target_price": "4300.50",
            "condition": "BELOW",
            "is_active": False,
        },
        headers=headers,
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert _dec(updated_body["target_price"]) == Decimal("4300.50")
    assert updated_body["condition"] == "BELOW"
    assert updated_body["is_active"] is False
    assert updated_body["is_triggered"] is False

    missing_patch = api_client.patch(
        "/api/alerts/999999",
        json={"target_price": "100.00"},
        headers=headers,
    )
    assert missing_patch.status_code == 404

    deleted = api_client.delete(f"/api/alerts/{alert_id}", headers=headers)
    assert deleted.status_code == 204
    assert deleted.content == b""

    deleted_again = api_client.delete(
        f"/api/alerts/{alert_id}", headers=headers
    )
    assert deleted_again.status_code == 404

    after_delete = api_client.get("/api/alerts", headers=headers)
    assert after_delete.status_code == 200
    assert after_delete.json() == []


@pytest.mark.parametrize(
    "target_price",
    [
        "0",
        "0.00",
        "-1",
        "-0.01",
        "0.001",
        "NaN",
        "Infinity",
        "-Infinity",
        "not-a-number",
        None,
    ],
)
def test_alert_create_rejects_invalid_target_prices(
    api_client: TestClient,
    db_engine: Engine,
    target_price: object,
) -> None:
    _user_id, headers = _make_user(
        db_engine, email=f"alert.price.{str(target_price)}@example.com"[:250]
    )
    company_id = _make_company(db_engine)

    response = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": "ABOVE",
            "target_price": target_price,
        },
        headers=headers,
    )
    assert response.status_code == 422


def test_alert_create_rejects_unknown_company(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="alert.company@example.com")
    response = api_client.post(
        "/api/alerts",
        json={
            "company_id": 999999,
            "condition": "ABOVE",
            "target_price": "4200.00",
        },
        headers=headers,
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "condition",
    ["CROSSES", "above", "", None, "UP", 123],
)
def test_alert_create_rejects_invalid_conditions(
    api_client: TestClient,
    db_engine: Engine,
    condition: object,
) -> None:
    _user_id, headers = _make_user(
        db_engine,
        email=f"alert.cond.{str(condition)}@example.com"[:250],
    )
    company_id = _make_company(db_engine)

    response = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": condition,
            "target_price": "4200.00",
        },
        headers=headers,
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "updates",
    [
        {"target_price": "0"},
        {"target_price": "-10"},
        {"target_price": "NaN"},
        {"target_price": "Infinity"},
        {"target_price": None},
        {"condition": "SIDEWAYS"},
        {"condition": None},
        {"is_active": None},
    ],
)
def test_alert_patch_rejects_invalid_values(
    api_client: TestClient,
    db_engine: Engine,
    updates: dict[str, object],
) -> None:
    _user_id, headers = _make_user(
        db_engine, email="alert.patch.invalid@example.com"
    )
    company_id = _make_company(db_engine)
    created = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": "ABOVE",
            "target_price": "4200.00",
        },
        headers=headers,
    )
    assert created.status_code == 201
    alert_id = created.json()["id"]

    response = api_client.patch(
        f"/api/alerts/{alert_id}",
        json=updates,
        headers=headers,
    )
    assert response.status_code == 422


def test_alert_ownership_isolation_and_body_user_id_ignored(
    api_client: TestClient,
    db_engine: Engine,
) -> None:
    alice_id, alice_headers = _make_user(
        db_engine, email="alice.alert@example.com", full_name="Alice"
    )
    bob_id, bob_headers = _make_user(
        db_engine, email="bob.alert@example.com", full_name="Bob"
    )
    company_id = _make_company(db_engine)

    alice_created = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": "ABOVE",
            "target_price": "4200.00",
            "user_id": bob_id,
        },
        headers=alice_headers,
    )
    assert alice_created.status_code == 201
    alice_alert_id = int(alice_created.json()["id"])

    bob_created = api_client.post(
        "/api/alerts",
        json={
            "company_id": company_id,
            "condition": "BELOW",
            "target_price": "4000.00",
            "user_id": alice_id,
        },
        headers=bob_headers,
    )
    assert bob_created.status_code == 201
    bob_alert_id = int(bob_created.json()["id"])

    alice_list = api_client.get("/api/alerts", headers=alice_headers)
    assert alice_list.status_code == 200
    assert [item["id"] for item in alice_list.json()] == [alice_alert_id]
    assert alice_list.json()[0]["condition"] == "ABOVE"

    bob_list = api_client.get("/api/alerts", headers=bob_headers)
    assert bob_list.status_code == 200
    assert [item["id"] for item in bob_list.json()] == [bob_alert_id]
    assert bob_list.json()[0]["condition"] == "BELOW"

    bob_patch_alice = api_client.patch(
        f"/api/alerts/{alice_alert_id}",
        json={"target_price": "1.00", "is_active": False},
        headers=bob_headers,
    )
    assert bob_patch_alice.status_code == 404

    bob_delete_alice = api_client.delete(
        f"/api/alerts/{alice_alert_id}",
        headers=bob_headers,
    )
    assert bob_delete_alice.status_code == 404

    alice_after = api_client.get("/api/alerts", headers=alice_headers)
    assert alice_after.status_code == 200
    assert len(alice_after.json()) == 1
    assert _dec(alice_after.json()[0]["target_price"]) == Decimal("4200.00")
    assert alice_after.json()[0]["is_active"] is True

    alice_delete_own = api_client.delete(
        f"/api/alerts/{alice_alert_id}",
        headers=alice_headers,
    )
    assert alice_delete_own.status_code == 204

    bob_after = api_client.get("/api/alerts", headers=bob_headers)
    assert bob_after.status_code == 200
    assert [item["id"] for item in bob_after.json()] == [bob_alert_id]
