"""Specialist agent for health-related evidence."""

from typing import Optional

from agents.web_research import TavilyResearchAgent
from data.sources.web_search import WebSearchProvider
from schemas.research import ResearchDomain


class HealthResearchAgent(TavilyResearchAgent):
    def __init__(self, provider: Optional[WebSearchProvider]) -> None:
        super().__init__(
            "health",
            ResearchDomain.HEALTH,
            "Produktsicherheit Inhaltsstoffe Gesundheit Risiken Behörde Hersteller Händler",
            [
                "eu_food_additives",
                "efsa_openfoodtox",
                "echa_cl_inventory",
                "eu_safety_gate",
                "tavily_web_search",
                "manufacturer_reports",
                "retailer_and_distributor_listings",
            ],
            provider,
        )
