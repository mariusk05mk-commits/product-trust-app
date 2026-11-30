"""Deterministic score and comparison calculations."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List

from schemas.product import DataStatus, Pillar, ProductEvaluation
from schemas.scoring import PillarScore, ScoreReport

METHODOLOGY_VERSION = "3.1"
MIN_PILLARS_FOR_PROVISIONAL = 2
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
                rubric_version=None,
                scoring_rationale=None,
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
            rubric_version=assessment.rubric_version,
            scoring_rationale=assessment.scoring_rationale,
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

    provisional_score = None
    provisional_status = DataStatus.UNKNOWN
    provisional_weight_coverage = Decimal("0")
    provisional_note = None
    if overall_score is None and len(scored_values) >= MIN_PILLARS_FOR_PROVISIONAL:
        provisional_weight_coverage = sum(PILLAR_WEIGHTS[pillar] for pillar in scored_values)
        provisional_value = sum(
            scored_values[pillar] * PILLAR_WEIGHTS[pillar] for pillar in scored_values
        ) / provisional_weight_coverage
        provisional_score = float(
            provisional_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
        provisional_status = (
            DataStatus.ESTIMATED
            if any(
                pillar_scores[pillar].status == DataStatus.ESTIMATED
                for pillar in scored_values
            )
            else DataStatus.DOCUMENTED
        )
        provisional_note = (
            f"Vorläufig: nur {len(scored_values)} von {len(Pillar)} Säulen bewertet "
            f"(Gewichtsabdeckung {int(provisional_weight_coverage * 100)} %). "
            "Gewichte der bewerteten Säulen wurden auf 100 % hochgerechnet; "
            "der Wert ist kein Gesamtwert und nicht mit vollständigen Bewertungen vergleichbar."
        )

    return ScoreReport(
        product_id=evaluation.product.product_id,
        overall_score=overall_score,
        overall_status=overall_status,
        provisional_score=provisional_score,
        provisional_status=provisional_status,
        provisional_weight_coverage_percent=float(provisional_weight_coverage * 100),
        provisional_note=provisional_note,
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