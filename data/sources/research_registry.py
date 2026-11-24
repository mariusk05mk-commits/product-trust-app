"""Research sources and their current integration state."""

import os
from typing import List

from schemas.research import (
    ResearchDomain,
    ResearchSourceInfo,
    ResearchSourceStatus,
)


_RESEARCH_SOURCES = [
    ResearchSourceInfo(
        source_id="open_food_facts",
        name="Open Food Facts",
        url="https://world.openfoodfacts.org/",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.CONNECTED,
        access_method="Open product catalog API v3",
        limitation=(
            "Community-contributed product data can be incomplete or incorrect and "
            "is a lead, not independent proof."
        ),
    ),
    ResearchSourceInfo(
        source_id="open_beauty_facts",
        name="Open Beauty Facts",
        url="https://world.openbeautyfacts.org/",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.CONNECTED,
        access_method="Open product catalog API v3",
        limitation=(
            "Community-contributed product data can be incomplete or incorrect and "
            "is a lead, not independent proof."
        ),
    ),
    ResearchSourceInfo(
        source_id="open_products_facts",
        name="Open Products Facts",
        url="https://world.openproductsfacts.org/",
        domains=[ResearchDomain.PERFORMANCE_LIFECYCLE],
        status=ResearchSourceStatus.CONNECTED,
        access_method="Open product catalog API v3",
        limitation=(
            "Community-contributed product data can be incomplete or incorrect and "
            "is a lead, not independent proof."
        ),
    ),
    ResearchSourceInfo(
        source_id="usda_food_data_central",
        name="USDA FoodData Central",
        url="https://fdc.nal.usda.gov/api-guide/",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.OPTIONAL_CREDENTIALS,
        access_method="Official API; USDA_FDC_API_KEY required",
        limitation=(
            "Branded-food GTIN coverage is not comprehensive for products sold in "
            "Germany; nutrient data alone is not a health assessment."
        ),
    ),
    ResearchSourceInfo(
        source_id="eu_food_additives",
        name="EU Food Additives Database",
        url="https://food.ec.europa.eu/food-safety/food-improvement-agents/additives/database_en",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Official database based on the EU Union list",
        limitation=(
            "Authorization and conditions of use do not by themselves assess a "
            "specific product's amount or consumer risk."
        ),
    ),
    ResearchSourceInfo(
        source_id="efsa_openfoodtox",
        name="EFSA OpenFoodTox",
        url="https://www.efsa.europa.eu/en/data-report/chemical-hazards-database-openfoodtox",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="EFSA chemical-hazard database",
        limitation=(
            "Hazard reference values need a verified substance identity and exposure "
            "context before they can support a product-level assessment."
        ),
    ),
    ResearchSourceInfo(
        source_id="eambrosia",
        name="EU eAmbrosia – Geographical Indications",
        url="https://webgate.ec.europa.eu/eambrosia-api/swagger-ui/index.html",
        domains=[ResearchDomain.ORIGIN_REGIONALITY],
        status=ResearchSourceStatus.CONNECTED,
        access_method="Official REST API",
        limitation=(
            "A matching protected name is only a candidate. It does not prove that "
            "the scanned product is certified or meets the specification."
        ),
    ),
    ResearchSourceInfo(
        source_id="tavily_web_search",
        name="Tavily Web Search",
        url="https://docs.tavily.com/documentation/api-reference/endpoint/search",
        domains=list(ResearchDomain),
        status=ResearchSourceStatus.OPTIONAL_CREDENTIALS,
        access_method=(
            "Tavily Search API; keyless mode is limited, TAVILY_API_KEY recommended"
        ),
        limitation=(
            "Search excerpts are candidate evidence only. Verify each result on "
            "its original page before scoring."
        ),
    ),
    ResearchSourceInfo(
        source_id="cosing",
        name="European Commission CosIng",
        url="https://ec.europa.eu/growth/tools-databases/cosing/",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Official search portal",
        limitation=(
            "Ingredient names and regulatory annex references are not a safety "
            "assessment of a finished cosmetic product."
        ),
    ),
    ResearchSourceInfo(
        source_id="echa_cl_inventory",
        name="ECHA Classification and Labelling Inventory",
        url="https://echa.europa.eu/information-on-chemicals/cl-inventory-database",
        domains=[ResearchDomain.INGREDIENTS, ResearchDomain.HEALTH],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Official chemical inventory",
        limitation=(
            "A substance hazard classification alone does not establish consumer "
            "risk in a product or at a particular concentration."
        ),
    ),
    ResearchSourceInfo(
        source_id="eu_safety_gate",
        name="EU Safety Gate",
        url="https://ec.europa.eu/safety-gate-alerts/screen/webReport",
        domains=[ResearchDomain.HEALTH, ResearchDomain.PERFORMANCE_LIFECYCLE],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Official product safety alerts portal",
        limitation=(
            "Alerts identify reported unsafe products; no alert is not proof of "
            "product safety."
        ),
    ),
    ResearchSourceInfo(
        source_id="siegelklarheit",
        name="Siegelklarheit",
        url="https://www.siegelklarheit.de/",
        domains=[ResearchDomain.SEALS],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Official seal assessment portal",
        limitation=(
            "A seal-level assessment must be matched to the exact label version "
            "and product claim."
        ),
    ),
    ResearchSourceInfo(
        source_id="label_online",
        name="Label-Online",
        url="https://www.label-online.de/",
        domains=[ResearchDomain.SEALS],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Independent seal information portal",
        limitation=(
            "Directory information is a starting point; verify criteria and current "
            "validity with the original label owner."
        ),
    ),
    ResearchSourceInfo(
        source_id="ecolabel_index",
        name="Ecolabel Index",
        url="https://www.ecolabelindex.com/",
        domains=[ResearchDomain.SEALS],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Public seal directory",
        limitation=(
            "Directory listings are not a product certificate; use the certifier's "
            "current criteria and product register."
        ),
    ),
    ResearchSourceInfo(
        source_id="certification_body_primary_sources",
        name="Original registries and criteria of certification bodies",
        url=None,
        domains=[ResearchDomain.SEALS, ResearchDomain.ORIGIN_REGIONALITY],
        status=ResearchSourceStatus.OPTIONAL_CREDENTIALS,
        access_method="Tavily discovery followed by review of the issuing body's register",
        search_query_template="{seal_name} official certified product register",
        limitation=(
            "The exact product, certificate holder, scope and validity period must "
            "all match."
        ),
    ),
    ResearchSourceInfo(
        source_id="un_global_compact",
        name="UN Global Compact",
        url="https://unglobalcompact.org/participation/report/cop",
        domains=[ResearchDomain.SUSTAINABILITY_ESG],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Participant and progress-report portal",
        limitation=(
            "Participation and a Communication on Progress are not a product "
            "certification or proof of achieved outcomes."
        ),
    ),
    ResearchSourceInfo(
        source_id="cdp",
        name="CDP",
        url="https://www.cdp.net/",
        domains=[ResearchDomain.SUSTAINABILITY_ESG],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Company environmental disclosure platform",
        limitation=(
            "Disclosure availability and access vary; company scores are not "
            "product-level lifecycle scores."
        ),
    ),
    ResearchSourceInfo(
        source_id="open_supply_hub",
        name="Open Supply Hub",
        url="https://opensupplyhub.org/",
        domains=[ResearchDomain.SUSTAINABILITY_ESG, ResearchDomain.ORIGIN_REGIONALITY],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Public facility and supply-chain directory",
        limitation=(
            "Facility records and organization links are not proof that a particular "
            "product came from a listed facility."
        ),
    ),
    ResearchSourceInfo(
        source_id="fashion_transparency_index",
        name="Fashion Transparency Index",
        url="https://www.fashionrevolution.org/fashion-transparency-index/",
        domains=[ResearchDomain.SUSTAINABILITY_ESG],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Published brand-disclosure research",
        limitation=(
            "Transparency is not the same as sustainability performance and does not "
            "assess an individual garment."
        ),
    ),
    ResearchSourceInfo(
        source_id="good_on_you",
        name="Good On You",
        url="https://goodonyou.eco/",
        domains=[ResearchDomain.SUSTAINABILITY_ESG],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Brand-level ethical-rating portal",
        limitation=(
            "Ratings are brand-level; methodology, date and reuse permissions must "
            "be checked before automated reuse."
        ),
    ),
    ResearchSourceInfo(
        source_id="agribalyse",
        name="AGRIBALYSE",
        url="https://agribalyse.ademe.fr/",
        domains=[ResearchDomain.PERFORMANCE_LIFECYCLE],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="ADEME food lifecycle assessment database",
        limitation=(
            "Generic food-category values are not product-specific measurements; "
            "mapping assumptions must be shown."
        ),
    ),
    ResearchSourceInfo(
        source_id="our_world_in_data",
        name="Our World in Data",
        url="https://ourworldindata.org/",
        domains=[ResearchDomain.PERFORMANCE_LIFECYCLE, ResearchDomain.SUSTAINABILITY_ESG],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Open research charts and dataset downloads",
        limitation=(
            "Data licensing and scope vary by dataset; global or category averages "
            "are context, not product-specific evidence."
        ),
    ),
    ResearchSourceInfo(
        source_id="climatiq",
        name="Climatiq",
        url="https://www.climatiq.io/docs",
        domains=[ResearchDomain.PERFORMANCE_LIFECYCLE],
        status=ResearchSourceStatus.OPTIONAL_CREDENTIALS,
        access_method="Emissions-factor API",
        limitation=(
            "An emissions estimate depends on selected factors and boundaries and "
            "must be labeled as an estimate."
        ),
    ),
    ResearchSourceInfo(
        source_id="manufacturer_reports",
        name="Manufacturer product, sustainability and technical documents",
        url=None,
        domains=list(ResearchDomain),
        status=ResearchSourceStatus.OPTIONAL_CREDENTIALS,
        access_method=(
            "Tavily search to discover first-party documents; resolve brand to legal entity"
        ),
        search_query_template="{brand} {product_name} Hersteller Produkt Nachhaltigkeitsbericht",
        limitation=(
            "Self-reported claims must be attributed to the company and corroborated "
            "where possible; reports must match the relevant legal entity and year."
        ),
    ),
    ResearchSourceInfo(
        source_id="retailer_and_distributor_listings",
        name="Retailer, supermarket and distributor product pages",
        url=None,
        domains=[
            ResearchDomain.INGREDIENTS,
            ResearchDomain.ORIGIN_REGIONALITY,
            ResearchDomain.PERFORMANCE_LIFECYCLE,
        ],
        status=ResearchSourceStatus.OPTIONAL_CREDENTIALS,
        access_method="Tavily search for public barcode/name product listings",
        search_query_template="{brand} {product_name} Shop Supermarkt Distributor",
        limitation=(
            "Listings may be copied, incomplete or stale; use them to discover claims "
            "and product identity, not as independent verification."
        ),
    ),
    ResearchSourceInfo(
        source_id="unternehmensregister",
        name="Unternehmensregister",
        url="https://www.unternehmensregister.de/",
        domains=[ResearchDomain.SUSTAINABILITY_ESG],
        status=ResearchSourceStatus.PORTAL_ONLY,
        access_method="Official company filing portal",
        limitation=(
            "Reports must be matched to the correct legal entity and reporting year; "
            "a group report may not cover the product's actual manufacturer."
        ),
    ),
]


def get_research_sources() -> List[ResearchSourceInfo]:
    """Return source metadata without exposing mutable registry objects."""
    sources = [source.model_copy(deep=True) for source in _RESEARCH_SOURCES]
    if os.environ.get("TAVILY_API_KEY"):
        for source in sources:
            if source.source_id in {
                "tavily_web_search",
                "certification_body_primary_sources",
                "manufacturer_reports",
                "retailer_and_distributor_listings",
            }:
                source.status = ResearchSourceStatus.CREDENTIALS_CONFIGURED
                source.access_method = (
                    "Tavily search; API key is set but connection is not verified"
                )
    return sources
