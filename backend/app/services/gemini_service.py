from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import settings

logger = logging.getLogger(__name__)

_MAX_PROVIDER_MESSAGE_LENGTH = 300
_SECRET_QUERY_PATTERN = re.compile(
    r"(?i)([?&](?:key|api_key|apikey|token|access_token)=)[^&\s]+"
)
_SECRET_FIELD_PATTERN = re.compile(
    r"(?i)\b(key|api_key|apikey|token|access_token)\s*=\s*[^&\s]+"
)
_AUTH_HEADER_PATTERN = re.compile(
    r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+"
)
_GOOGLE_KEY_PATTERN = re.compile(r"\bAIza[0-9A-Za-z_-]{10,}\b")
_MODEL_ERROR_HINTS = (
    "MODEL IS NOT FOUND",
    "MODEL IS NOT SUPPORTED",
    "NOT SUPPORTED FOR GENERATECONTENT",
    "NO LONGER AVAILABLE",
    "INVALID MODEL",
    "UNKNOWN MODEL",
    "MODEL_NOT_FOUND",
)


class GeminiError(Exception):
    """Base error for Gemini service operations."""

    def __init__(
        self,
        message: str,
        *,
        provider_code: int | None = None,
        provider_status: str | None = None,
        provider_message: str | None = None,
    ) -> None:
        super().__init__(message)
        self.provider_code = provider_code
        self.provider_status = provider_status
        self.provider_message = provider_message


class GeminiConfigurationError(GeminiError):
    """Raised when Gemini configuration or authentication is invalid."""


class GeminiModelUnavailableError(GeminiError):
    """Raised when the configured Gemini model is invalid or unavailable."""


class GeminiRateLimitError(GeminiError):
    """Raised when Gemini rejects a request due to rate limits or quota."""


class GeminiTimeoutError(GeminiError):
    """Raised when a Gemini request exceeds the configured timeout."""


class GeminiUnavailableError(GeminiError):
    """Raised when the Gemini provider is unreachable or returns a 5xx error."""


class GeminiEmptyResponseError(GeminiError):
    """Raised when Gemini returns an empty or safety-blocked response."""


def _sanitize_provider_message(raw_message: Any) -> str | None:
    if raw_message is None:
        return None
    text = " ".join(str(raw_message).split())
    if not text:
        return None
    text = _SECRET_QUERY_PATTERN.sub(r"\1<redacted>", text)
    text = _SECRET_FIELD_PATTERN.sub(r"\1=<redacted>", text)
    text = _AUTH_HEADER_PATTERN.sub(r"\1 <redacted>", text)
    text = _GOOGLE_KEY_PATTERN.sub("<redacted>", text)
    if len(text) > _MAX_PROVIDER_MESSAGE_LENGTH:
        text = text[: _MAX_PROVIDER_MESSAGE_LENGTH - 3] + "..."
    return text


def _is_model_error(code: Any, status_text: str, message_text: str) -> bool:
    if code == 404 or status_text == "NOT_FOUND":
        return True
    if any(hint in message_text for hint in _MODEL_ERROR_HINTS):
        return True
    return code == 400 and "MODEL" in message_text and (
        "NOT FOUND" in message_text or "INVALID" in message_text
    )


def _classify_api_error(exc: genai_errors.APIError) -> GeminiError:
    code = getattr(exc, "code", None)
    raw_status = getattr(exc, "status", None)
    status_text = str(raw_status or "").upper()
    raw_message = getattr(exc, "message", None) or str(exc)
    message_text = str(raw_message).upper()
    diagnostics = {
        "provider_code": code,
        "provider_status": status_text or None,
        "provider_message": _sanitize_provider_message(raw_message),
    }

    if (
        code in (401, 403)
        or "API_KEY_INVALID" in message_text
        or "PERMISSION_DENIED" in status_text
    ):
        return GeminiConfigurationError(
            "Gemini API authentication failed.", **diagnostics
        )
    if code == 429 or "RESOURCE_EXHAUSTED" in status_text:
        return GeminiRateLimitError(
            "Gemini rate limit exceeded. Please retry later.", **diagnostics
        )
    if code in (408, 504) or "DEADLINE_EXCEEDED" in status_text:
        return GeminiTimeoutError("Gemini request timed out.", **diagnostics)
    if _is_model_error(code, status_text, message_text):
        return GeminiModelUnavailableError(
            "Gemini model is invalid or unavailable.", **diagnostics
        )
    return GeminiUnavailableError(
        "Gemini service is temporarily unavailable.", **diagnostics
    )


