"""Specialist web-research agent for ingredients and materials."""

from typing import Optional

from agents.web_research import TavilyResearchAgent
from data.sources.web_search import WebSearchProvider
from schemas.research import ResearchDomain


class IngredientsResearchAgent(TavilyResearchAgent):
    def __init__(self, provider: Optional[WebSearchProvider]) -> None:
        super().__init__(
            "ingredients",
            ResearchDomain.INGREDIENTS,
            "Zutaten Inhaltsstoffe INCI Hersteller Shop Supermarkt",
            [
                "open_food_facts",
                "open_beauty_facts",
                "cosing",
                "echa_cl_inventory",
                "tavily_web_search",
                "manufacturer_reports",
                "retailer_and_distributor_listings",
            ],
            provider,
        )