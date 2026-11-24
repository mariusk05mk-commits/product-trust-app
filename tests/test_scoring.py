"""Synthetic-only tests for scoring, cost-per-use, and comparison."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
import tempfile
import unittest
from typing import Dict, Optional, Set
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from data.sources.verification import verify_source_metadata
from main import app
from schemas.comparison import ComparisonItem, ComparisonRequest
from schemas.cost import CostPerUseRequest
from schemas.governance import SourceVerificationStatus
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
from scoring.comparison import compare_products
from scoring.cost_per_use import calculate_cost_per_use


def synthetic_evidence(
    source_type: SourceType = SourceType.OFFICIAL_AUTHORITY,
    url: str = "https://example.org/test-source",
) -> Evidence:
    return Evidence(
        statement="SYNTHETIC TEST DATA ONLY: evidence fixture.",
        source_excerpt="SYNTHETIC TEST DATA ONLY: source excerpt.",
        source_locator="SYNTHETIC TEST DATA ONLY: section 1.",
        source=SourceReference(
            title="SYNTHETIC TEST SOURCE",
            publisher="SYNTHETIC TEST DATA ONLY",
            url=url,
            source_type=source_type,
            accessed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
    )


class ComparisonGroupTests(unittest.TestCase):
    def product(self, comparison_group: str) -> Product:
        return Product(
            product_id="test-only",
            name="SYNTHETIC TEST DATA ONLY",
            category=ProductCategory.COSMETICS,
            comparison_group=comparison_group,
        )

    def test_invalid_or_empty_comparison_group_is_rejected(self) -> None:
        for comparison_group in ("", "  ", "shampoo/category"):
            with self.subTest(comparison_group=comparison_group):
                with self.assertRaises(ValidationError):
                    self.product(comparison_group)

    def test_comparison_group_is_normalized(self) -> None:
        product = self.product("  Shampoo ")

        self.assertEqual(product.comparison_group, "shampoo")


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


class EvidenceTraceabilityTests(unittest.TestCase):
    def test_source_locator_is_required(self) -> None:
        values = synthetic_evidence().model_dump()
        del values["source_locator"]

        with self.assertRaises(ValidationError):
            Evidence(**values)

    def test_source_excerpt_and_locator_cannot_be_blank(self) -> None:
        evidence = synthetic_evidence()

        for field in ("source_excerpt", "source_locator"):
            with self.subTest(field=field):
                values = evidence.model_dump()
                values[field] = "   "
                with self.assertRaises(ValidationError):
                    Evidence(**values)


class SourceVerificationTests(unittest.TestCase):
    def test_trusted_https_source_passes_metadata_checks_only(self) -> None:
        report = verify_source_metadata(
            synthetic_evidence().source,
            trusted_domains={"example.org"},
        )

        self.assertEqual(
            report.status,
            SourceVerificationStatus.METADATA_CHECKS_PASSED,
        )
        self.assertFalse(report.content_fetched)
        self.assertIn("not independently verified", report.scope_note)

    def test_unknown_domain_requires_review(self) -> None:
        report = verify_source_metadata(
            synthetic_evidence().source,
            trusted_domains=set(),
        )

        self.assertEqual(report.status, SourceVerificationStatus.REVIEW_REQUIRED)
        self.assertTrue(
            any(
                "not in the server-managed trust registry" in reason
                for reason in report.review_reasons
            )
        )

    def test_ineligible_source_type_requires_review(self) -> None:
        report = verify_source_metadata(
            synthetic_evidence(SourceType.MANUFACTURER_CLAIM).source,
            trusted_domains={"example.org"},
        )

        self.assertEqual(report.status, SourceVerificationStatus.REVIEW_REQUIRED)
        self.assertTrue(
            any(
                "cannot independently support" in reason
                for reason in report.review_reasons
            )
        )


def evaluation_with_scores(
    scores: Dict[Pillar, float],
    estimated_pillars: Optional[Set[Pillar]] = None,
    review_pillars: Optional[Set[Pillar]] = None,
    contradicting_pillars: Optional[Set[Pillar]] = None,
    product_id: str = "test-only",
    comparison_group: str = "test-group",
) -> ProductEvaluation:
    estimated_pillars = estimated_pillars or set()
    review_pillars = review_pillars or set()
    contradicting_pillars = contradicting_pillars or set()
    return ProductEvaluation(
        product=Product(
            product_id=product_id,
            name="SYNTHETIC TEST DATA ONLY",
            category=ProductCategory.FOOD,
            comparison_group=comparison_group,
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
                scoring_rationale=(
                    None
                    if pillar in estimated_pillars
                    else "SYNTHETIC TEST DATA ONLY: rubric rationale."
                ),
                rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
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
    usage_unit_label: str = "portion",
    currency: str = "EUR",
) -> CostPerUseRequest:
    return CostPerUseRequest(
        purchase_price=price,
        currency=currency,
        usage_unit_label=usage_unit_label,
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
                    comparison_group="test-group",
                ),
                assessments=[
                    PillarAssessment(
                        pillar=Pillar.ESG,
                        status=DataStatus.DOCUMENTED,
                        score=75,
                        evidence=[synthetic_evidence()],
                        scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
                    ),
                    PillarAssessment(
                        pillar=Pillar.ESG,
                        status=DataStatus.DOCUMENTED,
                        score=70,
                        evidence=[synthetic_evidence()],
                        scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
            rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
        )

        self.assertEqual(assessment.status, DataStatus.DOCUMENTED)

    def test_documented_score_requires_a_rationale(self) -> None:
        with self.assertRaisesRegex(
            ValidationError,
            "A documented pillar score must include its scoring rationale\\.",
        ):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
                evidence=[synthetic_evidence()],
                rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            )

    def test_documented_score_rationale_is_trimmed(self) -> None:
        assessment = PillarAssessment(
            pillar=Pillar.ESG,
            status=DataStatus.DOCUMENTED,
            score=75,
            evidence=[synthetic_evidence()],
            rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            scoring_rationale="  SYNTHETIC TEST DATA ONLY: rubric rationale.  ",
        )

        self.assertEqual(
            assessment.scoring_rationale,
            "SYNTHETIC TEST DATA ONLY: rubric rationale.",
        )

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
                        rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
                        scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
            rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
                rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
                scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
                rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
                scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
            rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
                rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
                scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
            rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
                rubric_version="SYNTHETIC_TEST_RUBRIC_V1",
            )

    def test_scored_assessment_requires_a_rubric_version(self) -> None:
        with self.assertRaisesRegex(
            ValidationError,
            "must include a rubric version\\.",
        ):
            PillarAssessment(
                pillar=Pillar.ESG,
                status=DataStatus.DOCUMENTED,
                score=75,
                evidence=[synthetic_evidence()],
                scoring_rationale="SYNTHETIC TEST DATA ONLY: rubric rationale.",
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
        self.assertEqual(result.usage_unit_label, "portion")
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

    def test_empty_usage_unit_label_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            synthetic_cost_request(usage_unit_label="   ")


def comparison_item(
    product_id: str,
    quality_score: Optional[float],
    price: Optional[Decimal],
    usage_units: Optional[Decimal] = Decimal("10"),
    usage_status: DataStatus = DataStatus.DOCUMENTED,
    comparison_group: str = "test-group",
    currency: str = "EUR",
    usage_unit_label: str = "portion",
) -> ComparisonItem:
    if quality_score is None:
        evaluation = evaluation_with_scores(
            {Pillar.ESG: 75},
            product_id=product_id,
            comparison_group=comparison_group,
        )
    else:
        evaluation = evaluation_with_scores(
            {pillar: quality_score for pillar in Pillar},
            product_id=product_id,
            comparison_group=comparison_group,
        )
    if usage_status == DataStatus.UNKNOWN:
        cost = CostPerUseRequest(
            currency=currency,
            usage_unit_label=usage_unit_label,
        )
    else:
        cost = synthetic_cost_request(
            price=price if price is not None else Decimal("10"),
            usage_units=usage_units,
            usage_status=usage_status,
            usage_unit_label=usage_unit_label,
            currency=currency,
        )
    return ComparisonItem(evaluation=evaluation, cost=cost)


class ComparisonTests(unittest.TestCase):
    def setUp(self) -> None:
        self._database_directory = tempfile.TemporaryDirectory()
        self._environment = patch.dict(
            os.environ,
            {
                "PRODUCT_TRUST_DATABASE": os.path.join(
                    self._database_directory.name,
                    "test.sqlite3",
                ),
                "PRODUCT_TRUST_TRUSTED_SOURCE_DOMAINS": "example.org",
            },
        )
        self._environment.start()

    def tearDown(self) -> None:
        self._environment.stop()
        self._database_directory.cleanup()

    def test_median_benchmark_normalizes_index_and_ranks(self) -> None:
        request = ComparisonRequest(
            items=[
                comparison_item("P1", 80, Decimal("30")),
                comparison_item("P2", 60, Decimal("10")),
                comparison_item("P3", 40, Decimal("20")),
            ]
        )

        report = compare_products(request)
        items = {item.product_id: item for item in report.items}

        self.assertEqual(report.benchmark_cost_per_use, 2.0)
        self.assertEqual(report.benchmark_product_count, 3)
        self.assertEqual(items["P1"].index_value, 62.7242)
        self.assertEqual(items["P2"].index_value, 90.943)
        self.assertEqual(items["P3"].index_value, 40.0)
        self.assertEqual(items["P1"].rank, 2)
        self.assertEqual(items["P2"].rank, 1)
        self.assertEqual(items["P3"].rank, 3)
        self.assertEqual(
            report.benchmark_method,
            "median of cost per use of the compared products",
        )

    def test_quality_floor_excludes_29_but_includes_30(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("Q29", 29, Decimal("10")),
                    comparison_item("Q30", 30, Decimal("10")),
                    comparison_item("Q60", 60, Decimal("10")),
                ]
            )
        )
        items = {item.product_id: item for item in report.items}

        self.assertIsNone(items["Q29"].index_value)
        self.assertTrue(items["Q29"].below_quality_floor)
        self.assertEqual(
            items["Q29"].reason,
            "Quality score is below the minimum of 30; no index is reported.",
        )
        self.assertIsNotNone(items["Q30"].index_value)
        self.assertFalse(items["Q30"].below_quality_floor)

    def test_incomplete_quality_has_no_index(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("incomplete", None, Decimal("10")),
                    comparison_item("complete", 60, Decimal("20")),
                ]
            )
        )
        incomplete = next(
            item for item in report.items if item.product_id == "incomplete"
        )

        self.assertIsNone(incomplete.index_value)
        self.assertEqual(incomplete.quality_status, DataStatus.UNKNOWN)
        self.assertEqual(
            incomplete.reason,
            "A complete quality score is required.",
        )

    def test_even_number_of_products_uses_middle_value_mean(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("P1", 60, Decimal("10")),
                    comparison_item("P2", 60, Decimal("20")),
                    comparison_item("P3", 60, Decimal("30")),
                    comparison_item("P4", 60, Decimal("40")),
                ]
            )
        )

        self.assertEqual(report.benchmark_cost_per_use, 2.5)

    def test_comparison_group_currency_and_usage_unit_must_match(self) -> None:
        valid = comparison_item("P1", 50, Decimal("10"))
        for different_item in (
            comparison_item(
                "P2", 50, Decimal("10"), comparison_group="other-group"
            ),
            comparison_item("P2", 50, Decimal("10"), currency="USD"),
            comparison_item("P2", 50, Decimal("10"), usage_unit_label="wash"),
        ):
            with self.subTest(different_item=different_item):
                with self.assertRaises(ValidationError):
                    ComparisonRequest(items=[valid, different_item])

    def test_comparison_requires_two_items_and_unique_product_ids(self) -> None:
        item = comparison_item("P1", 50, Decimal("10"))
        with self.assertRaises(ValidationError):
            ComparisonRequest(items=[item])
        with self.assertRaises(ValidationError):
            ComparisonRequest(
                items=[
                    item,
                    comparison_item("P1", 60, Decimal("20")),
                ]
            )

    def test_small_benchmark_is_marked_as_indicative(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item(f"P{index}", 50, Decimal("10"))
                    for index in range(1, 5)
                ]
            )
        )

        self.assertEqual(report.benchmark_product_count, 4)
        self.assertEqual(
            report.benchmark_warning,
            "Benchmark is based on fewer than 5 products; treat the comparison as indicative.",
        )

    def test_estimated_cost_and_benchmark_require_human_review(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item(
                        "estimated",
                        60,
                        Decimal("20"),
                        usage_status=DataStatus.ESTIMATED,
                    ),
                    comparison_item("documented", 80, Decimal("10")),
                ]
            )
        )
        estimated = next(item for item in report.items if item.product_id == "estimated")
        documented = next(item for item in report.items if item.product_id == "documented")

        self.assertEqual(estimated.index_status, DataStatus.ESTIMATED)
        self.assertTrue(estimated.needs_human_review)
        self.assertIn(
            "cost_per_use: value is an estimate",
            estimated.review_reasons,
        )
        self.assertIn(
            "benchmark: depends on an estimated cost per use",
            estimated.review_reasons,
        )
        self.assertTrue(documented.needs_human_review)
        self.assertIn(
            "benchmark: depends on an estimated cost per use",
            documented.review_reasons,
        )
        self.assertNotIn(
            "cost_per_use: value is an estimate",
            documented.review_reasons,
        )
        self.assertEqual(documented.index_status, DataStatus.ESTIMATED)
        self.assertEqual(report.benchmark_status, DataStatus.ESTIMATED)
        self.assertLess(documented.rank, estimated.rank)

    def test_documented_costs_do_not_require_human_review(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("P1", 80, Decimal("10")),
                    comparison_item("P2", 60, Decimal("20")),
                ]
            )
        )

        self.assertEqual(report.benchmark_status, DataStatus.DOCUMENTED)
        self.assertTrue(
            all(item.index_status == DataStatus.DOCUMENTED for item in report.items)
        )
        self.assertTrue(all(not item.needs_human_review for item in report.items))

    def test_zero_and_unknown_costs_do_not_produce_indexes(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("P1", 80, Decimal("10")),
                    comparison_item("P2", 60, Decimal("20")),
                    comparison_item("zero", 50, Decimal("0")),
                    comparison_item(
                        "unknown",
                        40,
                        None,
                        usage_units=None,
                        usage_status=DataStatus.UNKNOWN,
                    ),
                ]
            )
        )
        items = {item.product_id: item for item in report.items}

        self.assertEqual(report.benchmark_product_count, 2)
        self.assertIsNone(items["zero"].index_value)
        self.assertEqual(
            items["zero"].reason,
            "The ratio is undefined when cost per use is zero.",
        )
        self.assertIsNone(items["unknown"].index_value)
        self.assertEqual(
            items["unknown"].reason,
            "A known cost per use is required.",
        )

    def test_insufficient_benchmark_suppresses_index(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("positive", 80, Decimal("10")),
                    comparison_item("zero", 60, Decimal("0")),
                ]
            )
        )
        positive = next(item for item in report.items if item.product_id == "positive")

        self.assertIsNone(report.benchmark_cost_per_use)
        self.assertIsNone(positive.index_value)
        self.assertEqual(
            positive.reason,
            "A benchmark needs at least 2 products with known cost per use.",
        )
        self.assertEqual(
            report.items[1].reason,
            "The ratio is undefined when cost per use is zero.",
        )

    def test_five_products_remove_benchmark_warning(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item(f"P{index}", 50, Decimal("10"))
                    for index in range(1, 6)
                ]
            )
        )

        self.assertIsNone(report.benchmark_warning)

    def test_equal_index_values_share_competition_rank(self) -> None:
        report = compare_products(
            ComparisonRequest(
                items=[
                    comparison_item("P1", 80, Decimal("10")),
                    comparison_item("P2", 80, Decimal("10")),
                    comparison_item("P3", 40, Decimal("10")),
                ]
            )
        )
        ranks = {item.product_id: item.rank for item in report.items}

        self.assertEqual(ranks, {"P1": 1, "P2": 1, "P3": 3})

    def test_comparisons_api_returns_benchmark_and_ranks(self) -> None:
        request = ComparisonRequest(
            items=[
                comparison_item("P1", 80, Decimal("30")),
                comparison_item("P2", 60, Decimal("10")),
                comparison_item("P3", 40, Decimal("20")),
            ]
        )

        response = TestClient(app).post(
            "/comparisons",
            json=request.model_dump(mode="json"),
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["benchmark_cost_per_use"], 2.0)
        self.assertEqual(
            {item["product_id"]: item["rank"] for item in body["items"]},
            {"P1": 2, "P2": 1, "P3": 3},
        )


class ScoresApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._database_directory = tempfile.TemporaryDirectory()
        self._environment = patch.dict(
            os.environ,
            {
                "PRODUCT_TRUST_DATABASE": os.path.join(
                    self._database_directory.name,
                    "test.sqlite3",
                ),
                "PRODUCT_TRUST_TRUSTED_SOURCE_DOMAINS": "example.org",
            },
        )
        self._environment.start()

    def tearDown(self) -> None:
        self._environment.stop()
        self._database_directory.cleanup()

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
        self.assertEqual(
            body["pillar_scores"]["esg"]["rubric_version"],
            "SYNTHETIC_TEST_RUBRIC_V1",
        )
        self.assertIn(
            "SYNTHETIC TEST DATA ONLY: rubric rationale.",
            body["pillar_scores"]["esg"]["scoring_rationale"],
        )
        queue_response = client.get("/review-queue")
        self.assertEqual(queue_response.status_code, 200)
        self.assertEqual(len(queue_response.json()), 1)
        self.assertEqual(queue_response.json()[0]["product_id"], "test-only")

    def test_source_verification_endpoint_reports_its_limited_scope(self) -> None:
        response = TestClient(app).post(
            "/sources/verify",
            json=synthetic_evidence().source.model_dump(mode="json"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["status"],
            SourceVerificationStatus.METADATA_CHECKS_PASSED.value,
        )
        self.assertFalse(response.json()["content_fetched"])

    def test_untrusted_domain_marks_score_for_review(self) -> None:
        evaluation = evaluation_with_scores(
            {pillar: 80 for pillar in Pillar},
        )
        client = TestClient(app)
        with patch.dict(os.environ, {"PRODUCT_TRUST_TRUSTED_SOURCE_DOMAINS": ""}):
            response = client.post(
                "/scores",
                json=evaluation.model_dump(mode="json"),
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["needs_human_review"])
        self.assertTrue(
            any(
                "url domain is not in the server-managed trust registry"
                in reason.lower()
                for reason in body["review_reasons"]
            )
        )