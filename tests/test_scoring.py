"""Synthetic-only tests for scoring, cost-per-use, and price-performance."""

import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Optional, Set

from fastapi.testclient import TestClient
from pydantic import ValidationError

from main import app
from schemas.cost import CostPerUseRequest
from schemas.product import (
    DataStatus,
    Evidence,
    Pillar,
    PillarAssessment,
    Product,
    ProductCategory,
    ProductEvaluation,
    SourceReference,
    SourceType,
)
from scoring.calculator import calculate_score
from scoring.calculator import calculate_price_performance_index
from scoring.cost_per_use import calculate_cost_per_use


def synthetic_evidence(
    source_type: SourceType = SourceType.OFFICIAL_AUTHORITY,
) -> Evidence:
    return Evidence(
        statement="SYNTHETIC TEST DATA ONLY: evidence fixture.",
        source=SourceReference(
            title="SYNTHETIC TEST SOURCE",
            publisher="SYNTHETIC TEST DATA ONLY",
            url="https://example.org/test-source",
            source_type=source_type,
            accessed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
    )


class SourceReferenceTests(unittest.TestCase):
    def source_values(self) -> Dict[str, object]:
        return {
            "title": "SYNTHETIC TEST SOURCE",
            "publisher": "SYNTHETIC TEST DATA ONLY",
            "url": "https://example.org/test-source",
            "source_type": SourceType.OTHER,
            "accessed_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }

    def test_future_accessed_at_is_rejected(self) -> None:
        values = self.source_values()
        values["accessed_at"] = datetime.now(timezone.utc) + timedelta(days=1)

        with self.assertRaises(ValidationError):
            SourceReference(**values)

    def test_naive_accessed_at_is_rejected(self) -> None:
        values = self.source_values()
        values["accessed_at"] = datetime(2026, 1, 1)

        with self.assertRaises(ValidationError):
            SourceReference(**values)

    def test_missing_source_type_is_rejected(self) -> None:
        values = self.source_values()
        del values["source_type"]

        with self.assertRaises(ValidationError):
            SourceReference(**values)

    def test_future_published_at_is_rejected(self) -> None:
        values = self.source_values()
        values["published_at"] = datetime.now(timezone.utc).date() + timedelta(days=1)

        with self.assertRaises(ValidationError):
            SourceReference(**values)

    def test_valid_source_is_accepted(self) -> None:
        source = SourceReference(**self.source_values())

        self.assertEqual(source.source_type, SourceType.OTHER)


def evaluation_with_scores(
    scores: Dict[Pillar, float],
    estimated_pillars: Optional[Set[Pillar]] = None,
    review_pillars: Optional[Set[Pillar]] = None,
    contradicting_pillars: Optional[Set[Pillar]] = None,
) -> ProductEvaluation:
    estimated_pillars = estimated_pillars or set()
    review_pillars = review_pillars or set()
    contradicting_pillars = contradicting_pillars or set()
    return ProductEvaluation(
        product=Product(
            product_id="test-only",
            name="SYNTHETIC TEST DATA ONLY",
            category=ProductCategory.FOOD,
        ),
        assessments=[
            PillarAssessment(
                pillar=pillar,
                status=(
                    DataStatus.ESTIMATED
                    if pillar in estimated_pillars
                    else DataStatus.DOCUMENTED
                ),
                score=score,
                evidence=[] if pillar in estimated_pillars else [synthetic_evidence()],
                contradicting_evidence=(
                    [synthetic_evidence()]
                    if pillar in contradicting_pillars
                    else []
                ),
                needs_human_review=(
                    pillar in review_pillars or pillar in contradicting_pillars
                ),
                review_reasons=(
                    ["SYNTHETIC TEST DATA ONLY: Source contradicts score."]
                    if pillar in review_pillars or pillar in contradicting_pillars
                    else []
                ),
                estimation_basis=(
                    "SYNTHETIC TEST DATA ONLY: deterministic fixture."
                    if pillar in estimated_pillars
                    else None
                ),
            )
            for pillar, score in scores.items()
        ],
    )


def synthetic_cost_request(
    price: Decimal = Decimal("12.50"),
    usage_units: Optional[Decimal] = Decimal("6"),
    usage_status: DataStatus = DataStatus.DOCUMENTED,
) -> CostPerUseRequest:
    return CostPerUseRequest(
        purchase_price=price,
        currency="EUR",
        price_status=DataStatus.DOCUMENTED,
        price_evidence=[synthetic_evidence()],
        usage_units=usage_units,
        usage_status=usage_status,
        usage_evidence=(
            [synthetic_evidence()]
            if usage_status == DataStatus.DOCUMENTED
            else []
        ),
        usage_estimation_basis=(
            "SYNTHETIC TEST DATA ONLY: deterministic usage fixture."
            if usage_status == DataStatus.ESTIMATED
            else None
        ),
    )


class ScoreCalculatorTests(unittest.TestCase):
    def test_overall_score_is_omitted_when_pillars_are_missing(self) -> None:
        evaluation = evaluation_with_scores(
            {
                Pillar.INGREDIENTS_MATERIALS: 80,
                Pillar.ESG: 60,
            }
        )

        report = calculate_score(evaluation)

        self.assertIsNone(report.overall_score)
        self.assertEqual(report.covered_pillars, 2)
        self.assertEqual(report.coverage_percent, 50)
        self.assertEqual(
            set(report.missing_pillars),
            {Pillar.SEALS_CERTIFICATIONS, Pillar.PERFORMANCE_LCA},
        )

    def test_complete_score_uses_requested_weights_and_retains_evidence(self) -> None:
        evaluation = evaluation_with_scores(
            {
                Pillar.INGREDIENTS_MATERIALS: 80,
                Pillar.SEALS_CERTIFICATIONS: 60,
                Pillar.ESG: 100,
                Pillar.PERFORMANCE_LCA: 40,
            }
        )

        report = calculate_score(evaluation)

        self.assertEqual(report.overall_score, 71)
        self.assertEqual(report.overall_status, DataStatus.DOCUMENTED)
        self.assertEqual(report.coverage_percent, 100)
        self.assertEqual(
            report.weights,
            {
                Pillar.INGREDIENTS_MATERIALS: 0.35,
                Pillar.SEALS_CERTIFICATIONS: 0.25,
                Pillar.ESG: 0.20,
                Pillar.PERFORMANCE_LCA: 0.20,
            },
        )
        self.assertEqual(
            len(report.pillar_scores[Pillar.ESG].evidence),
            1,
        )

    def test_estimates_are_included_and_mark_the_overall_score(self) -> None:
        evaluation = evaluation_with_scores(
            {pillar: 80 for pillar in Pillar},
            estimated_pillars={Pillar.PERFORMANCE_LCA},
        )

        report = calculate_score(evaluation)

        self.assertEqual(report.overall_score, 80)
        self.assertEqual(report.overall_status, DataStatus.ESTIMATED)
        self.assertEqual(
            report.pillar_scores[Pillar.PERFORMANCE_LCA].status,
            DataStatus.ESTIMATED,
        )
        self.assertIn(
            "SYNTHETIC TEST DATA ONLY",
            report.pillar_scores[Pillar.PERFORMANCE_LCA].estimation_basis,
        )
        self.assertTrue(report.needs_human_review)
        self.assertIn(
            "performance_lca: score is an estimate",
            report.review_reasons,
        )

    def test_report_without_review_flags_does_not_need_human_review(self) -> None:
        report = calculate_score(evaluation_with_scores({pillar: 80 for pillar in Pillar}))

        self.assertFalse(report.needs_human_review)
        self.assertEqual(report.review_reasons, [])

    def test_contradiction_sets_report_review_and_prefixes_reason(self) -> None:
        report = calculate_score(
            evaluation_with_scores(
                {pillar: 80 for pillar in Pillar},
                review_pillars={Pillar.ESG},
                contradicting_pillars={Pillar.ESG},
            )
        )

        self.assertTrue(report.needs_human_review)
        self.assertIn(
            "esg: SYNTHETIC TEST DATA ONLY: Source contradicts score.",
            report.review_reasons,
        )
        self.assertEqual(
            len(report.pillar_scores[Pillar.ESG].contradicting_evidence),
            1,
        )
        self.assertTrue(report.pillar_scores[Pillar.ESG].needs_human_review)

    def test_overall_score_is_unchanged_by_review_flags(self) -> None:
        scores = {pillar: 80 for pillar in Pillar}
        unflagged = calculate_score(evaluation_with_scores(scores))
        flagged = calculate_score(
            evaluation_with_scores(
                scores,
                review_pillars={Pillar.ESG},
                contradicting_pillars={Pillar.ESG},
            )
        )

        self.assertEqual(unflagged.overall_score, flagged.overall_score)

    def test_documented_score_without_evidence_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
            )

    def test_estimated_score_without_basis_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.ESTIMATED,
                score=75,
            )

    def test_duplicate_pillars_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ProductEvaluation(
                product=Product(
                    product_id="test-only",
                    name="SYNTHETIC TEST DATA ONLY",
                    category=ProductCategory.FOOD,
                ),
                assessments=[
                    PillarAssessment(
                        pillar=Pillar.ESG,
                        status=DataStatus.DOCUMENTED,
                        score=75,
                        evidence=[synthetic_evidence()],
                    ),
                    PillarAssessment(
                        pillar=Pillar.ESG,
                        status=DataStatus.DOCUMENTED,
                        score=70,
                        evidence=[synthetic_evidence()],
                    ),
                ],
            )


