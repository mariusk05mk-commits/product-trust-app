"""Tests for Tavily integration and source-lead research agents."""

import json
import unittest

import httpx

from agents.web_research import TavilyResearchAgent
from data.sources.web_search import (
    MAX_RESULTS,
    TAVILY_SEARCH_URL,
    TavilySearchProvider,
    WebSearchError,
    WebSearchResponse,
    WebSearchResult,
)
from schemas.product import Product, ProductCategory, SourceType
from schemas.research import ResearchDomain, ResearchStatus


def _product() -> Product:
    return Product(
        product_id="1234567890123",
        name="Synthetic product",
        category=ProductCategory.FOOD,
        comparison_group="synthetic-product",
        brand="Synthetic brand",
    )


class TavilyProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_keyless_search_sends_bounded_relevant_request(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(str(request.url), TAVILY_SEARCH_URL)
            self.assertEqual(request.headers["x-tavily-access-mode"], "keyless")
            body = json.loads(request.content)
            self.assertEqual(body["search_depth"], "basic")
            self.assertEqual(body["max_results"], MAX_RESULTS)
            self.assertEqual(body["country"], "germany")
            self.assertEqual(body["include_answer"], "advanced")
            return httpx.Response(
                200,
                json={
                    "answer": "Synthetic answer",
                    "results": [
                        {
                            "title": "Synthetic result",
                            "url": "https://manufacturer.example/product",
                            "content": "Synthetic source excerpt",
                            "score": 0.9,
                        },
                        {
                            "title": "Unsafe URL",
                            "url": "javascript:alert(1)",
                            "content": "Must not become a citation",
                        },
                    ]
                },
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            results = await TavilySearchProvider(api_key="", client=client).search(
                "Synthetic product ingredients"
            )

        self.assertEqual(len(results.results), 1)
        self.assertEqual(results.results[0].title, "Synthetic result")
        self.assertEqual(results.results[0].content, "Synthetic source excerpt")
        self.assertEqual(results.answer, "Synthetic answer")

    async def test_configured_api_key_uses_bearer_auth(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["authorization"], "Bearer synthetic-key")
            self.assertNotIn("x-tavily-access-mode", request.headers)
            return httpx.Response(200, json={"results": []})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            results = await TavilySearchProvider(
                api_key="synthetic-key",
                client=client,
            ).search("Synthetic query")

        self.assertEqual(results.results, [])

    async def test_rejected_api_key_has_actionable_error(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(401)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            with self.assertRaisesRegex(
                WebSearchError, "rejected TAVILY_API_KEY.*restart the app"
            ):
                await TavilySearchProvider(
                    api_key="synthetic-key", client=client
                ).search("Synthetic query")

    async def test_keyless_rate_limit_recommends_api_key(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(429)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            with self.assertRaisesRegex(
                WebSearchError, "HTTP 429.*set TAVILY_API_KEY"
            ):
                await TavilySearchProvider(api_key="", client=client).search(
                    "Synthetic query"
                )

    async def test_configured_key_rate_limit_recommends_retry(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(429)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            with self.assertRaisesRegex(
                WebSearchError, "HTTP 429.*retry later"
            ):
                await TavilySearchProvider(
                    api_key="synthetic-key", client=client
                ).search("Synthetic query")


class TavilyAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_specialist_returns_reviewable_source_leads_not_a_score(self) -> None:
        class FakeProvider:
            async def search(self, query: str) -> WebSearchResponse:
                self.query = query
                return WebSearchResponse(
                    answer="Synthetic cautious summary.",
                    results=[
                        WebSearchResult(
                            title="Synthetic manufacturer page",
                            url="https://manufacturer.example/item",
                            content="Synthetic ingredients are listed here.",
                        )
                    ],
                )

        provider = FakeProvider()
        agent = TavilyResearchAgent(
            agent_id="ingredients",
            domain=ResearchDomain.INGREDIENTS,
            query_focus="ingredients INCI",
            planned_sources=["manufacturer_reports"],
            provider=provider,
        )
        result = await agent.research(_product())

        self.assertIn("Synthetic brand", provider.query)
        self.assertIn("1234567890123", provider.query)
        self.assertEqual(result.status, ResearchStatus.NEEDS_REVIEW)
        self.assertIsNone(result.analysis_summary)
        self.assertIsNone(result.analysis_provider)
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(
            result.findings[0].evidence[0].source.source_type,
            SourceType.OTHER,
        )
        self.assertIn("nicht unabhängig geprüft", result.findings[0].explanation)

    async def test_provider_failure_becomes_agent_failure_state(self) -> None:
        class FailingProvider:
            async def search(self, _: str) -> WebSearchResponse:
                raise WebSearchError("Tavily returned HTTP 429.")

        result = await TavilyResearchAgent(
            agent_id="ingredients",
            domain=ResearchDomain.INGREDIENTS,
            query_focus="ingredients",
            planned_sources=["tavily_web_search"],
            provider=FailingProvider(),
        ).research(_product())

        self.assertEqual(result.status, ResearchStatus.FAILED)
        self.assertIn("HTTP 429", result.review_reasons[0])


if __name__ == "__main__":
    unittest.main()
