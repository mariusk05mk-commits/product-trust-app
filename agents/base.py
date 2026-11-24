"""Provider-neutral interface implemented by specialist research agents."""

from typing import Protocol

from schemas.product import Product
from schemas.research import AgentResearchResult, ResearchDomain


class ResearchAgent(Protocol):
    agent_id: str
    domain: ResearchDomain

    async def research(self, product: Product) -> AgentResearchResult:
        """Return source-backed findings, or an explicit no-data status."""
