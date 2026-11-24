"""Specialist agent for product seals and certifications."""

from typing import Optional

from agents.web_research import TavilyResearchAgent
from data.sources.web_search import WebSearchProvider
from schemas.research import ResearchDomain


class SealsResearchAgent(TavilyResearchAgent):
    def __init__(self, provider: Optional[WebSearchProvider]) -> None:
        super().__init__(
            "seals",
            ResearchDomain.SEALS,
            "Siegel Zertifizierung offizielles Register Kriterien Produkt Hersteller Händler",
            [
                "siegelklarheit",
                "label_online",
                "ecolabel_index",
                "tavily_web_search",
                "certification_body_primary_sources",
                "manufacturer_reports",
            ],
            provider,
        )