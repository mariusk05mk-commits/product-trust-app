"""Shared Gemini JSON generation with bounded retries and a model fallback."""

import asyncio
import json
import logging
import os
from typing import Any, Callable, Dict, Optional

import httpx
from google import genai
from google.genai import errors, types

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.8-flash"
MAX_MODEL_ATTEMPTS = 3
RETRY_BASE_SECONDS = 1.0

logger = logging.getLogger(__name__)


class GeminiClientError(Exception):
    """Base error for safe, user-facing Gemini failures."""

    def __init__(self, message: str, model: str, code: str) -> None:
        super().__init__(message)
        self.model = model
        self.code = code


class GeminiUnavailableError(GeminiClientError):
    """Gemini could not complete a request with either configured model."""


class GeminiConfigurationError(GeminiClientError):
    """A configured Gemini model is unavailable."""


class GeminiResponseError(GeminiClientError):
    """Gemini did not return valid structured JSON."""


class _TryFallback(Exception):
    def __init__(self, code: str) -> None:
        self.code = code


def _configured_model(variable: str, default: str) -> str:
    return os.environ.get(variable, "").strip() or default


def _error_code(error: errors.APIError) -> str:
    code = getattr(error, "code", None)
    if code is None:
        code = getattr(error, "status_code", None)
    return str(code) if code is not None else "unknown"


class GeminiLLMClient:
    """Generate schema-constrained JSON using the configured Gemini models."""

    def __init__(
        self,
        client_factory: Optional[Callable[[], Any]] = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self._client_factory = client_factory or genai.Client
        self._sleep = sleep
        self._client: Optional[Any] = None

    async def generate_json(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_schema: Dict[str, Any],
    ) -> Dict[str, Any]:
        primary = _configured_model("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        fallback = _configured_model(
            "GEMINI_FALLBACK_MODEL",
            DEFAULT_GEMINI_FALLBACK_MODEL,
        )
        if not os.environ.get("GEMINI_API_KEY", "").strip():
            logger.warning(
                "Gemini request failed model=%s code=missing_api_key",
                primary,
            )
            raise GeminiUnavailableError(
                "GEMINI_API_KEY ist nicht gesetzt.",
                primary,
                "missing_api_key",
            )

        models = [primary] if fallback == primary else [primary, fallback]
        for index, model in enumerate(models):
            try:
                response_text = await self._generate_for_model(
                    model,
                    system_instruction,
                    prompt,
                    response_schema,
                )
            except _TryFallback as error:
                if index + 1 < len(models):
                    continue
                if error.code == "404":
                    raise GeminiConfigurationError(
                        f"Gemini-Modell „{model}“ nicht verfügbar (HTTP 404). "
                        "GEMINI_FALLBACK_MODEL auf ein verfügbares Modell setzen.",
                        model,
                        error.code,
                    ) from None
                raise GeminiUnavailableError(
                    "Gemini ist vorübergehend nicht verfügbar.",
                    model,
                    error.code,
                ) from None
            return self._parse_json(response_text, model)

        raise GeminiUnavailableError(
            "Gemini ist vorübergehend nicht verfügbar.",
            fallback,
            "unavailable",
        )

    async def _generate_for_model(
        self,
        model: str,
        system_instruction: str,
        prompt: str,
        response_schema: Dict[str, Any],
    ) -> str:
        for attempt in range(MAX_MODEL_ATTEMPTS):
            try:
                if self._client is None:
                    self._client = self._client_factory()
                response = await self._client.aio.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                    ),
                )
            except errors.APIError as error:
                code = _error_code(error)
                self._log_failure(model, code)
                if code == "404":
                    raise _TryFallback(code) from None
                if code in {"429", "503"}:
                    if attempt + 1 < MAX_MODEL_ATTEMPTS:
                        await self._sleep(RETRY_BASE_SECONDS * (2**attempt))
                        continue
                    raise _TryFallback(code) from None
                raise GeminiUnavailableError(
                    f"Gemini-Anfrage fehlgeschlagen (HTTP {code}).",
                    model,
                    code,
                ) from None
            except (httpx.TimeoutException, httpx.RequestError, TimeoutError):
                self._log_failure(model, "network")
                raise GeminiUnavailableError(
                    "Gemini ist vorübergehend nicht erreichbar.",
                    model,
                    "network",
                ) from None
            except (ValueError, RuntimeError):
                self._log_failure(model, "configuration")
                raise GeminiConfigurationError(
                    "Der Gemini-Client konnte nicht konfiguriert werden.",
                    model,
                    "configuration",
                ) from None

            response_text = getattr(response, "text", None)
            if not isinstance(response_text, str) or not response_text.strip():
                self._log_failure(model, "empty_response")
                raise GeminiResponseError(
                    "Gemini lieferte keine strukturierte Antwort.",
                    model,
                    "empty_response",
                )
            return response_text

        raise _TryFallback("unavailable")

    @staticmethod
    def _parse_json(response_text: str, model: str) -> Dict[str, Any]:
        try:
            data = json.loads(response_text)
        except json.JSONDecodeError:
            logger.warning(
                "Gemini request failed model=%s code=invalid_json",
                model,
            )
            raise GeminiResponseError(
                "Gemini lieferte ungültiges JSON.",
                model,
                "invalid_json",
            ) from None
        if not isinstance(data, dict):
            logger.warning(
                "Gemini request failed model=%s code=invalid_json_shape",
                model,
            )
            raise GeminiResponseError(
                "Gemini lieferte kein JSON-Objekt.",
                model,
                "invalid_json_shape",
            )
        return data

    @staticmethod
    def _log_failure(model: str, code: str) -> None:
        logger.warning("Gemini request failed model=%s code=%s", model, code)


llm_client = GeminiLLMClient()
