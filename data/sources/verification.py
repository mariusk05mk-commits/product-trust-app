"""Automated source metadata checks; linked page content is never fetched."""

import os
from datetime import datetime, timezone
from typing import Iterable, List, Optional
from urllib.parse import urlsplit

from schemas.governance import (
    SourceCheck,
    SourceVerificationReport,
    SourceVerificationStatus,
)
from schemas.product import SourceReference, SourceType

DOCUMENTABLE_SOURCE_TYPES = frozenset(
    {
        SourceType.OFFICIAL_AUTHORITY,
        SourceType.CERTIFICATION_BODY,
        SourceType.PEER_REVIEWED,
        SourceType.COMPANY_REPORT,
        SourceType.NGO_REPORT,
    }
)


def trusted_source_domains() -> frozenset[str]:
    """Read server-managed trusted domains; an empty registry approves none."""
    domains = os.environ.get("PRODUCT_TRUST_TRUSTED_SOURCE_DOMAINS", "")
    return frozenset(
        domain.strip().lower().strip(".")
        for domain in domains.split(",")
        if domain.strip()
    )


def _domain_is_trusted(domain: str, trusted_domains: Iterable[str]) -> bool:
    return any(
        domain == trusted or domain.endswith(f".{trusted}")
        for trusted in trusted_domains
    )


def verify_source_metadata(
    source: SourceReference,
    trusted_domains: Optional[Iterable[str]] = None,
) -> SourceVerificationReport:
    """Check URL transport, publisher domain policy, and evidence source type."""
    parsed_url = urlsplit(str(source.url))
    domain = (parsed_url.hostname or "").lower().rstrip(".")
    approved_domains = (
        trusted_source_domains()
        if trusted_domains is None
        else frozenset(value.lower().strip(".") for value in trusted_domains)
    )
    secure_transport = parsed_url.scheme.lower() == "https"
    approved_domain = _domain_is_trusted(domain, approved_domains)
    eligible_source_type = source.source_type in DOCUMENTABLE_SOURCE_TYPES

    checks = [
        SourceCheck(
            name="secure_transport",
            passed=secure_transport,
            detail=(
                "The source URL uses HTTPS."
                if secure_transport
                else "The source URL must use HTTPS."
            ),
        ),
        SourceCheck(
            name="trusted_url_domain",
            passed=approved_domain,
            detail=(
                "The URL domain is in the server-managed trust registry."
                if approved_domain
                else "The URL domain is not in the server-managed trust registry."
            ),
        ),
        SourceCheck(
            name="eligible_source_type",
            passed=eligible_source_type,
            detail=(
                "The source type can support a documented score."
                if eligible_source_type
                else "The source type cannot independently support a documented score."
            ),
        ),
    ]
    review_reasons = [check.detail for check in checks if not check.passed]

    return SourceVerificationReport(
        source_url=str(source.url),
        source_domain=domain,
        status=(
            SourceVerificationStatus.METADATA_CHECKS_PASSED
            if not review_reasons
            else SourceVerificationStatus.REVIEW_REQUIRED
        ),
        checks=checks,
        review_reasons=review_reasons,
        scope_note=(
            "Only URL scheme/domain and declared source type are checked. "
            "Publisher identity, page content, and the cited claim are not "
            "independently verified."
        ),
        content_fetched=False,
        checked_at=datetime.now(timezone.utc),
    )
