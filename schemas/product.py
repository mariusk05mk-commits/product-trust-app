"""Product facts, assessment evidence, and pillar evaluations."""

from datetime import date, datetime, timezone
from enum import Enum
import re
from typing import List, Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator


class ProductCategory(str, Enum):
    FOOD = "food"
    COSMETICS = "cosmetics"
    TEXTILES = "textiles"
    OTHER = "other"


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
    source_excerpt: str = Field(min_length=1)
    source_locator: str = Field(min_length=1)
    source: SourceReference

    @field_validator("statement", "source_excerpt", "source_locator")
    @classmethod
    def evidence_text_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Evidence text and source locator must not be blank.")
        return normalized


class Product(BaseModel):
    """Product identity supplied by a caller or a future data source."""

    product_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    category: ProductCategory
    comparison_group: str = Field(max_length=100)
    brand: Optional[str] = Field(default=None, max_length=200)

    @field_validator("comparison_group")
    @classmethod
    def normalize_comparison_group(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9_-]+", normalized):
            raise ValueError(
                "Comparison group must use lowercase letters, digits, - or _."
            )
        return normalized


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
    rubric_version: Optional[str] = None
    scoring_rationale: Optional[str] = None
    estimation_basis: Optional[str] = None

    @model_validator(mode="after")
    def validate_score_basis(self) -> "PillarAssessment":
        if any(not reason.strip() for reason in self.review_reasons):
            raise ValueError("Review reasons must not be blank.")
        if self.review_reasons and not self.needs_human_review:
            raise ValueError("Review reasons require needs_human_review to be true.")
        self.review_reasons = [reason.strip() for reason in self.review_reasons]

        if self.status == DataStatus.UNKNOWN:
            if self.contradicting_evidence:
                raise ValueError("Unknown pillar data cannot include contradicting evidence.")
            if self.needs_human_review:
                raise ValueError("Unknown pillar data cannot require human review.")
            if (
                self.score is not None
                or self.estimation_basis is not None
                or self.rubric_version is not None
                or self.scoring_rationale is not None
            ):
                raise ValueError(
                    "Unknown pillar data cannot have score or assessment metadata."
                )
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
        if not self.rubric_version or not self.rubric_version.strip():
            raise ValueError(
                "Documented and estimated pillar data must include a rubric version."
            )
        self.rubric_version = self.rubric_version.strip()

        if self.status == DataStatus.DOCUMENTED:
            if not self.scoring_rationale or not self.scoring_rationale.strip():
                raise ValueError(
                    "A documented pillar score must include its scoring rationale."
                )
            self.scoring_rationale = self.scoring_rationale.strip()
            if not self.evidence:
                raise ValueError("A documented pillar score must include source-backed evidence.")
            acceptable_sources = {
                SourceType.OFFICIAL_AUTHORITY,
                SourceType.CERTIFICATION_BODY,
                SourceType.PEER_REVIEWED,
                SourceType.COMPANY_REPORT,
                SourceType.NGO_REPORT,
            }
            if not any(
                item.source.source_type in acceptable_sources
                for item in self.evidence
            ):
                raise ValueError(
                    "A documented pillar score must include evidence of type "
                    "official_authority, certification_body, peer_reviewed, "
                    "company_report, or ngo_report; manufacturer_claim, "
                    "retail_listing, and other are insufficient."
                )
            if self.estimation_basis is not None:
                raise ValueError("Documented pillar data cannot include an estimation basis.")
        else:
            if not self.estimation_basis or not self.estimation_basis.strip():
                raise ValueError(
                    "An estimated pillar score must include its estimation basis."
                )
            self.estimation_basis = self.estimation_basis.strip()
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