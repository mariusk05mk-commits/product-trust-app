"""Deterministic score and price-performance calculations."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List

from schemas.cost import CostPerUseResult
from schemas.product import DataStatus, Pillar, ProductEvaluation
from schemas.scoring import PillarScore, PricePerformanceIndex, ScoreReport

METHODOLOGY_VERSION = "2.0"
PILLAR_WEIGHTS = {
    Pillar.INGREDIENTS_MATERIALS: Decimal("0.35"),
    Pillar.SEALS_CERTIFICATIONS: Decimal("0.25"),
    Pillar.ESG: Decimal("0.20"),
    Pillar.PERFORMANCE_LCA: Decimal("0.20"),
}
FORMULA = (
    "Quality Score = ingredients/materials * 0.35 + seals * 0.25 "
    "+ ESG * 0.20 + performance/LCA * 0.20; rounded to 2 decimals."
)
INDEX_FORMULA = "Price-performance index = Quality Score / Cost-per-Use."


def calculate_score(evaluation: ProductEvaluation) -> ScoreReport:
    """Calculate the weighted score; unknown pillars remain unknown."""
    assessments = {assessment.pillar: assessment for assessment in evaluation.assessments}
    pillar_scores: Dict[Pillar, PillarScore] = {}
    missing_pillars: List[Pillar] = []
    scored_values: Dict[Pillar, Decimal] = {}
    needs_human_review = False
    review_reasons: List[str] = []

    for pillar in Pillar:
        assessment = assessments.get(pillar)
        if assessment is None:
            missing_pillars.append(pillar)
            pillar_scores[pillar] = PillarScore(
                status=DataStatus.UNKNOWN,
                score=None,
                summary=None,
                evidence=[],
                contradicting_evidence=[],
                needs_human_review=False,
                review_reasons=[],
                estimation_basis=None,
            )
            continue

        if assessment.status == DataStatus.UNKNOWN:
            missing_pillars.append(pillar)
        else:
            scored_values[pillar] = Decimal(str(assessment.score))

        if assessment.needs_human_review:
            needs_human_review = True
        review_reasons.extend(
            f"{pillar.value}: {reason}" for reason in assessment.review_reasons
        )
        if assessment.status == DataStatus.ESTIMATED:
            needs_human_review = True
            review_reasons.append(f"{pillar.value}: score is an estimate")

        pillar_scores[pillar] = PillarScore(
            status=assessment.status,
            score=assessment.score,
            summary=assessment.summary,
            evidence=assessment.evidence,
            contradicting_evidence=assessment.contradicting_evidence,
            needs_human_review=assessment.needs_human_review,
            review_reasons=assessment.review_reasons,
            estimation_basis=assessment.estimation_basis,
        )

    covered_pillars = len(scored_values)
    overall_score = None
    overall_status = DataStatus.UNKNOWN
    if not missing_pillars:
        weighted_score = sum(
            scored_values[pillar] * PILLAR_WEIGHTS[pillar] for pillar in Pillar
        )
        overall_score = float(weighted_score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        overall_status = (
            DataStatus.ESTIMATED
            if any(score.status == DataStatus.ESTIMATED for score in pillar_scores.values())
            else DataStatus.DOCUMENTED
        )

    return ScoreReport(
        product_id=evaluation.product.product_id,
        overall_score=overall_score,
        overall_status=overall_status,
        pillar_scores=pillar_scores,
        weights={pillar: float(weight) for pillar, weight in PILLAR_WEIGHTS.items()},
        covered_pillars=covered_pillars,
        coverage_percent=round(covered_pillars / len(Pillar) * 100, 2),
        missing_pillars=missing_pillars,
        needs_human_review=needs_human_review,
        review_reasons=review_reasons,
        methodology_version=METHODOLOGY_VERSION,
        formula=FORMULA,
    )


def calculate_price_performance_index(
    quality: ScoreReport,
    cost: CostPerUseResult,
) -> PricePerformanceIndex:
    """Return a raw quality-points-per-currency-unit-per-use ratio."""
    data_status = (
        DataStatus.UNKNOWN
        if (
            quality.overall_score is None
            or quality.overall_status == DataStatus.UNKNOWN
            or cost.cost_per_use is None
            or cost.data_status == DataStatus.UNKNOWN
        )
        else (
            DataStatus.ESTIMATED
            if quality.overall_status == DataStatus.ESTIMATED
            or cost.data_status == DataStatus.ESTIMATED
            else DataStatus.DOCUMENTED
        )
    )
    if data_status == DataStatus.UNKNOWN:
        return PricePerformanceIndex(
            value=None,
            status=DataStatus.UNKNOWN,
            formula=INDEX_FORMULA,
            units="quality points * uses / currency unit",
            reason="A complete quality score and known cost per use are required.",
        )

    cost_per_use = Decimal(str(cost.cost_per_use))
    if cost_per_use == 0:
        return PricePerformanceIndex(
            value=None,
            status=data_status,
            formula=INDEX_FORMULA,
            units="quality points * uses / currency unit",
            reason="The ratio is undefined when cost per use is zero.",
        )

    index = (Decimal(str(quality.overall_score)) / cost_per_use).quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP,
    )
    return PricePerformanceIndex(
        value=float(index),
        status=data_status,
        formula=INDEX_FORMULA,
        units="quality points * uses / currency unit",
        reason=None,
    )