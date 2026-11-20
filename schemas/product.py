"""Product facts, assessment evidence, and pillar evaluations."""

from datetime import date, datetime, timezone
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, HttpUrl, model_validator


class ProductCategory(str, Enum):
    FOOD = "food"
    COSMETICS = "cosmetics"
    TEXTILES = "textiles"


class Pillar(str, Enum):
    INGREDIENTS_MATERIALS = "ingredients_materials"
    SEALS_CERTIFICATIONS = "seals_certifications"
    ESG = "esg"
    PERFORMANCE_LCA = "performance_lca"


class DataStatus(str, Enum):
    DOCUMENTED = "documented"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class SourceType(str, Enum):
    OFFICIAL_AUTHORITY = "official_authority"
    CERTIFICATION_BODY = "certification_body"
    PEER_REVIEWED = "peer_reviewed"
    COMPANY_REPORT = "company_report"
    NGO_REPORT = "ngo_report"
    MANUFACTURER_CLAIM = "manufacturer_claim"
    RETAIL_LISTING = "retail_listing"
    OTHER = "other"


class SourceReference(BaseModel):
    """Citation details that let a reviewer locate and date a source."""

    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    url: HttpUrl
    source_type: SourceType
    accessed_at: datetime
    published_at: Optional[date] = None

    @model_validator(mode="after")
    def validate_source_dates(self) -> "SourceReference":
        now = datetime.now(timezone.utc)
        if self.accessed_at.tzinfo is None or self.accessed_at.utcoffset() is None:
            raise ValueError("Accessed date must be timezone-aware.")
        if self.accessed_at > now:
            raise ValueError("Accessed date cannot be in the future.")
        if self.published_at is not None and self.published_at > now.date():
            raise ValueError("Published date cannot be in the future.")
        return self


class Evidence(BaseModel):
    """A claim used in an assessment, tied to a traceable source."""

    statement: str = Field(min_length=1)
    source: SourceReference


class Product(BaseModel):
    """Product identity supplied by a caller or a future data source."""

    product_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: ProductCategory
    brand: Optional[str] = None


class PillarAssessment(BaseModel):
    """One pillar's assessment, explicitly marked as documented or estimated."""

    pillar: Pillar
    status: DataStatus = DataStatus.UNKNOWN
    score: Optional[float] = Field(default=None, ge=0, le=100)
    summary: Optional[str] = None
    evidence: List[Evidence] = Field(default_factory=list)
    contradicting_evidence: List[Evidence] = Field(default_factory=list)
    needs_human_review: bool = False
    review_reasons: List[str] = Field(default_factory=list)
    estimation_basis: Optional[str] = None

    @model_validator(mode="after")
    def validate_score_basis(self) -> "PillarAssessment":
        if self.status == DataStatus.UNKNOWN:
            if self.contradicting_evidence:
                raise ValueError("Unknown pillar data cannot include contradicting evidence.")
            if self.needs_human_review:
                raise ValueError("Unknown pillar data cannot require human review.")
            if self.score is not None or self.estimation_basis is not None:
                raise ValueError("Unknown pillar data cannot have a score or estimation basis.")
            return self

        if self.needs_human_review and not any(
            reason.strip() for reason in self.review_reasons
        ):
            raise ValueError("Human review requires at least one non-empty reason.")

        if self.contradicting_evidence:
            if not self.needs_human_review:
                raise ValueError("Contradicting evidence requires human review.")
            if not self.review_reasons:
                raise ValueError("Contradicting evidence requires a review reason.")

        if self.score is None:
            raise ValueError("Documented and estimated pillar data must include a score.")

        if self.status == DataStatus.DOCUMENTED:
            if not self.evidence:
                raise ValueError("A documented pillar score must include source-backed evidence.")
            acceptable_sources = {
                SourceType.MANUFACTURER_CLAIM,
                SourceType.RETAIL_LISTING,
            }
            if not any(
                item.source.source_type not in acceptable_sources
                for item in self.evidence
            ):
                raise ValueError(
                    "A documented pillar score must include evidence from a source "
                    "other than a manufacturer claim or retail listing."
                )
            if self.estimation_basis is not None:
                raise ValueError("Documented pillar data cannot include an estimation basis.")
        elif not self.estimation_basis or not self.estimation_basis.strip():
            raise ValueError("An estimated pillar score must include its estimation basis.")
        return self


class ProductEvaluation(BaseModel):
    """Product metadata and the assessments submitted for scoring."""

    product: Product
    assessments: List[PillarAssessment] = Field(default_factory=list)

    @model_validator(mode="after")
    def pillars_must_be_unique(self) -> "ProductEvaluation":
        pillars = [assessment.pillar for assessment in self.assessments]
        if len(pillars) != len(set(pillars)):
            raise ValueError("Each assessment pillar may appear only once.")
        return self