"""Optional live Gemini smoke test; skipped without a local API key."""

import asyncio
import os

import pytest

from agents.llm_client import GeminiLLMClient


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY"),
    reason="GEMINI_API_KEY is not configured",
)
def test_gemini_structured_json_live_smoke() -> None:
    result = asyncio.run(
        GeminiLLMClient().generate_json(
            system_instruction="Return a compact JSON object with status set to ok.",
            prompt="Set status to ok.",
            response_schema={
                "type": "OBJECT",
                "properties": {
                    "status": {"type": "STRING", "enum": ["ok"]},
                },
                "required": ["status"],
            },
        )
    )

    assert result == {"status": "ok"}
