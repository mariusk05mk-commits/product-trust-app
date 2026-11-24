"""Unit tests for Gemini retries, fallback, and safe error logging."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from google.genai import errors

from agents.llm_client import GeminiLLMClient


class GeminiClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_retries_http_429_before_returning_primary_response(self) -> None:
        generate_content = AsyncMock(
            side_effect=[
                errors.ClientError(429, {}),
                SimpleNamespace(text='{"status":"ok"}'),
            ]
        )
        sdk_client = SimpleNamespace(
            aio=SimpleNamespace(
                models=SimpleNamespace(generate_content=generate_content)
            )
        )
        sleep = AsyncMock()
        client = GeminiLLMClient(
            client_factory=lambda: sdk_client,
            sleep=sleep,
        )

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "synthetic-key",
                "GEMINI_MODEL": "primary",
                "GEMINI_FALLBACK_MODEL": "fallback",
            },
        ):
            result = await client.generate_json(
                system_instruction="Return JSON.",
                prompt="Return status ok.",
                response_schema={
                    "type": "OBJECT",
                    "properties": {"status": {"type": "STRING"}},
                    "required": ["status"],
                },
            )

        self.assertEqual(result, {"status": "ok"})
        self.assertEqual(generate_content.await_count, 2)
        sleep.assert_awaited_once_with(1.0)

    async def test_retries_primary_then_switches_to_fallback(self) -> None:
        generate_content = AsyncMock(
            side_effect=[
                errors.ClientError(503, {}),
                errors.ClientError(503, {}),
                errors.ClientError(503, {}),
                SimpleNamespace(text='{"status":"ok"}'),
            ]
        )
        sdk_client = SimpleNamespace(
            aio=SimpleNamespace(
                models=SimpleNamespace(generate_content=generate_content)
            )
        )
        sleep = AsyncMock()
        client = GeminiLLMClient(
            client_factory=lambda: sdk_client,
            sleep=sleep,
        )

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "synthetic-key",
                "GEMINI_MODEL": "gemini-3.5-flash-lite",
                "GEMINI_FALLBACK_MODEL": "gemini-3.8-flash",
            },
        ), self.assertLogs("agents.llm_client", level="WARNING") as captured:
            result = await client.generate_json(
                system_instruction="Return JSON.",
                prompt="Return status ok.",
                response_schema={
                    "type": "OBJECT",
                    "properties": {"status": {"type": "STRING"}},
                    "required": ["status"],
                },
            )

        self.assertEqual(result, {"status": "ok"})
        self.assertEqual(
            [call.kwargs["model"] for call in generate_content.await_args_list],
            [
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash-lite",
                "gemini-3.8-flash",
            ],
        )
        self.assertEqual(
            [call.args[0] for call in sleep.await_args_list],
            [1.0, 2.0],
        )
        self.assertNotIn("synthetic-key", "\n".join(captured.output))
        self.assertIn("code=503", "\n".join(captured.output))

    async def test_404_is_a_configuration_error_and_uses_fallback(self) -> None:
        generate_content = AsyncMock(
            side_effect=[
                errors.ClientError(404, {}),
                SimpleNamespace(text='{"status":"ok"}'),
            ]
        )
        sdk_client = SimpleNamespace(
            aio=SimpleNamespace(
                models=SimpleNamespace(generate_content=generate_content)
            )
        )
        client = GeminiLLMClient(
            client_factory=lambda: sdk_client,
            sleep=AsyncMock(),
        )

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "synthetic-key",
                "GEMINI_MODEL": "missing-primary",
                "GEMINI_FALLBACK_MODEL": "available-fallback",
            },
        ):
            result = await client.generate_json(
                system_instruction="Return JSON.",
                prompt="Return status ok.",
                response_schema={"type": "OBJECT", "properties": {}},
            )

        self.assertEqual(result, {"status": "ok"})
        self.assertEqual(
            [call.kwargs["model"] for call in generate_content.await_args_list],
            ["missing-primary", "available-fallback"],
        )


if __name__ == "__main__":
    unittest.main()