class GeminiService:
    """Reusable backend wrapper around the official Google Gen AI SDK."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int | None = None,
        max_output_tokens: int | None = None,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        raw_key = settings.gemini_api_key if api_key is None else api_key
        self._api_key = (raw_key or "").strip() or None

        raw_model = settings.gemini_model if model is None else model
        normalized_model = (raw_model or "").strip()
        if not normalized_model:
            raise GeminiConfigurationError("Gemini model must not be blank.")
        self._model = normalized_model

        resolved_timeout = (
            settings.gemini_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        if resolved_timeout <= 0:
            raise GeminiConfigurationError("Gemini timeout must be positive.")
        self._timeout_seconds = resolved_timeout

        resolved_tokens = (
            settings.gemini_max_output_tokens
            if max_output_tokens is None
            else max_output_tokens
        )
        if resolved_tokens <= 0:
            raise GeminiConfigurationError("Gemini max_output_tokens must be positive.")
        self._max_output_tokens = resolved_tokens

        self._client_factory = client_factory or genai.Client
        self._client: Any | None = None

    @property
    def model(self) -> str:
        return self._model

    @property
    def is_configured(self) -> bool:
        return self._api_key is not None

    def _get_client(self) -> Any:
        if self._api_key is None:
            raise GeminiConfigurationError("Gemini API key is not configured.")
        if self._client is None:
            http_options = types.HttpOptions(
                timeout=self._timeout_seconds * 1000,
            )
            self._client = self._client_factory(
                api_key=self._api_key,
                http_options=http_options,
            )
        return self._client

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        cleaned_prompt = (prompt or "").strip()
        if not cleaned_prompt:
            raise ValueError("Prompt must not be blank.")

        token_limit = (
            self._max_output_tokens
            if max_output_tokens is None
            else max_output_tokens
        )
        if token_limit <= 0:
            raise ValueError("max_output_tokens must be positive.")

        client = self._get_client()
        config = types.GenerateContentConfig(
            max_output_tokens=token_limit,
            system_instruction=(
                system_instruction.strip()
                if isinstance(system_instruction, str) and system_instruction.strip()
                else None
            ),
        )

        try:
            response = client.models.generate_content(
                model=self._model,
                contents=cleaned_prompt,
                config=config,
            )
        except (TimeoutError, httpx.TimeoutException) as exc:
            logger.warning("Gemini request timed out (model=%s)", self._model)
            raise GeminiTimeoutError("Gemini request timed out.") from exc
        except genai_errors.APIError as exc:
            mapped = _classify_api_error(exc)
            logger.warning(
                "Gemini API error (model=%s, code=%s, status=%s, error=%s, "
                "provider_message=%s)",
                self._model,
                mapped.provider_code,
                mapped.provider_status,
                type(mapped).__name__,
                mapped.provider_message,
            )
            raise mapped from exc
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("Gemini transport failure (model=%s)", self._model)
            raise GeminiUnavailableError(
                "Unable to reach the Gemini service."
            ) from exc

        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise GeminiEmptyResponseError(
                "Gemini returned an empty or blocked response."
            )
        return text.strip()

    def __repr__(self) -> str:
        return (
            f"<GeminiService model={self._model!r} "
            f"configured={self.is_configured!r}>"
        )
