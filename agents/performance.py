"""Specialist agent for product performance and life-cycle evidence."""

from typing import Optional

from agents.web_research import TavilyResearchAgent
from data.sources.web_search import WebSearchProvider
from schemas.research import ResearchDomain


class PerformanceResearchAgent(TavilyResearchAgent):
    def __init__(self, provider: Optional[WebSearchProvider]) -> None:
        super().__init__(
            "performance-lifecycle",
            ResearchDomain.PERFORMANCE_LIFECYCLE,
            "Produktleistung Lebenszyklus Ökobilanz technische Daten Hersteller Shop",
            [
                "agribalyse",
                "our_world_in_data",
                "climatiq",
                "eu_safety_gate",
                "tavily_web_search",
                "manufacturer_reports",
                "retailer_and_distributor_listings",
            ],
            provider,
        )