class PillarAssessmentValidationTests(unittest.TestCase):
    def test_documented_score_accepts_qualifying_evidence(self) -> None:
        assessment = PillarAssessment(
            pillar=Pillar.ESG,
            status=DataStatus.DOCUMENTED,
            score=75,
            evidence=[synthetic_evidence(SourceType.PEER_REVIEWED)],
        )

        self.assertEqual(assessment.status, DataStatus.DOCUMENTED)

    def test_documented_score_rejects_restricted_sources_only(self) -> None:
        for sources in (
            [SourceType.MANUFACTURER_CLAIM],
            [SourceType.RETAIL_LISTING],
            [SourceType.OTHER],
            [SourceType.MANUFACTURER_CLAIM, SourceType.OTHER],
        ):
            with self.subTest(sources=sources):
                with self.assertRaises(ValidationError) as context:
                    PillarAssessment(
                        pillar=Pillar.ESG,
                        status=DataStatus.DOCUMENTED,
                        score=75,
                        evidence=[synthetic_evidence(source) for source in sources],
                    )
                self.assertIn(
                    "manufacturer_claim, retail_listing, and other are insufficient.",
                    str(context.exception),
                )

    def test_documented_score_accepts_qualifying_evidence_alongside_claims(self) -> None:
        assessment = PillarAssessment(
            pillar=Pillar.ESG,
            status=DataStatus.DOCUMENTED,
            score=75,
            evidence=[
                synthetic_evidence(SourceType.MANUFACTURER_CLAIM),
                synthetic_evidence(SourceType.OFFICIAL_AUTHORITY),
            ],
        )

        self.assertEqual(len(assessment.evidence), 2)

    def test_contradicting_evidence_requires_human_review(self) -> None:
        with self.assertRaises(ValidationError):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
                evidence=[synthetic_evidence()],
                contradicting_evidence=[synthetic_evidence()],
                review_reasons=["SYNTHETIC TEST DATA ONLY: conflicting evidence."],
            )

    def test_contradicting_evidence_requires_a_review_reason(self) -> None:
        with self.assertRaises(ValidationError):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
                evidence=[synthetic_evidence()],
                contradicting_evidence=[synthetic_evidence()],
                needs_human_review=True,
            )

    def test_contradicting_evidence_with_review_is_accepted(self) -> None:
        assessment = PillarAssessment(
            pillar=Pillar.ESG,
            status=DataStatus.DOCUMENTED,
            score=75,
            evidence=[synthetic_evidence()],
            contradicting_evidence=[synthetic_evidence()],
            needs_human_review=True,
            review_reasons=["SYNTHETIC TEST DATA ONLY: conflicting evidence."],
        )

        self.assertTrue(assessment.needs_human_review)
        self.assertEqual(len(assessment.contradicting_evidence), 1)

    def test_human_review_requires_a_non_empty_reason(self) -> None:
        with self.assertRaisesRegex(
            ValidationError,
            "Review reasons must not be blank\\.",
        ):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
                evidence=[synthetic_evidence()],
                needs_human_review=True,
                review_reasons=["  "],
            )

    def test_review_reasons_without_review_flag_are_rejected(self) -> None:
        with self.assertRaisesRegex(
            ValidationError,
            "Review reasons require needs_human_review to be true\\.",
        ):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
                evidence=[synthetic_evidence()],
                review_reasons=["SYNTHETIC TEST DATA ONLY: manual verification needed."],
            )

    def test_human_review_with_reason_is_accepted(self) -> None:
        assessment = PillarAssessment(
            pillar=Pillar.ESG,
            status=DataStatus.DOCUMENTED,
            score=75,
            evidence=[synthetic_evidence()],
            needs_human_review=True,
            review_reasons=["  SYNTHETIC TEST DATA ONLY: manual verification needed.  "],
        )

        self.assertTrue(assessment.needs_human_review)
        self.assertEqual(
            assessment.review_reasons,
            ["SYNTHETIC TEST DATA ONLY: manual verification needed."],
        )

    def test_unknown_status_accepts_no_conflict_and_no_review(self) -> None:
        assessment = PillarAssessment(pillar=Pillar.ESG)

        self.assertEqual(assessment.status, DataStatus.UNKNOWN)
        self.assertFalse(assessment.needs_human_review)

    def test_unknown_status_rejects_contradicting_evidence(self) -> None:
        with self.assertRaises(ValidationError):
            PillarAssessment(
                pillar=Pillar.ESG,
                contradicting_evidence=[synthetic_evidence()],
            )

    def test_unknown_status_rejects_human_review(self) -> None:
        with self.assertRaises(ValidationError):
            PillarAssessment(
                pillar=Pillar.ESG,
                needs_human_review=True,
                review_reasons=["SYNTHETIC TEST DATA ONLY: manual verification needed."],
            )


