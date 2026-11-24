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
    pillar_scores: Dict[Pillar, PillarScore]
    weights: Dict[Pillar, float]
    covered_pillars: int
    coverage_percent: float
    missing_pillars: List[Pillar]
    needs_human_review: bool
    review_reasons: List[str]
    methodology_version: str
    formula: str
