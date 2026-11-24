"""Source verification and assessment review models."""

from datetime import datetime
from enum import Enum
from typing import List

from pydantic import BaseModel


class SourceVerificationStatus(str, Enum):
    METADATA_CHECKS_PASSED = "metadata_checks_passed"
    REVIEW_REQUIRED = "review_required"


class SourceCheck(BaseModel):
    name: str
    passed: bool
    detail: str


class SourceVerificationReport(BaseModel):
    source_url: str
    source_domain: str
    status: SourceVerificationStatus
    checks: List[SourceCheck]
    review_reasons: List[str]
    scope_note: str
    content_fetched: bool
    checked_at: datetime


class ReviewQueueItem(BaseModel):
    review_id: str
    product_id: str
    reasons: List[str]
    status: str
    created_at: datetime
