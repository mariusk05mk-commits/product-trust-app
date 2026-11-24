"""Specialist agent for protected geographical indications."""

import unicodedata
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

import httpx

from agents.base import ResearchAgent
from agents.relevance import RelevanceError, classify_findings
from data.sources.eambrosia import (
    EAMBROSIA_API,
    EAmbrosiaLookupError,
    search_geographical_indications,
)
from data.sources.web_search import (
    WebSearchError,
    WebSearchProvider,
    WebSearchResult,
)
from schemas.product import Evidence, Product, ProductCategory, SourceReference, SourceType
from schemas.research import (
    AgentResearchResult,
    ResearchDomain,
    ResearchFinding,
    ResearchStatus,
)


class OriginResearchAgent:
    agent_id = "origin-regionality"
    domain = ResearchDomain.ORIGIN_REGIONALITY

    def __init__(
        self,
        client: Optional[httpx.AsyncClient] = None,
        search_provider: Optional[WebSearchProvider] = None,
    ) -> None:
        self.client = client
        self.search_provider = search_provider

    async def research(self, product: Product) -> AgentResearchResult:
        findings = []
        sources_considered: List[str] = []
        review_reasons: List[str] = []
        planned_sources = [
            "tavily_web_search",
            "manufacturer_reports",
            "retailer_and_distributor_listings",
        ]

        if product.category == ProductCategory.FOOD:
            planned_sources.insert(0, "eambrosia")
            try:
                records = await search_geographical_indications(
                    product.name,
                    client=self.client,
                )
                sources_considered.append("eAmbrosia")
                matches = [
                    record
                    for record in records
                    if not record["removed"]
                    and record["status"] == "registered"
                    and any(
                        _contains_name(product.name, protected_name)
                        for protected_name in record["names"]
                    )
                ]
                findings.extend(
                    _indication_finding(product, record)
                    for record in matches
                )
                if matches:
                    review_reasons.append(
                        "Ein Namens-Treffer im Register bestätigt nicht, dass dieses "
                        "Produkt die geschützte Herkunftsangabe führen darf."
                    )
            except EAmbrosiaLookupError as exc:
                review_reasons.append(str(exc))

        if self.search_provider is not None:
            query = _origin_query(product)
            sources_considered.append("Tavily Web Search")
            try:
                search_response = await self.search_provider.search(query)
                search_results = search_response.results
                sources_considered.extend(
                    urlsplit(str(result.url)).hostname or "unknown publisher"
                    for result in search_results
                )
                web_findings = [
                    _web_finding(product, query, result)
                    for result in search_results
                ]
                findings.extend(web_findings)
                if search_results:
                    review_reasons.append(
                        "Websuchtreffer zu Herkunft und Hersteller sind Hinweise; "
                        "Produktzuordnung und Aussage müssen auf der Originalseite "
                        "geprüft werden."
                    )
            except WebSearchError as exc:
                review_reasons.append(str(exc))

        if findings:
            if not review_reasons:
                review_reasons.append(
                    "Herkunftsangaben müssen anhand des Produktetiketts und der "
                    "Originalquelle bestätigt werden."
                )
            status = ResearchStatus.NEEDS_REVIEW
        elif review_reasons:
            status = ResearchStatus.FAILED
        elif sources_considered:
            status = ResearchStatus.NO_DATA
        else:
            status = ResearchStatus.NOT_CONFIGURED

        try:
            findings = await classify_findings(product, findings)
        except RelevanceError as exc:
            return AgentResearchResult(
                agent_id=self.agent_id,
                domain=self.domain,
                status=ResearchStatus.FAILED,
                sources_considered=sorted(set(sources_considered)),
                planned_sources=planned_sources,
                review_reasons=review_reasons + [str(exc)],
            )
        return AgentResearchResult(
            agent_id=self.agent_id,
            domain=self.domain,
            status=status,
            findings=findings,
            sources_considered=sorted(set(sources_considered)),
            planned_sources=planned_sources,
            review_reasons=review_reasons,
        )


