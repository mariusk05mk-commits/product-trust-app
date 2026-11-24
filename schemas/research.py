"""Provider-independent contracts for specialist product research."""

from enum import Enum
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, HttpUrl, model_validator

from schemas.product import Evidence, Product, ProductCategory


class ResearchDomain(str, Enum):
    INGREDIENTS = "ingredients"
    HEALTH = "health"
    SEALS = "seals"
    SUSTAINABILITY_ESG = "sustainability_esg"
    ORIGIN_REGIONALITY = "origin_regionality"
    PERFORMANCE_LIFECYCLE = "performance_lifecycle"


class ResearchStatus(str, Enum):
    COMPLETE = "complete"
    NO_DATA = "no_data"
    NEEDS_REVIEW = "needs_review"
    NOT_CONFIGURED = "not_configured"
    NOT_APPLICABLE = "not_applicable"
    FAILED = "failed"


class ResearchFinding(BaseModel):
    domain: ResearchDomain
    claim: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    evidence: List[Evidence] = Field(min_length=1)
    caveats: List[str] = Field(default_factory=list)


class AgentResearchResult(BaseModel):
    agent_id: str = Field(min_length=1)
    domain: ResearchDomain
    status: ResearchStatus
    findings: List[ResearchFinding] = Field(default_factory=list)
    analysis_summary: Optional[str] = None
    analysis_provider: Optional[str] = None
    sources_considered: List[str] = Field(default_factory=list)
    planned_sources: List[str] = Field(default_factory=list)
    review_reasons: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def findings_match_domain(self) -> "AgentResearchResult":
        if any(finding.domain != self.domain for finding in self.findings):
            raise ValueError("An agent result may only contain findings for its domain.")
        if self.status == ResearchStatus.COMPLETE and not self.findings:
            raise ValueError("A complete result must contain at least one finding.")
        if self.status == ResearchStatus.NO_DATA and self.findings:
            raise ValueError("A no-data result cannot include findings.")
        if self.status == ResearchStatus.NEEDS_REVIEW and not self.review_reasons:
            raise ValueError("A result requiring review must include a reason.")
        return self


class ResearchSourceStatus(str, Enum):
    CONNECTED = "connected"
    CREDENTIALS_CONFIGURED = "credentials_configured"
    OPTIONAL_CREDENTIALS = "optional_credentials"
    PORTAL_ONLY = "portal_only"
    SEARCH_PROVIDER_REQUIRED = "search_provider_required"


class ResearchSourceInfo(BaseModel):
    source_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    url: Optional[HttpUrl] = None
    domains: List[ResearchDomain] = Field(min_length=1)
    status: ResearchSourceStatus
    access_method: str = Field(min_length=1)
    search_query_template: Optional[str] = None
    limitation: str = Field(min_length=1)


class ProductResearchRequest(BaseModel):
    product: Product


class ProductResearchReport(BaseModel):
    product_id: str
    product_name: str
    generated_at: datetime
    agents: List[AgentResearchResult]
    score_generated: bool = False
    score_note: str
    cache_hit: bool = False
    cached_at: Optional[datetime] = None
    cache_expires_at: Optional[datetime] = None
