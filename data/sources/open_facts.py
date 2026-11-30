"""Barcode lookups against the Open Facts family of public product catalogs."""

from typing import Any, Dict, Optional, Tuple

import httpx

from schemas.catalog import NutrientValue, ProductLookupResult
from schemas.product import ProductCategory
from data.sources.usda import UsdaLookupError, lookup_usda_by_barcode

PROVIDERS: Dict[ProductCategory, Tuple[str, str]] = {
    ProductCategory.FOOD: ("Open Food Facts", "world.openfoodfacts.org"),
    ProductCategory.COSMETICS: ("Open Beauty Facts", "world.openbeautyfacts.org"),
    ProductCategory.TEXTILES: ("Open Products Facts", "world.openproductsfacts.org"),
    ProductCategory.OTHER: ("Open Products Facts", "world.openproductsfacts.org"),
}
LICENSE_NOTICE = (
    "Catalog data is community-contributed and may be incomplete or inaccurate. "
    "Database and content licensing can differ; check the provider terms before "
    "reusing data or relying on a claim."
)
PRODUCT_FIELDS = (
    "code,product_name,brands,categories_tags,labels_tags,ingredients_text,"
    "nutriscore_grade,ecoscore_grade,nutriments"
)
OFF_NUTRIENTS = (
    ("energy-kcal_100g", "Energy", "kcal/100 g"),
    ("proteins_100g", "Protein", "g/100 g"),
    ("fat_100g", "Fat", "g/100 g"),
    ("carbohydrates_100g", "Carbohydrates", "g/100 g"),
    ("sugars_100g", "Sugars", "g/100 g"),
    ("salt_100g", "Salt", "g/100 g"),
)
USER_AGENT = "ProductTrustApp/0.1"
LOOKUP_TIMEOUT_SECONDS = 8.0


class ProductLookupError(Exception):
    """Raised when a product catalog cannot provide a valid response."""


def _optional_text(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _tag_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [tag.strip() for tag in value if isinstance(tag, str) and tag.strip()]


async def lookup_product_by_barcode(
    barcode: str,
    category: ProductCategory,
    client: Optional[httpx.AsyncClient] = None,
) -> ProductLookupResult:
    """Look up one barcode; when not injected, own a short-lived HTTP client."""
    provider_name, domain = PROVIDERS[category]
    source_url = f"https://{domain}/product/{barcode}"
    endpoint = f"https://{domain}/api/v3/product/{barcode}"

    if client is not None:
        return await _lookup_with_fallback(
            client,
            barcode,
            category,
            provider_name,
            source_url,
            endpoint,
        )

    timeout = httpx.Timeout(LOOKUP_TIMEOUT_SECONDS)
    async with httpx.AsyncClient(timeout=timeout) as owned_client:
        return await _lookup_with_fallback(
            owned_client,
            barcode,
            category,
            provider_name,
            source_url,
            endpoint,
        )


async def _lookup_with_fallback(
    client: httpx.AsyncClient,
    barcode: str,
    category: ProductCategory,
    provider_name: str,
    source_url: str,
    endpoint: str,
) -> ProductLookupResult:
    catalog_result = await _lookup_with_client(
        client,
        barcode,
        category,
        provider_name,
        source_url,
        endpoint,
    )
    if catalog_result.found or category != ProductCategory.FOOD:
        return catalog_result

    try:
        usda_result = await lookup_usda_by_barcode(barcode, client=client)
    except UsdaLookupError as exc:
        raise ProductLookupError(str(exc)) from exc
    if usda_result is None:
        return catalog_result

    providers_checked = [provider_name, usda_result.provider_name]
    if usda_result.found:
        return usda_result.model_copy(update={"providers_checked": providers_checked})
    return catalog_result.model_copy(update={"providers_checked": providers_checked})


async def _lookup_with_client(
    client: httpx.AsyncClient,
    barcode: str,
    category: ProductCategory,
    provider_name: str,
    source_url: str,
    endpoint: str,
) -> ProductLookupResult:
    try:
        response = await client.get(
            endpoint,
            params={"fields": PRODUCT_FIELDS},
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise ProductLookupError(
            f"{provider_name} lookup timed out; please try again."
        ) from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return ProductLookupResult(
                found=False,
                barcode=barcode,
                category=category,
                provider_name=provider_name,
                source_url=source_url,
                license_notice=LICENSE_NOTICE,
                providers_checked=[provider_name],
            )
        raise ProductLookupError(
            f"{provider_name} returned HTTP {exc.response.status_code}."
        ) from exc
    except httpx.RequestError as exc:
        raise ProductLookupError(
            f"{provider_name} is currently unreachable; please try again."
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise ProductLookupError(
            f"{provider_name} returned an invalid response."
        ) from exc
    if not isinstance(payload, dict):
        raise ProductLookupError(f"{provider_name} returned an invalid response.")

    product = payload.get("product")
    found = payload.get("status") in ("success", 1) and isinstance(product, dict)
    product = product if found else {}
    nutriments = product.get("nutriments")
    nutrition_values = []
    if isinstance(nutriments, dict):
        for key, name, unit in OFF_NUTRIENTS:
            amount = nutriments.get(key)
            if isinstance(amount, (int, float)):
                nutrition_values.append(
                    NutrientValue(name=name, amount=float(amount), unit=unit)
                )
    return ProductLookupResult(
        found=found,
        barcode=barcode,
        category=category,
        provider_name=provider_name,
        source_url=source_url,
        license_notice=LICENSE_NOTICE,
        product_name=_optional_text(product.get("product_name")),
        brand=_optional_text(product.get("brands")),
        categories=_tag_list(product.get("categories_tags")),
        labels=_tag_list(product.get("labels_tags")),
        ingredients_text=_optional_text(product.get("ingredients_text")),
        nutrition_score_grade=_optional_text(product.get("nutriscore_grade")),
        environment_score_grade=_optional_text(product.get("ecoscore_grade")),
        nutrition_values=nutrition_values,
        nutrition_basis="per 100 g (or 100 ml)" if nutrition_values else None,
        providers_checked=[provider_name],
    )
