"""Tests for source-backed research agents and their API surface."""

import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from agents.orchestrator import run_product_research
from agents.origin import OriginResearchAgent
from agents.relevance import classify_finding, classify_findings
from data.sources.eambrosia import (
    EAMBROSIA_API,
    EAmbrosiaLookupError,
    search_geographical_indications,
)
from data.sources.web_search import WebSearchResponse, WebSearchResult
from data.research_store import (
    RESEARCH_CACHE_TTL,
    cache_product_research,
    get_cached_product_research,
)
from main import app
from schemas.product import Product, ProductCategory
from schemas.research import (
    AgentResearchResult,
    ProductResearchReport,
    ResearchDomain,
    RelevanceTier,
    ResearchSummary,
    ResearchStatus,
)


def _product(
    name: str = "Feta 200 g",
    category: ProductCategory = ProductCategory.FOOD,
) -> Product:
    return Product(
        product_id="test-product",
        name=name,
        category=category,
        comparison_group="cheese",
        brand="Synthetic brand",
    )


def _eambrosia_record(
    name: str = "Feta",
    status: str = "registered",
) -> dict:
    return {
        "giIdentifier": "EUGI00000013179",
        "protectedNames": [name],
        "countries": ["GR"],
        "giType": "PDO",
        "productType": "FOOD",
        "status": status,
        "removedFlag": False,
        "euProtectionDate": "2002-10-15",
    }


def _report(status: ResearchStatus = ResearchStatus.NO_DATA) -> ProductResearchReport:
    agent = AgentResearchResult(
        agent_id="origin-regionality",
        domain=ResearchDomain.ORIGIN_REGIONALITY,
        status=status,
        review_reasons=["Provider unavailable."] if status == ResearchStatus.FAILED else [],
    )
    return ProductResearchReport(
        product_id="test-product",
        product_name="Feta",
        generated_at=datetime.now(timezone.utc),
        agents=[agent],
        score_note="No numeric score generated.",
    )


class EmptySearchProvider:
    async def search(self, query: str) -> WebSearchResponse:
        return WebSearchResponse(results=[])


class EAmbrosiaResearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_origin_agent_handles_web_search_results(self) -> None:
        search_provider = AsyncMock()
        search_provider.search.return_value = WebSearchResponse(
            results=[
                WebSearchResult(
                    title="Mineral water product page",
                    url="https://manufacturer.example/mineral-water",
                    content="Bottled in Germany.",
                )
            ]
        )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json=[])
            )
        ) as client:
            result = await OriginResearchAgent(
                client=client,
                search_provider=search_provider,
            ).research(_product("Ivorell natürliches Mineralwasser"))

        self.assertEqual(result.status, ResearchStatus.NEEDS_REVIEW)
        self.assertIn("manufacturer.example", result.sources_considered)
        self.assertEqual(
            result.findings[0].evidence[0].source.publisher,
            "manufacturer.example",
        )

    async def test_origin_agent_reports_candidate_with_register_citation(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(str(request.url.copy_with(query=None)), EAMBROSIA_API)
            self.assertEqual(request.url.params["namelike"], "Feta 200 g")
            self.assertEqual(request.url.params["lang"], "en")
            return httpx.Response(200, json=[_eambrosia_record()])

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            result = await OriginResearchAgent(client).research(_product())

        self.assertEqual(result.status, ResearchStatus.NEEDS_REVIEW)
        self.assertEqual(len(result.findings), 1)
        finding = result.findings[0]
        self.assertEqual(finding.domain, ResearchDomain.ORIGIN_REGIONALITY)
        self.assertIn("does not verify this individual product", finding.explanation)
        self.assertEqual(
            str(finding.evidence[0].source.url).split("?")[0],
            EAMBROSIA_API,
        )
        self.assertEqual(
            finding.evidence[0].source.source_type.value,
            "official_authority",
        )

    async def test_nonmatching_and_unregistered_names_are_not_findings(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=[
                    _eambrosia_record(name="Different cheese"),
                    _eambrosia_record(name="Feta", status="application"),
                ],
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            result = await OriginResearchAgent(client).research(_product())

        self.assertEqual(result.status, ResearchStatus.NO_DATA)
        self.assertEqual(result.findings, [])
        self.assertEqual(result.sources_considered, ["eAmbrosia"])

    async def test_non_food_products_do_not_query_geographical_indications(self) -> None:
        result = await OriginResearchAgent().research(
            _product("Face cream", ProductCategory.COSMETICS)
        )

        self.assertEqual(result.status, ResearchStatus.NOT_CONFIGURED)

    async def test_source_failure_is_visible_as_failed_agent_status(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            result = await OriginResearchAgent(client).research(_product())

        self.assertEqual(result.status, ResearchStatus.FAILED)
        self.assertIn("HTTP 503", result.review_reasons[0])

    async def test_source_adapter_rejects_non_list_payload(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"items": []})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            with self.assertRaisesRegex(EAmbrosiaLookupError, "invalid response"):
                await search_geographical_indications("Feta", client=client)


class ResearchOrchestrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_specialist_agents_return_explicit_states(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[])

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            report = await run_product_research(
                _product("Mineral water"),
                client,
                search_provider=EmptySearchProvider(),
            )

        self.assertEqual(len(report.agents), 6)
        self.assertEqual(report.product_id, "test-product")
        self.assertFalse(report.score_generated)
        statuses = {result.domain: result.status for result in report.agents}
        self.assertEqual(statuses[ResearchDomain.ORIGIN_REGIONALITY], ResearchStatus.NO_DATA)
        self.assertEqual(statuses[ResearchDomain.INGREDIENTS], ResearchStatus.NO_DATA)
        self.assertEqual(
            statuses[ResearchDomain.SUSTAINABILITY_ESG],
            ResearchStatus.NO_DATA,
        )

    def test_research_api_exposes_agent_results(self) -> None:
        report = _report()
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(directory) / "research.sqlite3")},
        ):
            with patch(
                "main.run_product_research",
                new_callable=AsyncMock,
                return_value=report,
            ):
                response = TestClient(app).post(
                    "/api/research",
                    json={"product": _product("Feta").model_dump(mode="json")},
                )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["score_generated"])
        self.assertEqual(response.json()["product_name"], "Feta")

    def test_research_results_cache_for_one_day_by_product_identity(self) -> None:
        product = _product("Feta")
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(directory) / "research.sqlite3")},
        ):
            cached = cache_product_research(product, _report(), now=now)
            still_valid = get_cached_product_research(
                product,
                now=now + RESEARCH_CACHE_TTL - timedelta(seconds=1),
            )
            expired = get_cached_product_research(
                product,
                now=now + RESEARCH_CACHE_TTL,
            )
            other_product = get_cached_product_research(
                _product("Other food"),
                now=now + timedelta(hours=1),
            )

        self.assertFalse(cached.cache_hit)
        self.assertTrue(still_valid.cache_hit)
        self.assertIsNone(expired)
        self.assertIsNone(other_product)

    def test_failed_research_results_are_not_cached(self) -> None:
        product = _product()
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(directory) / "research.sqlite3")},
        ):
            result = cache_product_research(product, _report(ResearchStatus.FAILED))
            cached = get_cached_product_research(product)

        self.assertIsNone(result.cached_at)
        self.assertIsNone(cached)

    def test_summary_warnings_are_not_cached(self) -> None:
        product = _product()
        report = _report().model_copy(
            update={
                "zusammenfassung": ResearchSummary(
                    prompt_version="product-summary-1.0",
                    meldung="KI-Zusammenfassung vorübergehend nicht verfügbar",
                    warnung="Gemini ist vorübergehend nicht erreichbar.",
                )
            }
        )
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(directory) / "research.sqlite3")},
        ):
            result = cache_product_research(product, report)
            cached = get_cached_product_research(product)

        self.assertIsNone(result.cached_at)
        self.assertIsNone(cached)

    def test_source_registry_explains_active_and_pending_connectors(self) -> None:
        with patch.dict(os.environ, {"TAVILY_API_KEY": ""}):
            response = TestClient(app).get("/api/research/sources")

        self.assertEqual(response.status_code, 200)
        sources = {source["source_id"]: source for source in response.json()}
        self.assertEqual(sources["eambrosia"]["status"], "connected")
        self.assertEqual(sources["cosing"]["status"], "portal_only")
        self.assertEqual(
            sources["manufacturer_reports"]["status"],
            "optional_credentials",
        )
        self.assertIn("product", sources["manufacturer_reports"]["search_query_template"])

        with patch.dict(os.environ, {"TAVILY_API_KEY": "synthetic-key"}):
            configured_response = TestClient(app).get("/api/research/sources")
        configured_sources = {
            source["source_id"]: source for source in configured_response.json()
        }
        self.assertEqual(
            configured_sources["manufacturer_reports"]["status"],
            "credentials_configured",
        )


class RelevanceClassificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_fallback_uses_structured_json_output(self) -> None:
        product = Product(
            product_id="current-product",
            name="Milch 3,5 %",
            category=ProductCategory.FOOD,
            comparison_group="milk",
        )
        with patch(
            "agents.relevance.llm_client.generate_json",
            new_callable=AsyncMock,
            return_value={
                "stufe": "D",
                "begruendung": "Keine eindeutige Produktzuordnung.",
                "aehnlich": [],
                "abweichungen": [],
            },
        ) as generate_json:
            finding = await classify_finding(
                product,
                _web_finding("Milch im Sortiment", "Neue Angebote bei Milch."),
            )

        request = generate_json.await_args.kwargs
        self.assertEqual(
            request["response_schema"]["properties"]["stufe"]["enum"],
            ["A", "B", "C", "D"],
        )
        self.assertEqual(finding.stufe, RelevanceTier.UNRELATED)

    async def test_exact_gtin_is_classified_as_a(self) -> None:
        finding = await classify_finding(
            Product(
                product_id="4001234567890",
                name="H-Milch 3,5 %",
                category=ProductCategory.FOOD,
                comparison_group="milk",
                brand="Müller",
            ),
            _web_finding(
                "H-Milch 3,5 % Müller",
                "Produkt GTIN 4001234567890",
            ),
        )

        self.assertEqual(finding.stufe, RelevanceTier.EXACT_PRODUCT)

    async def test_brand_and_name_match_allow_variant_deviations(self) -> None:
        finding = await classify_finding(
            Product(
                product_id="current-product",
                name="Haltbare Vollmilch 1,5 %",
                category=ProductCategory.FOOD,
                comparison_group="milk",
                brand="Müller",
            ),
            _web_finding(
                "Frische Vollmilch 3,5 % Müller",
                "Frische Vollmilch, Fettgehalt 3,5 Prozent.",
            ),
        )

        self.assertEqual(finding.stufe, RelevanceTier.NAME_AND_BRAND)
        self.assertIn("1,5 %", finding.abweichungen)
        self.assertIn("3,5 %", finding.abweichungen)

    async def test_fddb_brand_in_excerpt_classifies_milbona_milk_as_b(self) -> None:
        finding = await classify_finding(
            Product(
                product_id="4335619001039",
                name="Fettarme Milch",
                category=ProductCategory.FOOD,
                comparison_group="milk",
                brand="Milbona",
            ),
            _web_finding(
                "Kalorien für Haltbare fettarme Milch, 1,5% "
                "(Milch, Milcherzeugnisse) - Fddb",
                "Milbona Fettarme Milch, 1,5 %; Nährwerte pro 100 ml.",
            ),
        )

        self.assertEqual(finding.stufe, RelevanceTier.NAME_AND_BRAND)
        self.assertIn("Marke", finding.begruendung)

    async def test_other_gtin_is_kept_and_labelled_as_similar_product(self) -> None:
        finding = await classify_finding(
            Product(
                product_id="current-product",
                name="H-Milch 3,5 %",
                category=ProductCategory.FOOD,
                comparison_group="milk",
                brand="Müller",
            ),
            _web_finding(
                "H-Milch 3,5 % Müller GTIN 4001234567890",
                "GTIN 4001234567890",
            ),
        )

        self.assertEqual(finding.stufe, RelevanceTier.SIMILAR_PRODUCT)
        self.assertEqual(
            finding.relevanz_label,
            "Andere GTIN: 4001234567890",
        )
        self.assertTrue(finding.aehnlich)
        self.assertIn("Andere GTIN: 4001234567890", finding.abweichungen)

    async def test_different_product_gtin_is_classified_as_unrelated(self) -> None:
        finding = await classify_finding(
            Product(
                product_id="current-product",
                name="H-Milch 3,5 %",
                category=ProductCategory.FOOD,
                comparison_group="milk",
                brand="Müller",
            ),
            _web_finding(
                "Rückruf H-Milch 3,5 % Müller 2017 GTIN 4001234567890",
                "Rückruf aus dem Jahr 2017. GTIN 4001234567890",
            ),
        )

        self.assertEqual(finding.stufe, RelevanceTier.UNRELATED)
        self.assertIn("alten Rückruf", finding.begruendung)
        self.assertEqual(
            len(
                await classify_findings(
                    Product(
                        product_id="current-product",
                        name="H-Milch 3,5 %",
                        category=ProductCategory.FOOD,
                        comparison_group="milk",
                        brand="Müller",
                    ),
                    [finding],
                )
            ),
            1,
        )

    def test_old_cache_entry_without_relevance_fields_is_readable(self) -> None:
        product = _product("Feta")
        report = ProductResearchReport(
            product_id=product.product_id,
            product_name=product.name,
            generated_at=datetime.now(timezone.utc),
            agents=[
                AgentResearchResult(
                    agent_id="ingredients",
                    domain=ResearchDomain.INGREDIENTS,
                    status=ResearchStatus.NEEDS_REVIEW,
                    findings=[
                        _web_finding("Feta ingredients", "Feta product information")
                    ],
                    review_reasons=["Treffer bitte prüfen."],
                )
            ],
            score_note="No score.",
        )
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "research.sqlite3"
            with patch.dict(
                os.environ,
                {"PRODUCT_TRUST_DATABASE": str(database_path)},
            ):
                cache_product_research(product, report)
                with sqlite3.connect(database_path) as connection:
                    row = connection.execute(
                        "SELECT cache_key, report_json FROM product_research_cache"
                    ).fetchone()
                    cached_json = json.loads(row[1])
                    for field in (
                        "stufe",
                        "begruendung",
                        "relevanz_label",
                        "aehnlich",
                        "abweichungen",
                    ):
                        cached_json["agents"][0]["findings"][0].pop(field, None)
                    connection.execute(
                        "UPDATE product_research_cache SET report_json = ? WHERE cache_key = ?",
                        (json.dumps(cached_json), row[0]),
                    )

                cached = get_cached_product_research(product)

        self.assertIsNotNone(cached)
        finding = cached.agents[0].findings[0]
        self.assertIsNone(finding.stufe)
        self.assertEqual(finding.aehnlich, [])


def _web_finding(title: str, excerpt: str):
    from agents.web_research import _source_finding

    return _source_finding(
        ResearchDomain.INGREDIENTS,
        "test query",
        WebSearchResult(
            title=title,
            url="https://example.org/result",
            content=excerpt,
        ),
    )


if __name__ == "__main__":
    unittest.main()
