"""Response models for transparent product scores."""

from typing import Dict, List, Optional

from pydantic import BaseModel

from schemas.product import DataStatus, Evidence, Pillar


class PillarScore(BaseModel):
    status: DataStatus
    score: Optional[float]
    summary: Optional[str]
    evidence: List[Evidence]
    contradicting_evidence: List[Evidence]
    needs_human_review: bool
    review_reasons: List[str]
    rubric_version: Optional[str]
    scoring_rationale: Optional[str]
    estimation_basis: Optional[str]


class ScoreReport(BaseModel):
    product_id: str
    overall_score: Optional[float]
    overall_status: DataStatus
    provisional_score: Optional[float] = None
    provisional_status: DataStatus = DataStatus.UNKNOWN
    provisional_weight_coverage_percent: float = 0.0
    provisional_note: Optional[str] = None
    pillar_scores: Dict[Pillar, PillarScore]
    weights: Dict[Pillar, float]
    covered_pillars: int
    coverage_percent: float
    missing_pillars: List[Pillar]
    needs_human_review: bool
    review_reasons: List[str]
    methodology_version: str
    formula: str
