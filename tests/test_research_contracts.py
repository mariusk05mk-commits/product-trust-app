"""Tests for provider-neutral, evidence-backed agent results."""

import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from schemas.product import Evidence, SourceReference, SourceType
from schemas.research import (
    AgentResearchResult,
    ResearchDomain,
    ResearchFinding,
    ResearchStatus,
)


def _finding(domain: ResearchDomain = ResearchDomain.INGREDIENTS) -> ResearchFinding:
    source = SourceReference(
        title="Synthetic source",
        publisher="Synthetic publisher",
        url="https://example.org/source",
        source_type=SourceType.OFFICIAL_AUTHORITY,
        accessed_at=datetime.now(timezone.utc),
    )
    return ResearchFinding(
        domain=domain,
        claim="Synthetic claim",
        explanation="Synthetic explanation",
        confidence=0.8,
        evidence=[
            Evidence(
                statement="Synthetic evidence statement",
                source_excerpt="Synthetic excerpt",
                source_locator="Section 1",
                source=source,
            )
        ],
    )


class ResearchContractTests(unittest.TestCase):
    def test_findings_require_citations(self) -> None:
        with self.assertRaises(ValidationError):
            ResearchFinding(
                domain=ResearchDomain.INGREDIENTS,
                claim="Uncited claim",
                explanation="An unsupported claim must not pass.",
                evidence=[],
            )

    def test_agent_findings_must_match_their_specialist_domain(self) -> None:
        with self.assertRaises(ValidationError):
            AgentResearchResult(
                agent_id="ingredients",
                domain=ResearchDomain.INGREDIENTS,
                status=ResearchStatus.COMPLETE,
                findings=[_finding(ResearchDomain.SEALS)],
            )

    def test_no_data_result_has_no_findings(self) -> None:
        with self.assertRaises(ValidationError):
            AgentResearchResult(
                agent_id="ingredients",
                domain=ResearchDomain.INGREDIENTS,
                status=ResearchStatus.NO_DATA,
                findings=[_finding()],
            )

    def test_review_status_requires_a_reason(self) -> None:
        with self.assertRaises(ValidationError):
            AgentResearchResult(
                agent_id="ingredients",
                domain=ResearchDomain.INGREDIENTS,
                status=ResearchStatus.NEEDS_REVIEW,
                findings=[_finding()],
            )


if __name__ == "__main__":
    unittest.main()
