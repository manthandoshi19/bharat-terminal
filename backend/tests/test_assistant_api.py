from __future__ import annotations

from collections.abc import Generator
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.routes.assistant import get_gemini_service
from app.core.rate_limit import reset_assistant_rate_limit
from app.services.session_service import create_authenticated_session
from app.core.security import create_access_token
from app.main import app
from app.models.ai_conversation import AIConversation, AIMessage
from app.models.company import Company
from app.models.enums import Exchange, NewsCategory
from app.models.market_index import MarketIndex
from app.models.news_filing import NewsFiling
from app.models.price_history import PriceHistory
from app.models.user import User
from app.services.assistant_context_service import (
    SYSTEM_INSTRUCTION,
    build_financial_context,
)
from app.services.gemini_service import (
    GeminiConfigurationError,
    GeminiEmptyResponseError,
    GeminiModelUnavailableError,
    GeminiRateLimitError,
    GeminiTimeoutError,
    GeminiUnavailableError,
)


class _FakeGeminiService:
    def __init__(
        self,
        *,
        reply: str = "Simulated assistant reply based on database context.",
        error: Exception | None = None,
        model: str = "gemini-2.5-flash",
    ) -> None:
        self.reply = reply
        self.error = error
        self.model = model
        self.calls: list[dict[str, object]] = []

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        self.calls.append(
            {
                "prompt": prompt,
                "system_instruction": system_instruction,
                "max_output_tokens": max_output_tokens,
            }
        )
        if self.error is not None:
            raise self.error
        return self.reply


@pytest.fixture()
def assistant_client(db_engine: Engine) -> Generator[TestClient, None, None]:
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


