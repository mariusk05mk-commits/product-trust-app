"""Similar-product search (Open Food Facts) and community prices (Open Prices).

Both are community databases: results are leads, not verified facts.
"""

import asyncio
import re
from typing import Any, Dict, List, Optional

import httpx

from schemas.rubric import PriceInfo

SEARCH_URL = "https://world.openfoodfacts.org/api/v2/search"
PRICES_URL = "https://prices.openfoodfacts.org/api/v1/prices"
USER_AGENT = "ProductTrustApp/0.1"
TIMEOUT_SECONDS = 8.0
SEARCH_FIELDS = "code,product_name,brands,labels_tags,ingredients_text,ecoscore_grade"
GENERIC_TAG_PARTS = (
    "plant-based",
    "pflanzlich",
    "foods",
    "beverages",
    "lebensmittel",
    "getränke",
    "based-foods",
    "basierte",
)
MAX_CATEGORY_ATTEMPTS = 3
MAX_CANDIDATES = 20
PRICE_CONCURRENCY = 5


def normalize_tag(tag: str) -> str:
    """Turn a displayed tag such as 'en:Frische Früchte' into slug form."""
    prefix, _, rest = tag.partition(":")
    body = rest or prefix
    body = re.sub(r"[^a-z0-9äöüß]+", "-", body.lower()).strip("-")
    return f"{prefix.lower()}:{body}" if rest else body


def candidate_category_tags(categories: List[str]) -> List[str]:
    """Most specific first; skip tags that are too generic to find similar products."""
    tags = [normalize_tag(tag) for tag in categories if tag.strip()]
    specific = [t for t in tags if not any(part in t for part in GENERIC_TAG_PARTS)]
    return list(dict.fromkeys(specific))[:MAX_CATEGORY_ATTEMPTS]


async def search_similar_products(
    client: httpx.AsyncClient, category_tag: str, exclude_barcode: Optional[str]
) -> List[Dict[str, Any]]:
    response = await client.get(
        SEARCH_URL,
        params={
            "categories_tags": category_tag,
            "countries_tags_en": "germany",
            "fields": SEARCH_FIELDS,
            "page_size": MAX_CANDIDATES,
            "sort_by": "unique_scans_n",
        },
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    payload = response.json()
    products = payload.get("products") if isinstance(payload, dict) else None
    if not isinstance(products, list):
        return []
    return [
        item
        for item in products
        if isinstance(item, dict)
        and isinstance(item.get("code"), str)
        and item["code"] != exclude_barcode
        and isinstance(item.get("product_name"), str)
        and item["product_name"].strip()
    ]


async def fetch_latest_price(
    client: httpx.AsyncClient, barcode: str, currency: str
) -> Optional[PriceInfo]:
    try:
        response = await client.get(
            PRICES_URL,
            params={
                "product_code": barcode,
                "currency": currency,
                "order_by": "-date",
                "size": 1,
            },
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        return None
    item = items[0]
    amount = item.get("price")
    if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount < 0:
        return None
    location = item.get("location")
    place = location.get("osm_name") if isinstance(location, dict) else None
    date = item.get("date")
    return PriceInfo(
        amount=float(amount),
        currency=str(item.get("currency") or currency),
        source="Open Prices (Community-Preise, ohne Gewähr)",
        date=date if isinstance(date, str) else None,
        location=place if isinstance(place, str) else None,
    )


async def fetch_prices(
    client: httpx.AsyncClient, barcodes: List[str], currency: str
) -> Dict[str, Optional[PriceInfo]]:
    semaphore = asyncio.Semaphore(PRICE_CONCURRENCY)

    async def one(code: str) -> Optional[PriceInfo]:
        async with semaphore:
            return await fetch_latest_price(client, code, currency)

    results = await asyncio.gather(*(one(code) for code in barcodes))
    return dict(zip(barcodes, results))
