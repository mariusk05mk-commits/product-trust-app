"""Request and response models for rule-based rubric assessments."""

from typing import List, Optional

from pydantic import BaseModel, Field

from schemas.product import Product
from schemas.scoring import ScoreReport


class RubricAssessmentRequest(BaseModel):
    product: Product
    ingredients_text: Optional[str] = Field(default=None, max_length=5000)
    additives: List[str] = Field(default_factory=list, max_length=100)
    labels: List[str] = Field(default_factory=list, max_length=100)
    environment_score_grade: Optional[str] = Field(default=None, max_length=10)


class RubricAssessmentResponse(BaseModel):
    applicable: bool
    note: Optional[str]
    rubric_version: str
    report: ScoreReport
