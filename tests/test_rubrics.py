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
        self.assertEqual(body["report"]["provisional_score"], 47.0)
        self.assertIsNone(body["report"]["overall_score"])

    def test_other_category_is_not_assessable(self) -> None:
        response = self.client.post(
            "/api/rubric-assessment",
            json={"product": product_payload("other")},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["applicable"])
        self.assertIsNone(body["report"]["provisional_score"])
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


if __name__ == "__main__":
    unittest.main()
