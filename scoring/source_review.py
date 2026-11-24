"""Apply source-domain review flags to a calculated score report."""

from typing import List, Tuple

from schemas.governance import SourceVerificationReport, SourceVerificationStatus
from schemas.product import ProductEvaluation, SourceReference
from schemas.scoring import PillarScore, ScoreReport
from data.sources.verification import verify_source_metadata


def apply_source_review(
    evaluation: ProductEvaluation,
    report: ScoreReport,
) -> Tuple[
    ScoreReport,
    List[Tuple[str, SourceReference, SourceVerificationReport]],
]:
    """Flag sources outside automated policy without claiming content verification."""
    pillar_scores = dict(report.pillar_scores)
    review_reasons = list(report.review_reasons)
    verification_results: List[
        Tuple[str, SourceReference, SourceVerificationReport]
    ] = []
    needs_human_review = report.needs_human_review

    for assessment in evaluation.assessments:
        pillar_score = pillar_scores[assessment.pillar]
        pillar_reasons = list(pillar_score.review_reasons)
        pillar_needs_review = pillar_score.needs_human_review
        evidence = assessment.evidence + assessment.contradicting_evidence
        for item in evidence:
            verification = verify_source_metadata(item.source)
            verification_results.append(
                (assessment.pillar.value, item.source, verification)
            )
            if verification.status == SourceVerificationStatus.REVIEW_REQUIRED:
                pillar_needs_review = True
                for reason in verification.review_reasons:
                    full_reason = (
                        f"source: {verification.source_domain}: {reason}"
                    )
                    if full_reason not in pillar_reasons:
                        pillar_reasons.append(full_reason)
                    report_reason = (
                        f"{assessment.pillar.value}: {full_reason}"
                    )
                    if report_reason not in review_reasons:
                        review_reasons.append(report_reason)

        if pillar_needs_review:
            needs_human_review = True
        pillar_scores[assessment.pillar] = PillarScore.model_validate(
            {
                **pillar_score.model_dump(),
                "needs_human_review": pillar_needs_review,
                "review_reasons": pillar_reasons,
            }
        )

    return (
        report.model_copy(
            update={
                "pillar_scores": pillar_scores,
                "needs_human_review": needs_human_review,
                "review_reasons": review_reasons,
            }
        ),
        verification_results,
    )
