from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from google.genai import errors as genai_errors

from app.core.config import Settings
from app.services.gemini_service import (
    GeminiConfigurationError,
    GeminiEmptyResponseError,
    GeminiModelUnavailableError,
    GeminiRateLimitError,
    GeminiService,
    GeminiTimeoutError,
    GeminiUnavailableError,
)


def _make_api_error(code: int, status: str, message: str = "provider error") -> genai_errors.APIError:
    return genai_errors.APIError(
        code,
        {"error": {"code": code, "status": status, "message": message}},
        None,
    )


def test_settings_default_gemini_model_and_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    default_settings = Settings(_env_file=None, environment="development")
    assert default_settings.gemini_model == "gemini-3.5-flash-lite"

    monkeypatch.setenv("GEMINI_MODEL", "  gemini-2.5-flash  ")
    overridden = Settings(_env_file=None, environment="development")
    assert overridden.gemini_model == "gemini-2.5-flash"


def test_settings_load_gemini_defaults_and_redact_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "  fake-test-secret-never-print  ")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    loaded = Settings(_env_file=None, environment="development")

    assert loaded.gemini_api_key == "fake-test-secret-never-print"
    assert loaded.gemini_model == "gemini-3.5-flash-lite"
    assert loaded.gemini_timeout_seconds == 30
    assert loaded.gemini_max_output_tokens == 1024
    assert "fake-test-secret-never-print" not in repr(loaded)


def test_gemini_service_missing_api_key_raises_configuration_error() -> None:
    service = GeminiService(api_key="", model="gemini-3.5-flash-lite")
    assert service.is_configured is False
    assert "GeminiService" in repr(service)

    with pytest.raises(GeminiConfigurationError, match="not configured"):
        service.generate_text("Summarise NIFTY 50 trends.")


def test_gemini_service_rejects_blank_model_or_invalid_limits() -> None:
    with pytest.raises(GeminiConfigurationError):
        GeminiService(api_key="test-key", model="   ")
    with pytest.raises(GeminiConfigurationError):
        GeminiService(api_key="test-key", timeout_seconds=0)
    with pytest.raises(GeminiConfigurationError):
        GeminiService(api_key="test-key", max_output_tokens=0)


def test_gemini_service_initializes_client_and_generates_text() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text="  Simulated analysis response.  "
    )
    factory = MagicMock(return_value=mock_client)

    service = GeminiService(
        api_key="test-only-key",
        model="gemini-3.5-flash-lite",
        timeout_seconds=15,
        max_output_tokens=512,
        client_factory=factory,
    )
    assert service.is_configured is True
    assert "test-only-key" not in repr(service)

    output = service.generate_text(
        "  Explain P/E ratio.  ",
        system_instruction="Be concise.",
    )

    assert output == "Simulated analysis response."
    factory.assert_called_once()
    call_kwargs = factory.call_args.kwargs
    assert call_kwargs["api_key"] == "test-only-key"
    assert call_kwargs["http_options"].timeout == 15000

    gen_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert gen_kwargs["model"] == "gemini-3.5-flash-lite"
    assert gen_kwargs["contents"] == "Explain P/E ratio."
    assert gen_kwargs["config"].max_output_tokens == 512
    assert gen_kwargs["config"].system_instruction == "Be concise."


def test_gemini_service_rejects_blank_prompt() -> None:
    service = GeminiService(api_key="test-only-key", client_factory=MagicMock())
    with pytest.raises(ValueError, match="Prompt"):
        service.generate_text("   ")


def test_gemini_service_handles_invalid_api_key_error() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(
        401, "UNAUTHENTICATED", "API_KEY_INVALID"
    )
    service = GeminiService(api_key="bad-key", client_factory=MagicMock(return_value=mock_client))

    with pytest.raises(GeminiConfigurationError) as exc_info:
        service.generate_text("Test prompt")
    assert "bad-key" not in str(exc_info.value)


def test_gemini_service_handles_rate_limit_error() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(
        429, "RESOURCE_EXHAUSTED", "Quota exceeded"
    )
    service = GeminiService(api_key="test-key", client_factory=MagicMock(return_value=mock_client))

    with pytest.raises(GeminiRateLimitError):
        service.generate_text("Test prompt")


