"""Response models for transparent product scores."""

from typing import Dict, List, Optional

from pydantic import BaseModel

from schemas.cost import CostPerUseRequest, CostPerUseResult
from schemas.product import DataStatus, Evidence, Pillar, ProductEvaluation


class PillarScore(BaseModel):
    status: DataStatus
    score: Optional[float]
    summary: Optional[str]
    evidence: List[Evidence]
    contradicting_evidence: List[Evidence]
    needs_human_review: bool
    review_reasons: List[str]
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


class PricePerformanceIndex(BaseModel):
    value: Optional[float]
    status: DataStatus
    formula: str
    units: str
    reason: Optional[str]


class PricePerformanceRequest(BaseModel):
    evaluation: ProductEvaluation
    cost: CostPerUseRequest


class PricePerformanceReport(BaseModel):
    quality: ScoreReport
    cost_per_use: CostPerUseResult
    price_performance_index: PricePerformanceIndex