class CostPerUseTests(unittest.TestCase):
    def test_documented_cost_per_use_uses_decimal_division(self) -> None:
        result = calculate_cost_per_use(synthetic_cost_request())

        self.assertEqual(result.cost_per_use, 2.0833)
        self.assertEqual(result.currency, "EUR")
        self.assertEqual(result.data_status, DataStatus.DOCUMENTED)

    def test_estimated_usage_is_explicit_in_the_result(self) -> None:
        result = calculate_cost_per_use(
            synthetic_cost_request(usage_status=DataStatus.ESTIMATED)
        )

        self.assertEqual(result.cost_per_use, 2.0833)
        self.assertEqual(result.data_status, DataStatus.ESTIMATED)
        self.assertIsNotNone(result.usage_estimation_basis)

    def test_unknown_usage_does_not_produce_a_cost(self) -> None:
        request = synthetic_cost_request(
            usage_units=None,
            usage_status=DataStatus.UNKNOWN,
        )

        result = calculate_cost_per_use(request)

        self.assertIsNone(result.cost_per_use)
        self.assertEqual(result.data_status, DataStatus.UNKNOWN)

    def test_zero_usage_units_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            synthetic_cost_request(usage_units=Decimal("0"))


class PricePerformanceTests(unittest.TestCase):
    def test_index_is_quality_score_divided_by_cost_per_use(self) -> None:
        quality = calculate_score(
            evaluation_with_scores({pillar: 71 for pillar in Pillar})
        )
        cost = calculate_cost_per_use(synthetic_cost_request())

        result = calculate_price_performance_index(quality, cost)

        self.assertEqual(result.value, 34.0805)
        self.assertEqual(result.status, DataStatus.DOCUMENTED)
        self.assertEqual(
            result.formula,
            "Price-performance index = Quality Score / Cost-per-Use.",
        )

    def test_estimates_propagate_to_the_price_performance_index(self) -> None:
        quality = calculate_score(
            evaluation_with_scores(
                {pillar: 80 for pillar in Pillar},
                estimated_pillars={Pillar.PERFORMANCE_LCA},
            )
        )
        cost = calculate_cost_per_use(
            synthetic_cost_request(usage_status=DataStatus.ESTIMATED)
        )

        result = calculate_price_performance_index(quality, cost)

        self.assertEqual(result.status, DataStatus.ESTIMATED)
        self.assertIsNotNone(result.value)

    def test_index_stays_unknown_when_quality_is_incomplete(self) -> None:
        quality = calculate_score(evaluation_with_scores({Pillar.ESG: 75}))
        cost = calculate_cost_per_use(synthetic_cost_request())

        result = calculate_price_performance_index(quality, cost)

        self.assertIsNone(result.value)
        self.assertEqual(result.status, DataStatus.UNKNOWN)

    def test_zero_cost_per_use_has_no_infinite_index(self) -> None:
        quality = calculate_score(
            evaluation_with_scores({pillar: 71 for pillar in Pillar})
        )
        cost = calculate_cost_per_use(
            synthetic_cost_request(price=Decimal("0"))
        )

        result = calculate_price_performance_index(quality, cost)

        self.assertIsNone(result.value)
        self.assertEqual(
            result.reason,
            "The ratio is undefined when cost per use is zero.",
        )


class ScoresApiTests(unittest.TestCase):
    def test_scores_response_includes_review_fields(self) -> None:
        evaluation = evaluation_with_scores(
            {pillar: 80 for pillar in Pillar},
            review_pillars={Pillar.ESG},
            contradicting_pillars={Pillar.ESG},
        )
        client = TestClient(app)

        response = client.post(
            "/scores",
            json=evaluation.model_dump(mode="json"),
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["needs_human_review"])
        self.assertIn(
            "esg: SYNTHETIC TEST DATA ONLY: Source contradicts score.",
            body["review_reasons"],
        )
        self.assertIn("contradicting_evidence", body["pillar_scores"]["esg"])
        self.assertTrue(body["pillar_scores"]["esg"]["needs_human_review"])
        self.assertEqual(
            body["pillar_scores"]["esg"]["review_reasons"],
            ["SYNTHETIC TEST DATA ONLY: Source contradicts score."],
        )