def _make_user(
    db_engine: Engine,
    *,
    email: str,
    full_name: str = "Assistant Tester",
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


def _seed_market_context(db_engine: Engine) -> None:
    with Session(db_engine) as session:
        index = MarketIndex(
            symbol="NIFTY50",
            name="NIFTY 50",
            exchange=Exchange.NSE,
            last_value=Decimal("24850.00"),
            change_pct=Decimal("0.45"),
            is_simulated=True,
        )
        company = Company(
            symbol="TCS",
            name="Tata Consultancy Services",
            exchange=Exchange.NSE,
            sector="Information Technology",
            industry="IT Services",
            market_cap_cr=Decimal("1285000.00"),
            pe_ratio=Decimal("28.40"),
            pb_ratio=Decimal("13.80"),
            roe_pct=Decimal("50.20"),
            dividend_yield_pct=Decimal("1.60"),
            last_price=Decimal("4125.00"),
            change_pct=Decimal("0.50"),
            week_52_high=Decimal("4537.50"),
            week_52_low=Decimal("3712.50"),
            is_simulated=True,
        )
        session.add_all([index, company])
        session.flush()

        session.add(
            PriceHistory(
                company_id=company.id,
                trade_date=date(2026, 12, 22),
                open=Decimal("4100.00"),
                high=Decimal("4140.00"),
                low=Decimal("4095.00"),
                close=Decimal("4125.00"),
                volume=2_200_000,
                is_simulated=True,
            )
        )
        session.add(
            NewsFiling(
                company_id=company.id,
                title="TCS reports steady deal wins",
                category=NewsCategory.NEWS,
                source="SIMULATED - Bharat Terminal News Desk",
                summary="Simulated deal momentum update.",
                published_at=datetime(2026, 12, 22, 9, 15, tzinfo=timezone.utc),
                is_simulated=True,
            )
        )
        session.commit()


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/assistant/conversations", None),
        ("POST", "/api/assistant/conversations", {"title": "Research"}),
        ("GET", "/api/assistant/conversations/1", None),
        ("PATCH", "/api/assistant/conversations/1", {"title": "Renamed"}),
        ("DELETE", "/api/assistant/conversations/1", None),
        ("POST", "/api/assistant/chat", {"message": "Analyse TCS"}),
    ],
)
def test_assistant_endpoints_require_authentication(
    assistant_client: TestClient,
    method: str,
    path: str,
    payload: dict[str, object] | None,
) -> None:
    response = assistant_client.request(method, path, json=payload)
    assert response.status_code == 401
    assert response.headers.get("WWW-Authenticate") == "Bearer"

    invalid = assistant_client.request(
        method,
        path,
        json=payload,
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert invalid.status_code == 401


def test_conversation_crud_and_history_retrieval(
    assistant_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="conv.crud@example.com")

    empty = assistant_client.get("/api/assistant/conversations", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    created = assistant_client.post(
        "/api/assistant/conversations",
        json={"title": "  IT Sector Review  "},
        headers=headers,
    )
    assert created.status_code == 201
    conv = created.json()
    conv_id = int(conv["id"])
    assert conv["title"] == "IT Sector Review"
    assert conv["message_count"] == 0

    listed = assistant_client.get("/api/assistant/conversations", headers=headers)
    assert listed.status_code == 200
    assert [c["id"] for c in listed.json()] == [conv_id]

    renamed = assistant_client.patch(
        f"/api/assistant/conversations/{conv_id}",
        json={"title": "  TCS & INFY Notes  "},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "TCS & INFY Notes"

    detail = assistant_client.get(
        f"/api/assistant/conversations/{conv_id}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["title"] == "TCS & INFY Notes"
    assert detail.json()["messages"] == []

    deleted = assistant_client.delete(
        f"/api/assistant/conversations/{conv_id}",
        headers=headers,
    )
    assert deleted.status_code == 204
    assert (
        assistant_client.get(
            f"/api/assistant/conversations/{conv_id}", headers=headers
        ).status_code
        == 404
    )


def test_conversation_ownership_and_cross_user_isolation(
    assistant_client: TestClient,
    db_engine: Engine,
) -> None:
    _alice_id, alice_headers = _make_user(
        db_engine, email="alice.ai@example.com", full_name="Alice"
    )
    _bob_id, bob_headers = _make_user(
        db_engine, email="bob.ai@example.com", full_name="Bob"
    )

    fake = _FakeGeminiService(reply="Alice grounded reply.")
    app.dependency_overrides[get_gemini_service] = lambda: fake

    created = assistant_client.post(
        "/api/assistant/conversations",
        json={"title": "Alice Private Thread"},
        headers=alice_headers,
    )
    assert created.status_code == 201
    alice_conv_id = int(created.json()["id"])

    bob_list = assistant_client.get("/api/assistant/conversations", headers=bob_headers)
    assert bob_list.status_code == 200
    assert bob_list.json() == []

    assert (
        assistant_client.get(
            f"/api/assistant/conversations/{alice_conv_id}", headers=bob_headers
        ).status_code
        == 404
    )
    assert (
        assistant_client.patch(
            f"/api/assistant/conversations/{alice_conv_id}",
            json={"title": "Hijacked"},
            headers=bob_headers,
        ).status_code
        == 404
    )
    assert (
        assistant_client.delete(
            f"/api/assistant/conversations/{alice_conv_id}", headers=bob_headers
        ).status_code
        == 404
    )
    bob_chat = assistant_client.post(
        "/api/assistant/chat",
        json={"message": "Read Alice thread", "conversation_id": alice_conv_id},
        headers=bob_headers,
    )
    assert bob_chat.status_code == 404
    assert len(fake.calls) == 0


def test_chat_creates_new_conversation_and_reuses_existing(
    assistant_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="chat.flow@example.com")
    _seed_market_context(db_engine)
    fake = _FakeGeminiService(reply="TCS simulated price is INR 4125.00.")
    app.dependency_overrides[get_gemini_service] = lambda: fake

    first = assistant_client.post(
        "/api/assistant/chat",
        json={"message": "  Summarise TCS fundamentals  "},
        headers=headers,
    )
    assert first.status_code == 200
    body1 = first.json()
    conv_id = int(body1["conversation_id"])
    assert body1["is_simulated"] is True
    assert body1["model"] == "gemini-2.5-flash"
    assert body1["user_message"]["role"] == "user"
    assert body1["user_message"]["content"] == "Summarise TCS fundamentals"
    assert body1["assistant_message"]["role"] == "assistant"
    assert body1["assistant_message"]["content"] == "TCS simulated price is INR 4125.00."

    prompt_sent = str(fake.calls[0]["prompt"])
    assert "SIMULATED" in prompt_sent
    assert "TCS" in prompt_sent
    assert "NIFTY 50" in prompt_sent
    assert fake.calls[0]["system_instruction"] == SYSTEM_INSTRUCTION

    fake.reply = "Follow-up simulated commentary."
    second = assistant_client.post(
        "/api/assistant/chat",
        json={"message": "What about its P/E?", "conversation_id": conv_id},
        headers=headers,
    )
    assert second.status_code == 200
    assert second.json()["conversation_id"] == conv_id
    assert "Summarise TCS fundamentals" in str(fake.calls[1]["prompt"])

    detail = assistant_client.get(
        f"/api/assistant/conversations/{conv_id}",
        headers=headers,
    )
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert [m["role"] for m in messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_chat_persists_nothing_when_gemini_fails(
    assistant_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="chat.fail@example.com")

    error_cases = [
        (GeminiConfigurationError("missing"), 503),
        (GeminiModelUnavailableError("model unavailable"), 503),
        (GeminiRateLimitError("rate limit"), 429),
        (GeminiTimeoutError("timeout"), 504),
        (GeminiEmptyResponseError("empty"), 502),
        (GeminiUnavailableError("down"), 503),
    ]

    for exc, expected_status in error_cases:
        app.dependency_overrides[get_gemini_service] = lambda err=exc: _FakeGeminiService(
            error=err
        )
        res = assistant_client.post(
            "/api/assistant/chat",
            json={"message": "Test failure rollback"},
            headers=headers,
        )
        assert res.status_code == expected_status

    with Session(db_engine) as session:
        assert session.scalar(select(func.count(AIConversation.id))) == 0
        assert session.scalar(select(func.count(AIMessage.id))) == 0


def test_chat_rejects_blank_message(
    assistant_client: TestClient,
    db_engine: Engine,
) -> None:
    _user_id, headers = _make_user(db_engine, email="chat.blank@example.com")
    res = assistant_client.post(
        "/api/assistant/chat",
        json={"message": "   "},
        headers=headers,
    )
    assert res.status_code == 422


def test_financial_context_handles_seeded_and_empty_database(
    db_engine: Engine,
) -> None:
    with Session(db_engine) as session:
        empty_ctx = build_financial_context(session, prompt="Tell me about TCS")
        assert "SIMULATED" in empty_ctx.text
        assert "No market index records" in empty_ctx.text
        assert "No specific company" in empty_ctx.text
        assert "No news or filing records" in empty_ctx.text

    _seed_market_context(db_engine)
    with Session(db_engine) as session:
        ctx = build_financial_context(session, prompt="Analyse TCS valuation")
        assert ctx.is_simulated is True
        assert ctx.matched_company_count == 1
        assert ctx.index_count == 1
        assert ctx.news_count == 1
        assert "Tata Consultancy Services (TCS, NSE) [SIMULATED]" in ctx.text
        assert "SIMULATED - Bharat Terminal News Desk" in ctx.text
        assert "2026-12-22" in ctx.text