def _normalized_words(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    words = []
    current_word = []
    for character in decomposed:
        if unicodedata.combining(character):
            continue
        if character.isalnum():
            current_word.append(character)
        elif current_word:
            words.append("".join(current_word))
            current_word = []
    if current_word:
        words.append("".join(current_word))
    return " ".join(words)


def _origin_query(product: Product) -> str:
    identity = [product.name]
    if product.brand:
        identity.append(product.brand)
    if product.product_id.isdigit():
        identity.append(f"GTIN {product.product_id}")
    return " ".join(
        identity
        + [
            "Herkunft Herstellungsort regionale Herkunft Hersteller "
            "Händler Supermarkt"
        ]
    )


def _web_finding(
    product: Product,
    query: str,
    result: WebSearchResult,
) -> ResearchFinding:
    publisher = urlsplit(str(result.url)).hostname or "Unknown publisher"
    return ResearchFinding(
        domain=ResearchDomain.ORIGIN_REGIONALITY,
        claim=f"Prüfhinweis: {result.title}",
        explanation=(
            f"Tavily hat diese Seite für die Suche „{query}“ gefunden. Sie kann "
            f"Angaben zur Herkunft von „{product.name}“ enthalten; Produktzuordnung "
            "und Aussage wurden nicht unabhängig verifiziert."
        ),
        evidence=[
            Evidence(
                statement=f"Von Tavily extrahierter Seitenausschnitt: {result.content}",
                source_excerpt=result.content,
                source_locator="Tavily search result excerpt; page not independently verified",
                source=SourceReference(
                    title=result.title,
                    publisher=publisher,
                    url=result.url,
                    source_type=SourceType.OTHER,
                    accessed_at=datetime.now(timezone.utc),
                ),
            )
        ],
        caveats=[
            "Websuchtreffer sind keine unabhängigen Produkt- oder Herkunftsnachweise.",
            "Originalseite, Produktzuordnung und Aktualität vor einer Bewertung prüfen.",
        ],
    )


def _contains_name(product_name: str, protected_name: str) -> bool:
    product_words = _normalized_words(product_name)
    protected_words = _normalized_words(protected_name)
    if not protected_words:
        return False
    return (
        product_words == protected_words
        or f" {protected_words} " in f" {product_words} "
    )


def _indication_finding(
    product: Product,
    record: Dict[str, Any],
) -> ResearchFinding:
    matching_name = next(
        protected_name
        for protected_name in record["names"]
        if _contains_name(product.name, protected_name)
    )
    indication_type = str(record["type"] or "GI")
    countries = ", ".join(record["countries"]) or "not specified"
    identifier = str(record["identifier"] or "identifier not provided")
    query_url = str(httpx.URL(EAMBROSIA_API, params={"namelike": product.name, "lang": "en"}))
    excerpt = (
        f"Protected name: {matching_name}; type: {indication_type}; "
        f"countries: {countries}; status: registered."
    )
    protection_date = record.get("protection_date")
    explanation = (
        f"eAmbrosia lists “{matching_name}” as a registered {indication_type} "
        f"indication for {countries}. This is a candidate name match for "
        f"“{product.name}”; the register entry does not verify this individual "
        "product, its producer, or compliance with the product specification."
    )
    if protection_date:
        explanation += f" The listed EU protection date is {protection_date}."

    return ResearchFinding(
        domain=ResearchDomain.ORIGIN_REGIONALITY,
        claim=f"Possible protected-name match: {matching_name} ({indication_type}).",
        explanation=explanation,
        confidence=0.6,
        evidence=[
            Evidence(
                statement=excerpt,
                source_excerpt=excerpt,
                source_locator=f"eAmbrosia record {identifier}",
                source=SourceReference(
                    title="eAmbrosia geographical-indications register",
                    publisher="European Commission",
                    url=query_url,
                    source_type=SourceType.OFFICIAL_AUTHORITY,
                    accessed_at=datetime.now(timezone.utc),
                ),
            )
        ],
        caveats=[
            "The product name alone does not establish protected origin or certification.",
            "Verify the label and producer against the registered specification.",
        ],
    )
