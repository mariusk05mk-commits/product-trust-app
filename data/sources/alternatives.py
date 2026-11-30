"""Similar-product search (Open Food Facts) and community prices (Open Prices).

Both are community databases: results are leads, not verified facts.
"""

import asyncio
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from schemas.rubric import PriceInfo

SEARCH_URL = "https://world.openfoodfacts.org/api/v2/search"
NAME_SEARCH_URL = "https://world.openfoodfacts.org/cgi/search.pl"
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
RETRY_STATUS_CODES = {429, 502, 503, 504}
RETRY_DELAY_SECONDS = 1.5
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


async def _get_with_retry(
    client: httpx.AsyncClient, url: str, params: Dict[str, Any]
) -> httpx.Response:
    """GET with one retry for temporary overload (503/429) or timeouts."""
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            response = await client.get(
                url, params=params, headers={"User-Agent": USER_AGENT}
            )
            if response.status_code in RETRY_STATUS_CODES and attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            response.raise_for_status()
            return response
        except httpx.TimeoutException as exc:
            last_error = exc
            if attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            raise
    raise last_error or httpx.RequestError("request failed")


async def search_similar_products(
    client: httpx.AsyncClient, category_tag: str, exclude_barcode: Optional[str]
) -> List[Dict[str, Any]]:
    response = await _get_with_retry(
        client,
        SEARCH_URL,
        {
            "categories_tags": category_tag,
            "countries_tags_en": "germany",
            "fields": SEARCH_FIELDS,
            "page_size": MAX_CANDIDATES,
        },
    )
    return _usable_products(response.json(), exclude_barcode)


def _usable_products(payload: Any, exclude_barcode: Optional[str]) -> List[Dict[str, Any]]:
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


def name_search_terms(name: str) -> str:
    """Up to two meaningful words of a product name, without bracketed variety names."""
    base = re.sub(r"\(.*?\)", " ", name)
    return " ".join(re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", base)[:2])


async def search_by_name(
    client: httpx.AsyncClient, terms: str, exclude_barcode: Optional[str]
) -> List[Dict[str, Any]]:
    """Text search; used when category tags are non-canonical (e.g. 'en:Clementinen')."""
    response = await _get_with_retry(
        client,
        NAME_SEARCH_URL,
        {
            "search_terms": terms,
            "search_simple": 1,
            "action": "process",
            "json": 1,
            "page_size": MAX_CANDIDATES,
            "fields": SEARCH_FIELDS,
            "tagtype_0": "countries",
            "tag_contains_0": "contains",
            "tag_0": "germany",
        },
    )
    return _usable_products(response.json(), exclude_barcode)


async def find_candidates(
    client: httpx.AsyncClient,
    tags: List[str],
    product_name: str,
    exclude_barcode: Optional[str],
) -> Tuple[List[Dict[str, Any]], Optional[str], List[str]]:
    """Try category tags first, then a name search; report what was tried."""
    diagnostics: List[str] = []
    overloaded = False

    async def attempt(label: str, call) -> Optional[List[Dict[str, Any]]]:
        nonlocal overloaded
        try:
            found = await call
        except httpx.HTTPStatusError as exc:
            diagnostics.append(f"{label}: HTTP {exc.response.status_code}")
            if exc.response.status_code in RETRY_STATUS_CODES:
                overloaded = True
            return None
        except (httpx.HTTPError, ValueError):
            diagnostics.append(f"{label}: nicht erreichbar oder ungültige Antwort")
            return None
        diagnostics.append(f"{label}: {len(found)} Treffer")
        return found

    for tag in tags:
        found = await attempt(f"Kategorie {tag}", search_similar_products(client, tag, exclude_barcode))
        if found is not None and len(found) >= 3:
            return found, tag, diagnostics
        if overloaded:
            diagnostics.append(
                "Open Food Facts ist gerade überlastet; weitere Abfragen wurden abgebrochen. "
                "Bitte in einigen Minuten erneut versuchen."
            )
            return [], None, diagnostics
    terms = name_search_terms(product_name)
    if terms:
        found = await attempt(f'Namenssuche "{terms}"', search_by_name(client, terms, exclude_barcode))
        if found:
            return found, f"Suchbegriff: {terms}", diagnostics
    return [], None, diagnostics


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

    results = await asyncio.gather(*(one(code) for code in barcodes), return_exceptions=True)
    return {
        code: (result if isinstance(result, PriceInfo) else None)
        for code, result in zip(barcodes, results)
    }
