"""Runs the registered specialist agents and combines their research results."""

import asyncio
from datetime import datetime, timezone
from typing import List, Optional

import httpx

from agents.base import ResearchAgent
from agents.esg import EsgResearchAgent
from agents.health import HealthResearchAgent
from agents.ingredients import IngredientsResearchAgent
from agents.origin import OriginResearchAgent
from agents.performance import PerformanceResearchAgent
from agents.seals import SealsResearchAgent
from agents.summarizer import summarize_research
from data.sources.web_search import TavilySearchProvider, WebSearchProvider
from schemas.product import Product
from schemas.research import AgentResearchResult, ProductResearchReport

SCORE_NOTE = (
    "Die Recherche liefert belegte Fakten und offene Prüfungen, aber noch keinen "
    "automatischen Zahlenscore. Dafür fehlt eine fachlich freigegebene, "
    "säulenspezifische Bewertungsrubrik."
)


def build_research_agents(
    client: Optional[httpx.AsyncClient] = None,
    search_provider: Optional[WebSearchProvider] = None,
) -> List[ResearchAgent]:
    """Create agents with one shared web-search provider."""
    provider = (
        search_provider
        if search_provider is not None
        else TavilySearchProvider()
    )
    return [
        IngredientsResearchAgent(provider),
        HealthResearchAgent(provider),
        SealsResearchAgent(provider),
        EsgResearchAgent(provider),
        OriginResearchAgent(client=client, search_provider=provider),
        PerformanceResearchAgent(provider),
    ]


async def run_product_research(
    product: Product,
    client: Optional[httpx.AsyncClient] = None,
    search_provider: Optional[WebSearchProvider] = None,
) -> ProductResearchReport:
    """Run all domain agents without letting one unavailable source hide others."""
    agents = build_research_agents(
        client=client,
        search_provider=search_provider,
    )
    results: List[AgentResearchResult] = await asyncio.gather(
        *(agent.research(product) for agent in agents)
    )
    report = ProductResearchReport(
        product_id=product.product_id,
        product_name=product.name,
        generated_at=datetime.now(timezone.utc),
        agents=results,
        score_generated=False,
        score_note=SCORE_NOTE,
    )
    return await summarize_research(product, report)
