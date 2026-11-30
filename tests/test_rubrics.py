"""Synthetic tests for the food rubric, provisional score and input limits."""

import os
import tempfile
import unittest
from decimal import Decimal

from fastapi.testclient import TestClient
from pydantic import ValidationError

from main import app
from schemas.cost import CostPerUseRequest
from schemas.product import DataStatus, Pillar, Product, ProductCategory, ProductEvaluation
from scoring.calculator import calculate_score
from scoring.rubrics import (
    RubricInput,
    assess_environment,
    assess_ingredients,
    assess_product,
    assess_seals,
    extract_additive_codes,
)

CITRUS_TEXT = (
    "SYNTHETIC: Mandarinen, Konserviert mit Imazalil, Thiabendazol (E-904,E-914)"
)


def product_payload(category: str = "food") -> dict:
    return {
        "product_id": "test-only",
        "name": "SYNTHETIC TEST DATA ONLY",
        "category": category,
        "comparison_group": "test-group",
    }


class RubricRuleTests(unittest.TestCase):
    def test_additive_codes_are_normalized(self) -> None:
        self.assertEqual(extract_additive_codes("E-904, e 914 und E330"), ["E330", "E904", "E914"])

    def test_fungicides_and_waxes_are_scored_separately(self) -> None:
        assessment = assess_ingredients(RubricInput(ingredients_text=CITRUS_TEXT))

        self.assertEqual(assessment.status, DataStatus.ESTIMATED)
        self.assertEqual(assessment.score, 52.0)
        self.assertIn("imazalil", assessment.scoring_rationale)
        self.assertIn("E904", assessment.scoring_rationale)

    def test_clean_ingredient_list_keeps_base_score(self) -> None:
        assessment = assess_ingredients(RubricInput(ingredients_text="SYNTHETIC: Äpfel"))

        self.assertEqual(assessment.score, 70.0)

    def test_missing_ingredients_stay_unknown(self) -> None:
        assessment = assess_ingredients(RubricInput(ingredients_text="  "))

        self.assertEqual(assessment.status, DataStatus.UNKNOWN)
        self.assertIsNone(assessment.score)

    def test_organic_and_fairtrade_labels_raise_the_seal_score(self) -> None:
        assessment = assess_seals(
            RubricInput(labels=["en:organic", "en:fairtrade-international"])
        )

        self.assertEqual(assessment.score, 95.0)

    def test_trade_class_is_not_a_seal(self) -> None:
        assessment = assess_seals(RubricInput(labels=["en:class-i"]))

        self.assertEqual(assessment.score, 40.0)
        self.assertIn("zählen nicht als Nachhaltigkeitssiegel", assessment.scoring_rationale)

    def test_no_labels_is_an_estimate_not_unknown(self) -> None:
        assessment = assess_seals(RubricInput())

        self.assertEqual(assessment.status, DataStatus.ESTIMATED)
        self.assertEqual(assessment.score, 40.0)
        self.assertIn("unvollständig", assessment.scoring_rationale)

    def test_eco_score_maps_to_points_and_unknown_stays_unknown(self) -> None:
        self.assertEqual(assess_environment(RubricInput(environment_score_grade="B")).score, 75.0)
        self.assertEqual(
            assess_environment(RubricInput(environment_score_grade="unknown")).status,
            DataStatus.UNKNOWN,
        )

    def test_non_food_categories_have_no_rubric(self) -> None:
        for category in (ProductCategory.OTHER, ProductCategory.COSMETICS, ProductCategory.TEXTILES):
            with self.subTest(category=category):
                applicable, note, assessments = assess_product(category, RubricInput())
                self.assertFalse(applicable)
                self.assertIn("keine Bewertungsrubrik", note)
                self.assertEqual(assessments, [])


