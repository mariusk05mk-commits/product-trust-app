"""Shared behavior for specialist agents that discover web-source candidates."""

from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlsplit

from agents.relevance import RelevanceError, classify_findings
from data.sources.web_search import (
    WebSearchError,
    WebSearchProvider,
    WebSearchResult,
)
from schemas.product import Evidence, Product, SourceReference, SourceType
from schemas.research import (
    AgentResearchResult,
    ResearchDomain,
    ResearchFinding,
    ResearchStatus,
)


class TavilyResearchAgent:
    """Search one specialist's query and return cited leads for human verification."""

    def __init__(
        self,
        agent_id: str,
        domain: ResearchDomain,
        query_focus: str,
        planned_sources: List[str],
        provider: Optional[WebSearchProvider],
    ) -> None:
        self.agent_id = agent_id
        self.domain = domain
        self.query_focus = query_focus
        self.planned_sources = planned_sources
        self.provider = provider

    async def research(self, product: Product) -> AgentResearchResult:
        if self.provider is None:
            return AgentResearchResult(
                agent_id=self.agent_id,
                domain=self.domain,
                status=ResearchStatus.NOT_CONFIGURED,
                planned_sources=self.planned_sources,
                review_reasons=["Für die Websuche ist kein Anbieter konfiguriert."],
            )

        query = self._query(product)
        try:
            response = await self.provider.search(query)
        except WebSearchError as exc:
            return AgentResearchResult(
                agent_id=self.agent_id,
                domain=self.domain,
                status=ResearchStatus.FAILED,
                planned_sources=self.planned_sources,
                review_reasons=[str(exc)],
            )
        results = response.results
        if not results:
            return AgentResearchResult(
                agent_id=self.agent_id,
                domain=self.domain,
                status=ResearchStatus.NO_DATA,
                sources_considered=["Tavily Web Search"],
                planned_sources=self.planned_sources,
            )

        findings = [
            _source_finding(self.domain, query, result)
            for result in results
        ]
        try:
            findings = await classify_findings(product, findings)
        except RelevanceError as exc:
            return AgentResearchResult(
                agent_id=self.agent_id,
                domain=self.domain,
                status=ResearchStatus.FAILED,
                planned_sources=self.planned_sources,
                sources_considered=["Tavily Web Search"],
                review_reasons=[str(exc)],
            )
        publishers = sorted(
            {
                urlsplit(str(result.url)).hostname or "unknown publisher"
                for result in results
            }
        )
        return AgentResearchResult(
            agent_id=self.agent_id,
            domain=self.domain,
            status=ResearchStatus.NEEDS_REVIEW,
            findings=findings,
            sources_considered=publishers,
            planned_sources=self.planned_sources,
            review_reasons=[
                "Websuchtreffer sind Recherchehinweise. Produktidentität, "
                "Herausgeber, Aktualität und Aussage müssen auf der Originalseite "
                "geprüft werden, bevor sie eine Bewertung stützen."
            ],
        )

    def _query(self, product: Product) -> str:
        identity = [product.name]
        if product.brand:
            identity.append(product.brand)
        if product.product_id.isdigit():
            identity.append(f"GTIN {product.product_id}")
        return " ".join(identity + [self.query_focus])


def _source_finding(
    domain: ResearchDomain,
    query: str,
    result: WebSearchResult,
) -> ResearchFinding:
    publisher = urlsplit(str(result.url)).hostname or "Unknown publisher"
    excerpt = result.content
    title = result.title
    return ResearchFinding(
        domain=domain,
        claim=f"Prüfhinweis: {title}",
        explanation=(
            f"Tavily hat diese Seite für die Suche „{query}“ gefunden. Der Treffer "
            "kann relevante Produkt- oder Unternehmensangaben enthalten; er wurde "
            "nicht unabhängig geprüft und ist noch keine bestätigte Aussage über "
            "das konkrete Produkt."
        ),
        evidence=[
            Evidence(
                statement=f"Von Tavily extrahierter Seitenausschnitt: {excerpt}",
                source_excerpt=excerpt,
                source_locator="Tavily search result excerpt; page not independently verified",
                source=SourceReference(
                    title=title,
                    publisher=publisher,
                    url=result.url,
                    source_type=SourceType.OTHER,
                    accessed_at=datetime.now(timezone.utc),
                ),
            )
        ],
        caveats=[
            "Suchtreffer und Seitenausschnitt sind kein unabhängiger Produktnachweis.",
            "Vor einer Bewertung Originalseite, Produktzuordnung und Abrufdatum prüfen.",
        ],
    )