def test_gemini_service_handles_model_not_found_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider_message = (
        "This model models/gemini-2.5-flash is no longer available to new "
        "users. Please update your code to use models/gemini-3.5-flash-lite."
    )
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(
        404, "NOT_FOUND", provider_message
    )
    service = GeminiService(
        api_key="test-key",
        model="gemini-2.5-flash",
        client_factory=MagicMock(return_value=mock_client),
    )

    with caplog.at_level(logging.WARNING):
        with pytest.raises(GeminiModelUnavailableError) as exc_info:
            service.generate_text("Private prompt text that must not be logged")

    error = exc_info.value
    assert error.provider_code == 404
    assert error.provider_status == "NOT_FOUND"
    assert error.provider_message is not None
    assert "no longer available" in error.provider_message
    assert "Private prompt text" not in str(error)
    assert "test-key" not in str(error)
    assert "test-key" not in caplog.text
    assert "Private prompt text" not in caplog.text
    assert "404" in caplog.text
    assert "NOT_FOUND" in caplog.text
    assert "gemini-3.5-flash-lite" in caplog.text


def test_gemini_service_handles_invalid_model_argument_error() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(
        400, "INVALID_ARGUMENT", "Invalid model name: gemini-bogus"
    )
    service = GeminiService(
        api_key="test-key",
        model="gemini-bogus",
        client_factory=MagicMock(return_value=mock_client),
    )

    with pytest.raises(GeminiModelUnavailableError) as exc_info:
        service.generate_text("Test prompt")
    assert exc_info.value.provider_code == 400
    assert exc_info.value.provider_status == "INVALID_ARGUMENT"


def test_gemini_service_sanitizes_provider_diagnostics(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "test-only-secret-key-material"
    provider_message = (
        f"Request failed for key={secret} with Bearer {secret} "
        "and AIzaSyFakeKeyMaterial1234567890"
    )
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(
        503, "UNAVAILABLE", provider_message
    )
    service = GeminiService(
        api_key=secret,
        model="gemini-3.5-flash-lite",
        client_factory=MagicMock(return_value=mock_client),
    )

    with caplog.at_level(logging.WARNING):
        with pytest.raises(GeminiUnavailableError) as exc_info:
            service.generate_text("Private prompt text that must not be logged")

    error = exc_info.value
    assert error.provider_code == 503
    assert error.provider_status == "UNAVAILABLE"
    assert error.provider_message is not None
    assert secret not in error.provider_message
    assert "AIzaSyFakeKeyMaterial" not in error.provider_message
    assert "<redacted>" in error.provider_message
    assert secret not in caplog.text
    assert "AIzaSyFakeKeyMaterial" not in caplog.text
    assert "Private prompt text" not in caplog.text


def test_gemini_service_handles_provider_unavailable_error() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(
        503, "UNAVAILABLE", "Service unavailable"
    )
    service = GeminiService(api_key="test-key", client_factory=MagicMock(return_value=mock_client))

    with pytest.raises(GeminiUnavailableError) as exc_info:
        service.generate_text("Test prompt")
    assert exc_info.value.provider_code == 503
    assert exc_info.value.provider_status == "UNAVAILABLE"
    assert exc_info.value.provider_message == "Service unavailable"


def test_gemini_service_handles_timeout_errors() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = httpx.ReadTimeout("timed out")
    service = GeminiService(api_key="test-key", client_factory=MagicMock(return_value=mock_client))

    with pytest.raises(GeminiTimeoutError):
        service.generate_text("Test prompt")

    mock_client.models.generate_content.side_effect = _make_api_error(
        504, "DEADLINE_EXCEEDED", "Deadline exceeded"
    )
    with pytest.raises(GeminiTimeoutError):
        service.generate_text("Test prompt")


@pytest.mark.parametrize("text_value", [None, "", "   "])
def test_gemini_service_handles_empty_or_blocked_responses(text_value: str | None) -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(text=text_value)
    service = GeminiService(api_key="test-key", client_factory=MagicMock(return_value=mock_client))

    with pytest.raises(GeminiEmptyResponseError):
        service.generate_text("Test prompt")