class ProvisionalScoreTests(unittest.TestCase):
    def evaluation(self) -> ProductEvaluation:
        _, _, assessments = assess_product(
            ProductCategory.FOOD, RubricInput(ingredients_text=CITRUS_TEXT)
        )
        return ProductEvaluation(
            product=Product(**product_payload()),
            assessments=assessments,
        )

    def test_provisional_score_reweights_covered_pillars(self) -> None:
        report = calculate_score(self.evaluation())

        self.assertIsNone(report.overall_score)
        # (52 * 0.35 + 40 * 0.25) / 0.60 = 47.0
        self.assertEqual(report.provisional_score, 47.0)
        self.assertEqual(report.provisional_status, DataStatus.ESTIMATED)
        self.assertEqual(report.provisional_weight_coverage_percent, 60.0)
        self.assertIn("2 von 4", report.provisional_note)
        self.assertTrue(report.needs_human_review)

    def test_single_pillar_gives_no_provisional_score(self) -> None:
        evaluation = self.evaluation()
        evaluation.assessments = evaluation.assessments[:1]

        report = calculate_score(evaluation)

        self.assertIsNone(report.provisional_score)
        self.assertIsNone(report.provisional_note)

    def test_complete_score_has_no_provisional_value(self) -> None:
        evaluation = self.evaluation()
        for pillar in (Pillar.ESG, Pillar.PERFORMANCE_LCA):
            evaluation.assessments.append(
                type(evaluation.assessments[0])(
                    pillar=pillar,
                    status=DataStatus.ESTIMATED,
                    score=50,
                    estimation_basis="SYNTHETIC TEST DATA ONLY",
                    rubric_version="test",
                )
            )

        report = calculate_score(evaluation)

        self.assertIsNotNone(report.overall_score)
        self.assertIsNone(report.provisional_score)


class RubricApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        os.environ["PRODUCT_TRUST_DATABASE"] = os.path.join(self.directory.name, "t.sqlite3")
        self.addCleanup(os.environ.pop, "PRODUCT_TRUST_DATABASE", None)
        self.client = TestClient(app)

    def test_food_assessment_returns_provisional_report(self) -> None:
        response = self.client.post(
            "/api/rubric-assessment",
            json={
                "product": product_payload(),
                "ingredients_text": CITRUS_TEXT,
                "labels": ["en:class-i"],
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["applicable"])
        # 52*0.35 + 40*0.25 + 50*0.20 + 50*0.20 = 48.2 (ESG and LCA are placeholders)
        self.assertEqual(body["report"]["overall_score"], 48.2)
        self.assertEqual(body["pillar_quality"]["esg"]["level"], "gering")
        self.assertIn("platzhalter", [c["id"] for c in body["plausibility"]["checks"]])
        self.assertFalse(body["plausibility"]["human_review_required"])

    def test_other_category_is_not_assessable(self) -> None:
        response = self.client.post(
            "/api/rubric-assessment",
            json={"product": product_payload("other")},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["applicable"])
        self.assertIsNone(body["report"]["provisional_score"])
        self.assertIsNone(body["plausibility"])
        self.assertIn("keine Bewertungsrubrik", body["note"])


class InputLimitTests(unittest.TestCase):
    def cost_values(self, **overrides) -> dict:
        values = {
            "purchase_price": "1e999999",
            "currency": "EUR",
            "usage_unit_label": "x",
            "price_status": "estimated",
            "price_estimation_basis": "SYNTHETIC",
            "usage_units": 3,
            "usage_status": "estimated",
            "usage_estimation_basis": "SYNTHETIC",
        }
        values.update(overrides)
        return values

    def test_huge_price_is_rejected_instead_of_crashing(self) -> None:
        with self.assertRaises(ValidationError):
            CostPerUseRequest(**self.cost_values())
        with self.assertRaises(ValidationError):
            CostPerUseRequest(**self.cost_values(purchase_price="1", usage_units="1e999999"))

    def test_api_returns_422_for_huge_price(self) -> None:
        response = TestClient(app).post("/cost-per-use", json=self.cost_values())

        self.assertEqual(response.status_code, 422)

    def test_values_at_the_limit_are_accepted(self) -> None:
        request = CostPerUseRequest(
            **self.cost_values(purchase_price=str(Decimal("1000000")))
        )

        self.assertEqual(request.purchase_price, Decimal("1000000"))

    def test_overlong_product_name_is_rejected(self) -> None:
        payload = product_payload()
        payload["name"] = "x" * 201

        with self.assertRaises(ValidationError):
            Product(**payload)


class PlausibilityAgentTests(unittest.TestCase):
    def run_agent(self, data: RubricInput, categories=()):
        from scoring.plausibility import check_plausibility
        from scoring.rubrics import assess_all_pillars

        full = assess_all_pillars(ProductCategory.FOOD, data)
        report = calculate_score(
            ProductEvaluation(product=Product(**product_payload()), assessments=full.assessments)
        )
        return check_plausibility(data, report, list(categories), full.placeholders)

    def test_clean_product_needs_no_human_review(self) -> None:
        result = self.run_agent(RubricInput(ingredients_text="SYNTHETIC: Äpfel"))

        self.assertFalse(result.human_review_required)

    def test_garbled_ingredients_are_flagged(self) -> None:
        result = self.run_agent(
            RubricInput(ingredients_text="Ja 6 mm * verpackung 100% slim filter 120 stu")
        )

        self.assertTrue(result.human_review_required)
        self.assertIn("zutaten_lesbar", [c.id for c in result.checks if c.status == "warnung"])

    def test_non_food_category_is_flagged(self) -> None:
        result = self.run_agent(RubricInput(), categories=["en:Zigarettenzubehör"])

        self.assertIn("kategorie_passt", [c.id for c in result.checks if c.status == "warnung"])

    def test_organic_with_fungicide_is_a_contradiction(self) -> None:
        result = self.run_agent(
            RubricInput(ingredients_text="SYNTHETIC: Mandarinen, Imazalil", labels=["en:organic"])
        )

        self.assertIn("bio_widerspruch", [c.id for c in result.checks if c.status == "warnung"])


class AlternativesTests(unittest.IsolatedAsyncioTestCase):
    def transport(self):
        import httpx

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "world.openfoodfacts.org":
                return httpx.Response(200, json={"products": [
                    {"code": "1111111111111", "product_name": "SYNTHETIC Bio", "labels_tags": ["en:organic"], "ingredients_text": "SYNTHETIC: Mandarinen"},
                    {"code": "2222222222222", "product_name": "SYNTHETIC Konv", "labels_tags": [], "ingredients_text": "SYNTHETIC: Mandarinen, Imazalil"},
                    {"code": "3333333333333", "product_name": "SYNTHETIC Dritte", "labels_tags": [], "ingredients_text": "SYNTHETIC: Mandarinen"},
                    {"code": "9999999999999", "product_name": "SYNTHETIC Selbst", "labels_tags": []},
                    {"code": "4444444444444", "product_name": "  "},
                ]})
            code = request.url.params["product_code"]
            if code == "1111111111111":
                return httpx.Response(200, json={"items": [{"price": 3.5, "currency": "EUR", "date": "2026-11-01", "location": {"osm_name": "SYNTHETIC Markt"}}]})
            return httpx.Response(200, json={"items": []})

        return httpx.MockTransport(handler)

    async def test_search_excludes_own_barcode_and_unnamed_products(self) -> None:
        import httpx
        from data.sources.alternatives import search_similar_products

        async with httpx.AsyncClient(transport=self.transport()) as client:
            found = await search_similar_products(client, "en:clementines", "9999999999999")

        self.assertEqual([c["code"] for c in found], ["1111111111111", "2222222222222", "3333333333333"])

    async def test_prices_are_optional_and_ranking_flags_hints(self) -> None:
        import httpx
        from data.sources.alternatives import fetch_prices, search_similar_products
        from schemas.rubric import PriceInfo
        from scoring.alternatives import rank_alternatives, score_candidate

        async with httpx.AsyncClient(transport=self.transport()) as client:
            found = await search_similar_products(client, "en:clementines", None)
            items = [score_candidate(c) for c in found]
            prices = await fetch_prices(client, [i.barcode for i in items], "EUR")

        ranked = rank_alternatives(
            48.2, PriceInfo(amount=4.0, currency="EUR", source="Eigene Eingabe"), items, prices
        )

        self.assertEqual(ranked[0].barcode, "1111111111111")
        self.assertTrue(ranked[0].more_sustainable)
        self.assertTrue(ranked[0].cheaper)
        self.assertIsNone(ranked[1].price)
        self.assertIsNone(ranked[1].cheaper)

    def test_category_tags_skip_generic_and_normalize(self) -> None:
        from data.sources.alternatives import candidate_category_tags

        tags = candidate_category_tags(["en:Pflanzliche Lebensmittel", "en:Frische Früchte", "en:Clementinen"])

        self.assertEqual(tags, ["en:frische-früchte", "en:clementinen"])

    async def test_name_search_is_used_when_tags_find_nothing(self) -> None:
        import httpx
        from data.sources.alternatives import find_candidates, name_search_terms

        self.assertEqual(name_search_terms("Clementinen (Clemenules)"), "Clementinen")

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/api/v2/search"):
                return httpx.Response(200, json={"products": []})
            self.assertEqual(request.url.params["search_terms"], "Clementinen")
            return httpx.Response(200, json={"products": [
                {"code": "1111111111111", "product_name": "SYNTHETIC A"},
            ]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            found, used, log = await find_candidates(
                client, ["en:clementinen"], "Clementinen (Clemenules)", None
            )

        self.assertEqual(len(found), 1)
        self.assertEqual(used, "Suchbegriff: Clementinen")
        self.assertEqual(log, ["Kategorie en:clementinen: 0 Treffer", 'Namenssuche "Clementinen": 1 Treffer'])

    async def test_temporary_503_is_retried_once(self) -> None:
        import httpx
        from unittest.mock import patch
        from data.sources import alternatives as module

        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(1)
            if len(calls) == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={"products": [
                {"code": str(i) * 8, "product_name": f"SYNTHETIC {i}"} for i in range(1, 4)
            ]})

        with patch.object(module, "RETRY_DELAY_SECONDS", 0):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                found, used, log = await module.find_candidates(client, ["en:x"], "Apfel", None)

        self.assertEqual(len(found), 3)
        self.assertEqual(len(calls), 2)
        self.assertEqual(used, "en:x")

    async def test_persistent_503_stops_further_requests(self) -> None:
        import httpx
        from unittest.mock import patch
        from data.sources import alternatives as module

        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(1)
            return httpx.Response(503)

        with patch.object(module, "RETRY_DELAY_SECONDS", 0):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                found, used, log = await module.find_candidates(
                    client, ["en:a", "en:b", "en:c"], "Apfel Bio", None
                )

        self.assertEqual(found, [])
        self.assertEqual(len(calls), 2)  # one try plus one retry, then stop
        self.assertTrue(any("überlastet" in line for line in log))

    async def test_search_errors_are_reported_not_hidden(self) -> None:
        import httpx
        from data.sources.alternatives import find_candidates

        from unittest.mock import patch
        from data.sources import alternatives as module

        transport = httpx.MockTransport(lambda request: httpx.Response(429))
        with patch.object(module, "RETRY_DELAY_SECONDS", 0):
            async with httpx.AsyncClient(transport=transport) as client:
                found, used, log = await find_candidates(client, ["en:x"], "Apfel Bio", None)

        self.assertEqual(found, [])
        self.assertIsNone(used)
        self.assertIn("HTTP 429", log[0])

    def test_german_names_and_odd_catalog_values_do_not_crash(self) -> None:
        from scoring.alternatives import score_candidates_safely

        candidates = [
            {"code": "1", "product_name": "SYNTHETIC Süße Äpfel & Birnen 🍎", "ingredients_text": "SYNTHETIC: Äpfel"},
            {"code": "2", "product_name": "SYNTHETIC Zahl", "ecoscore_grade": 5, "ingredients_text": 7},
            {"code": "3" * 150, "product_name": "SYNTHETIC Langer Code"},
        ]

        items = score_candidates_safely(candidates)

        self.assertEqual(len(items), 3)
        self.assertTrue(all(item.score is not None for item in items))

    def test_one_broken_candidate_is_skipped_not_fatal(self) -> None:
        from scoring.alternatives import score_candidates_safely

        items = score_candidates_safely([{"product_name": "SYNTHETIC ohne Code"}, {"code": "1", "product_name": "SYNTHETIC ok"}])

        self.assertEqual([item.barcode for item in items], ["1"])

    def test_non_food_returns_note_without_network(self) -> None:
        response = TestClient(app).post(
            "/api/alternatives",
            json={"product": product_payload("other")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])
        self.assertIn("keine Bewertungsrubrik", response.json()["notes"][0])


if __name__ == "__main__":
    unittest.main()
