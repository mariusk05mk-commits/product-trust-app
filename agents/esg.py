"""Specialist agent for company ESG and supply-chain evidence."""

from typing import Optional

from agents.web_research import TavilyResearchAgent
from data.sources.web_search import WebSearchProvider
from schemas.research import ResearchDomain


class EsgResearchAgent(TavilyResearchAgent):
    def __init__(self, provider: Optional[WebSearchProvider]) -> None:
        super().__init__(
            "sustainability-esg",
            ResearchDomain.SUSTAINABILITY_ESG,
            "Unternehmen Nachhaltigkeitsbericht ESG Lieferkette",
            [
                "tavily_web_search",
                "manufacturer_reports",
                "unternehmensregister",
                "un_global_compact",
                "cdp",
                "open_supply_hub",
            ],
            provider,
        )