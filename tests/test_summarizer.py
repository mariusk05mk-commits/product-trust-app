"""Tests for summary evidence rules and recovery behavior."""

import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from agents.llm_client import GeminiUnavailableError
from agents.summarizer import summarize_research
from schemas.product import (
    Evidence,
    Product,
    ProductCategory,
    SourceReference,
    SourceType,
)
from schemas.research import (
    AgentResearchResult,
    ProductResearchReport,
    ResearchDomain,
    ResearchFinding,
    ResearchStatus,
    RelevanceTier,
    SummaryStatus,
)


def _product() -> Product:
    return Product(
        product_id="12345678",
        name="Beispiel Milch",
        category=ProductCategory.FOOD,
        comparison_group="milk",
        brand="Beispielmarke",
    )


def _finding(
    hit_id: str,
    tier: RelevanceTier,
    domain: ResearchDomain = ResearchDomain.HEALTH,
    excerpt: str = "Nährwertangaben zum Produkt Beispiel Milch.",
    title: str = "Beispiel Milch Nährwerte",
) -> ResearchFinding:
    return ResearchFinding(
        domain=domain,
        claim="Prüfhinweis",
        explanation="Der Treffer ist noch nicht unabhängig geprüft.",
        evidence=[
            Evidence(
                statement=excerpt,
                source_excerpt=excerpt,
                source_locator="Seitenausschnitt",
                source=SourceReference(
                    title=title,
                    publisher="Beispielquelle",
                    url=f"https://example.org/{hit_id}",
                    source_type=SourceType.OTHER,
                    accessed_at=datetime.now(timezone.utc),
                ),
            )
        ],
        stufe=tier,
        treffer_id=hit_id,
    )


def _report(*findings: ResearchFinding) -> ProductResearchReport:
    agent_results = []
    for domain in dict.fromkeys(finding.domain for finding in findings):
        agent_results.append(
            AgentResearchResult(
                agent_id=domain.value,
                domain=domain,
                status=ResearchStatus.NEEDS_REVIEW,
                findings=[finding for finding in findings if finding.domain == domain],
                review_reasons=["Treffer vor einer Bewertung prüfen."],
            )
        )
    return ProductResearchReport(
        product_id="12345678",
        product_name="Beispiel Milch",
        generated_at=datetime.now(timezone.utc),
        agents=agent_results,
        score_note="Noch kein Score.",
    )


def _payload(
    *,
    statements=None,
    ingredients=None,
    similar=None,
) -> dict:
    return {
        "aussagen": statements or [],
        "zutaten": ingredients or [],
        "hinweise_aehnliche_produkte": similar or [],
    }


class SummaryValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_english_summary_is_retried_and_only_german_text_is_kept(self) -> None:
        finding = _finding("hit-a", RelevanceTier.EXACT_PRODUCT)
        english = _payload(
            statements=[
                {
                    "bereich": "health",
                    "text": "This product has nutrition information.",
                    "beleg_ids": ["hit-a"],
                }
            ]
        )
        german = _payload(
            statements=[
                {
                    "bereich": "health",
                    "text": "Dieses Produkt enthält Nährwertangaben.",
                    "beleg_ids": ["hit-a"],
                }
            ]
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=[english, german],
        ) as generate_json:
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(generate_json.await_count, 2)
        self.assertEqual(
            result.zusammenfassung.aussagen[0].text,
            "Dieses Produkt enthält Nährwertangaben.",
        )
        self.assertEqual(
            result.zusammenfassung.aussagen[0].treffer_ids,
            ["hit-a"],
        )
        self.assertEqual(
            result.zusammenfassung.validierungsfehler[0].regel,
            "sprache_nicht_deutsch",
        )
        self.assertEqual(
            result.zusammenfassung.validierungsfehler[0].beleg_ids,
            ["hit-a"],
        )
        self.assertEqual(
            result.zusammenfassung.status,
            SummaryStatus.COMPLETE,
        )

    async def test_processing_step_is_not_returned_as_an_ingredient(self) -> None:
        finding = _finding(
            "hit-ingredients",
            RelevanceTier.EXACT_PRODUCT,
            domain=ResearchDomain.INGREDIENTS,
            excerpt="pasteurisiert 22,7 % Milch",
            title="Milchverpackung und Produkttext",
        )
        processing_step = _payload(
            ingredients=[
                {
                    "bereich": "ingredients",
                    "text": "Pasteurisiert 22,7 % ist eine Zutat.",
                    "beleg_ids": ["hit-ingredients"],
                }
            ]
        )
        empty = _payload()
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=[processing_step, empty],
        ):
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(result.zusammenfassung.zutaten, [])
        self.assertEqual(
            result.zusammenfassung.zutatenliste_hinweis.text,
            "Zutatenliste nicht sauber erfasst.",
        )

    async def test_german_ingredient_nouns_are_valid_without_sentence_grammar(self) -> None:
        finding = _finding(
            "hit-clean-ingredients",
            RelevanceTier.EXACT_PRODUCT,
            domain=ResearchDomain.INGREDIENTS,
            excerpt="Zutaten: Milch, Wasser, Salz.",
            title="Zutatenliste Beispiel Milch",
        )
        ingredients = _payload(
            ingredients=[
                {
                    "bereich": "ingredients",
                    "text": "Milch, Wasser, Salz.",
                    "beleg_ids": ["hit-clean-ingredients"],
                }
            ]
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            return_value=ingredients,
        ):
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(
            result.zusammenfassung.zutaten[0].text,
            "Milch, Wasser, Salz.",
        )
        self.assertIsNone(result.zusammenfassung.zutatenliste_hinweis)

    async def test_ocr_seal_text_is_not_presented_as_ingredients(self) -> None:
        finding = _finding(
            "hit-ocr",
            RelevanceTier.EXACT_PRODUCT,
            domain=ResearchDomain.INGREDIENTS,
            excerpt="Bio-Siegel, Haltungsform 3 und jetzt neu.",
            title="Packung Produkt Beispiel Milch",
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            return_value=_payload(),
        ):
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(result.zusammenfassung.zutaten, [])
        self.assertEqual(
            result.zusammenfassung.zutatenliste_hinweis.text,
            "Zutatenliste nicht sauber erfasst.",
        )

    async def test_buttermilk_hit_cannot_support_a_milk_manufacturer_claim(self) -> None:
        finding = _finding(
            "hit-buttermilk",
            RelevanceTier.NAME_AND_BRAND,
            domain=ResearchDomain.ORIGIN_REGIONALITY,
            excerpt="Buttermilch Müller",
            title="Buttermilch von Müller",
        )
        unsupported_claim = _payload(
            statements=[
                {
                    "bereich": "origin_regionality",
                    "text": "Der Hersteller der Milch ist Müller.",
                    "beleg_ids": ["hit-buttermilk"],
                }
            ]
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=[unsupported_claim, unsupported_claim],
        ):
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(result.zusammenfassung.aussagen, [])
        self.assertEqual(
            result.zusammenfassung.meldung,
            "Nicht genügend belegte Angaben",
        )
        self.assertEqual(
            result.zusammenfassung.validierungsfehler[-1].regel,
            "kein_direktbeleg_hersteller_haendler_herkunft",
        )
        self.assertEqual(len(result.agents[0].findings), 1)

    async def test_fddb_summary_keeps_valid_statement_and_reports_bad_claims(self) -> None:
        product = Product(
            product_id="4335619001039",
            name="Fettarme Milch",
            category=ProductCategory.FOOD,
            comparison_group="milk",
            brand="Milbona",
        )
        hit_id = "hit-0a1b2c3d4e5f"
        finding = _finding(
            hit_id,
            RelevanceTier.NAME_AND_BRAND,
            domain=ResearchDomain.INGREDIENTS,
            excerpt="Milbona Fettarme Milch, 1,5 %; Energie 46 kcal je 100 ml.",
            title=(
                "Kalorien für Haltbare fettarme Milch, 1,5% "
                "(Milch, Milcherzeugnisse) - Fddb"
            ),
        )
        response = _payload(
            statements=[
                {
                    "bereich": "ingredients",
                    "text": "Der Treffer nennt 46 kcal je 100 ml.",
                    "beleg_ids": [hit_id],
                },
                {
                    "bereich": "ingredients",
                    "text": "Der Hersteller der Milch ist Milbona.",
                    "beleg_ids": [hit_id],
                },
            ]
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=[response, response],
        ) as generate_json:
            with self.assertLogs("agents.summarizer", level="WARNING") as logs:
                result = await summarize_research(product, _report(finding))

        summary = result.zusammenfassung
        request = generate_json.await_args.kwargs
        self.assertIn(
            "beleg_ids",
            request["response_schema"]["properties"]["aussagen"]["items"]["properties"],
        )
        self.assertIn(hit_id, request["prompt"])
        self.assertEqual(summary.status, SummaryStatus.PARTIAL)
        self.assertEqual(
            [statement.text for statement in summary.aussagen],
            ["Der Treffer nennt 46 kcal je 100 ml."],
        )
        self.assertEqual(len(summary.validierungsfehler), 2)
        self.assertEqual(
            [issue.versuch for issue in summary.validierungsfehler],
            [1, 2],
        )
        self.assertTrue(
            all(
                issue.regel == "kein_direktbeleg_hersteller_haendler_herkunft"
                and issue.beleg_ids == [hit_id]
                and issue.aussage == "Der Hersteller der Milch ist Milbona."
                for issue in summary.validierungsfehler
            )
        )
        self.assertIn("rule=kein_direktbeleg_hersteller_haendler_herkunft", logs.output[0])
        self.assertIn(hit_id, logs.output[0])
        self.assertNotIn("Milbona.", logs.output[0])

    async def test_unexpected_beleg_id_format_is_rejected(self) -> None:
        hit_id = "hit-0a1b2c3d4e5f"
        finding = _finding(hit_id, RelevanceTier.EXACT_PRODUCT)
        malformed = _payload(
            statements=[
                {
                    "bereich": "health",
                    "text": "Der Treffer nennt Nährwertangaben.",
                    "beleg_ids": ["source-123"],
                }
            ]
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=[malformed, malformed],
        ):
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(result.zusammenfassung.aussagen, [])
        self.assertEqual(
            [issue.regel for issue in result.zusammenfassung.validierungsfehler],
            ["beleg_id_format_ungueltig", "beleg_id_format_ungueltig"],
        )
        self.assertEqual(
            result.zusammenfassung.validierungsfehler[0].beleg_ids,
            ["source-123"],
        )

    async def test_c_hits_are_separate_and_d_hits_are_not_sent_to_the_model(self) -> None:
        a = _finding("hit-a", RelevanceTier.NAME_AND_BRAND)
        c = _finding("hit-c", RelevanceTier.SIMILAR_PRODUCT)
        d = _finding("hit-d", RelevanceTier.UNRELATED, excerpt="irrelevanter Rückruf")
        captured_prompts = []

        async def generate_json(**kwargs):
            captured_prompts.append(kwargs["prompt"])
            return _payload(
                statements=[
                    {
                        "bereich": "health",
                        "text": "Die Quelle nennt Nährwertangaben.",
                        "beleg_ids": ["hit-a"],
                    }
                ],
                similar=[
                    {
                        "bereich": "health",
                        "text": "Der Treffer betrifft ein ähnliches Produkt.",
                        "beleg_ids": ["hit-c"],
                    }
                ],
            )

        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=generate_json,
        ):
            result = await summarize_research(_product(), _report(a, c, d))

        self.assertNotIn("irrelevanter Rückruf", captured_prompts[0])
        self.assertEqual(
            result.zusammenfassung.aussagen[0].treffer_ids,
            ["hit-a"],
        )
        self.assertEqual(
            result.zusammenfassung.hinweise_aehnliche_produkte[0].treffer_ids,
            ["hit-c"],
        )

    async def test_unavailable_gemini_returns_warning_without_dropping_hits(self) -> None:
        finding = _finding("hit-a", RelevanceTier.EXACT_PRODUCT)
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            side_effect=GeminiUnavailableError(
                "Gemini ist vorübergehend nicht verfügbar.",
                "gemini-3.5-flash-lite",
                "503",
            ),
        ):
            result = await summarize_research(_product(), _report(finding))

        self.assertEqual(
            result.zusammenfassung.meldung,
            "KI-Zusammenfassung vorübergehend nicht verfügbar",
        )
        self.assertEqual(len(result.agents[0].findings), 1)

    async def test_different_salt_values_are_reported_with_both_hit_ids(self) -> None:
        first = _finding(
            "salt-a",
            RelevanceTier.EXACT_PRODUCT,
            excerpt="Salz 0,000325 g.",
        )
        second = _finding(
            "salt-b",
            RelevanceTier.NAME_AND_BRAND,
            excerpt="Salz 0,09 g pro 100 ml.",
        )
        with patch(
            "agents.summarizer.llm_client.generate_json",
            new_callable=AsyncMock,
            return_value=_payload(),
        ):
            result = await summarize_research(_product(), _report(first, second))

        disagreement = result.zusammenfassung.aussagen[0]
        self.assertIn("unterschiedliche Salzangaben", disagreement.text)
        self.assertEqual(set(disagreement.treffer_ids), {"salt-a", "salt-b"})


if __name__ == "__main__":
    unittest.main()
