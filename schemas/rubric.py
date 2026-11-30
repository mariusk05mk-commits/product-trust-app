"""Request and response models for rule-based rubric assessments."""

from decimal import Decimal
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from schemas.cost import MAX_AMOUNT
from schemas.product import Pillar, Product
from schemas.scoring import ScoreReport


class RubricAssessmentRequest(BaseModel):
    product: Product
    ingredients_text: Optional[str] = Field(default=None, max_length=5000)
    additives: List[str] = Field(default_factory=list, max_length=100)
    labels: List[str] = Field(default_factory=list, max_length=100)
    categories: List[str] = Field(default_factory=list, max_length=100)
    environment_score_grade: Optional[str] = Field(default=None, max_length=10)


class PlausibilityCheck(BaseModel):
    id: str
    status: Literal["ok", "hinweis", "warnung"]
    detail: str


class PlausibilityReport(BaseModel):
    verdict: str
    human_review_required: bool
    checks: List[PlausibilityCheck]


class PillarQuality(BaseModel):
    level: Literal["hoch", "mittel", "gering"]
    note: str


class RubricAssessmentResponse(BaseModel):
    applicable: bool
    note: Optional[str]
    rubric_version: str
    report: ScoreReport
    plausibility: Optional[PlausibilityReport] = None
    pillar_quality: Dict[Pillar, PillarQuality] = Field(default_factory=dict)


class PriceInfo(BaseModel):
    amount: float
    currency: str
    source: str
    date: Optional[str] = None
    location: Optional[str] = None


class AlternativesRequest(RubricAssessmentRequest):
    barcode: Optional[str] = Field(default=None, pattern=r"^(?:\d{8}|\d{12,14})$")
    price: Optional[Decimal] = Field(default=None, ge=0, le=MAX_AMOUNT)
    currency: str = Field(default="EUR", min_length=3, max_length=3)


class AlternativeItem(BaseModel):
    barcode: str
    name: str
    brand: Optional[str] = None
    score: Optional[float] = None
    score_status: str
    pillar_scores: Dict[str, Optional[float]] = Field(default_factory=dict)
    price: Optional[PriceInfo] = None
    more_sustainable: bool = False
    cheaper: Optional[bool] = None
    source_url: str


class AlternativesResponse(BaseModel):
    current_score: Optional[float]
    current_price: Optional[PriceInfo]
    category_used: Optional[str]
    items: List[AlternativeItem]
    notes: List[str]
