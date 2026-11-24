"""Optional FoodData Central barcode lookup for branded foods."""

import os
from typing import Any, Optional

import httpx

from schemas.catalog import NutrientValue, ProductLookupResult
from schemas.product import ProductCategory

API_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
PROVIDER_NAME = "USDA FoodData Central"
USER_AGENT = "ProductTrustApp/0.1"
LOOKUP_TIMEOUT_SECONDS = 8.0
NUTRIENT_NAMES = {
    "Energy": "Energy",
    "Protein": "Protein",
    "Total lipid (fat)": "Fat",
    "Carbohydrate, by difference": "Carbohydrates",
    "Sodium, Na": "Sodium",
}


class UsdaLookupError(Exception):
    """Raised when the configured USDA API cannot provide a valid response."""


def _digits(value: Any) -> str:
    if not isinstance(value, (str, int)):
        return ""
    return "".join(character for character in str(value) if character.isdigit())


def _same_barcode(requested: str, candidate: Any) -> bool:
    candidate_digits = _digits(candidate)
    if candidate_digits == requested:
        return True
    return (
        len(requested) == 13
        and requested.startswith("0")
        and candidate_digits == requested[1:]
    )


def _nutrient_values(values: Any) -> list[NutrientValue]:
    if not isinstance(values, list):
        return []
    results = []
    for item in values:
        if not isinstance(item, dict):
            continue
        name = item.get("nutrientName")
        amount = item.get("value")
        unit = item.get("unitName")
        normalized_name = NUTRIENT_NAMES.get(name)
        if (
            normalized_name is not None
            and isinstance(amount, (int, float))
            and not isinstance(amount, bool)
            and isinstance(unit, str)
        ):
            results.append(
                NutrientValue(name=normalized_name, amount=float(amount), unit=unit)
            )
    return results


async def lookup_usda_by_barcode(
    barcode: str,
    client: Optional[httpx.AsyncClient] = None,
    api_key: Optional[str] = None,
) -> Optional[ProductLookupResult]:
    """Query FDC only when configured; never guess a match from text similarity."""
    key = api_key if api_key is not None else os.environ.get("USDA_FDC_API_KEY")
    if not key:
        return None

    if client is not None:
        return await _lookup_with_client(client, barcode, key)

    timeout = httpx.Timeout(LOOKUP_TIMEOUT_SECONDS)
    async with httpx.AsyncClient(timeout=timeout) as owned_client:
        return await _lookup_with_client(owned_client, barcode, key)


async def _lookup_with_client(
    client: httpx.AsyncClient,
    barcode: str,
    api_key: str,
) -> ProductLookupResult:
    try:
        response = await client.get(
            API_URL,
            params={
                "api_key": api_key,
                "query": barcode,
                "dataType": "Branded",
                "pageSize": 10,
            },
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise UsdaLookupError("USDA FoodData Central lookup timed out.") from exc
    except httpx.HTTPStatusError as exc:
        raise UsdaLookupError(
            f"USDA FoodData Central returned HTTP {exc.response.status_code}."
        ) from exc
    except httpx.RequestError as exc:
        raise UsdaLookupError("USDA FoodData Central is unreachable.") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise UsdaLookupError("USDA FoodData Central returned invalid JSON.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("foods"), list):
        raise UsdaLookupError("USDA FoodData Central returned an invalid response.")

    food = next(
        (
            item
            for item in payload["foods"]
            if isinstance(item, dict) and _same_barcode(barcode, item.get("gtinUpc"))
        ),
        None,
    )
    if food is None:
        return ProductLookupResult(
            found=False,
            barcode=barcode,
            category=ProductCategory.FOOD,
            provider_name=PROVIDER_NAME,
            source_url=None,
            license_notice="USDA FoodData Central data is public domain (CC0).",
            providers_checked=[PROVIDER_NAME],
        )

    fdc_id = food.get("fdcId")
    source_url = (
        f"https://fdc.nal.usda.gov/fdc-app.html#/food-details/{fdc_id}/nutrients"
        if fdc_id is not None
        else "https://fdc.nal.usda.gov/"
    )
    brand = food.get("brandOwner") or food.get("brandName")
    category_name = food.get("foodCategory")
    categories = [category_name] if isinstance(category_name, str) else []
    serving_size = food.get("servingSize")
    serving_unit = food.get("servingSizeUnit")
    nutrition_basis = None
    if serving_size is not None and serving_unit:
        nutrition_basis = f"per {serving_size} {serving_unit}"

    return ProductLookupResult(
        found=True,
        barcode=barcode,
        category=ProductCategory.FOOD,
        provider_name=PROVIDER_NAME,
        source_url=source_url,
        license_notice=(
            "USDA FoodData Central data is public domain (CC0); cite USDA FoodData "
            "Central as the source. Product records may still be incomplete."
        ),
        product_name=food.get("description"),
        brand=brand if isinstance(brand, str) else None,
        categories=categories,
        ingredients_text=food.get("ingredients"),
        nutrition_values=_nutrient_values(food.get("foodNutrients")),
        nutrition_basis=nutrition_basis,
        providers_checked=[PROVIDER_NAME],
    )
