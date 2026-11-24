"""Client for the European Commission's eAmbrosia public API."""

from typing import Any, Dict, List, Optional

import httpx

EAMBROSIA_API = (
    "https://webgate.ec.europa.eu/eambrosia-api/api/v1/geographical-indications"
)
EAMBROSIA_TIMEOUT_SECONDS = 12.0
USER_AGENT = "ProductTrustApp/0.1"


class EAmbrosiaLookupError(Exception):
    """Raised when the eAmbrosia API cannot provide a valid response."""


def _text_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _normalize_record(record: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(record, dict):
        return None
    names = _text_list(record.get("protectedNames"))
    if not names:
        return None
    return {
        "identifier": record.get("giIdentifier"),
        "names": names,
        "countries": _text_list(record.get("countries")),
        "type": record.get("giType"),
        "product_type": record.get("productType"),
        "status": record.get("status"),
        "removed": record.get("removedFlag") is True,
        "protection_date": record.get("euProtectionDate"),
    }


async def search_geographical_indications(
    product_name: str,
    client: Optional[httpx.AsyncClient] = None,
) -> List[Dict[str, Any]]:
    """Search registered protected names; callers must verify product eligibility."""
    name = product_name.strip()
    if not name:
        return []

    owned_client = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=httpx.Timeout(EAMBROSIA_TIMEOUT_SECONDS))
    try:
        response = await client.get(
            EAMBROSIA_API,
            params={"namelike": name, "lang": "en"},
            headers={"User-Agent": USER_AGENT},
        )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise EAmbrosiaLookupError("eAmbrosia API lookup timed out.") from exc
    except httpx.HTTPStatusError as exc:
        raise EAmbrosiaLookupError(
            f"eAmbrosia API returned HTTP {exc.response.status_code}."
        ) from exc
    except httpx.RequestError as exc:
        raise EAmbrosiaLookupError("eAmbrosia API is currently unreachable.") from exc
    finally:
        if owned_client and client is not None:
            await client.aclose()

    try:
        payload = response.json()
    except ValueError as exc:
        raise EAmbrosiaLookupError("eAmbrosia API returned invalid JSON.") from exc
    if not isinstance(payload, list):
        raise EAmbrosiaLookupError("eAmbrosia API returned an invalid response.")

    return [
        normalized
        for normalized in (_normalize_record(record) for record in payload)
        if normalized is not None
    ]
