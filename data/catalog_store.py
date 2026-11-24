"""SQLite-backed cache and local product records for barcode lookups."""

import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Optional

from data.database import connect_database
from schemas.catalog import ProductLookupResult
from schemas.product import Product, ProductCategory

FOUND_CACHE_TTL = timedelta(days=30)
NOT_FOUND_CACHE_TTL = timedelta(days=1)
LOCAL_PRODUCT_PROVIDER = "Product Trust (lokaler Eintrag)"
BARCODE_PATTERN = re.compile(r"^(?:\d{8}|\d{12,14})$")


def _initialize(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS product_lookup_cache (
            barcode TEXT NOT NULL,
            category TEXT NOT NULL,
            result_json TEXT NOT NULL,
            cached_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            PRIMARY KEY (barcode, category)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS local_product_profiles (
            barcode TEXT NOT NULL,
            category TEXT NOT NULL,
            product_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (barcode, category)
        )
        """
    )


def get_cached_product_lookup(
    barcode: str,
    category: ProductCategory,
    now: Optional[datetime] = None,
) -> Optional[ProductLookupResult]:
    """Return a still-valid provider result, if one is cached."""
    current_time = now or datetime.now(timezone.utc)
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        row = connection.execute(
            """
            SELECT result_json, cached_at, expires_at
            FROM product_lookup_cache
            WHERE barcode = ? AND category = ?
            """,
            (barcode, category.value),
        ).fetchone()
    if row is None:
        return None

    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at <= current_time:
        return None
    return ProductLookupResult.model_validate_json(row["result_json"]).model_copy(
        update={
            "cache_hit": True,
            "cached_at": datetime.fromisoformat(row["cached_at"]),
            "cache_expires_at": expires_at,
        }
    )


def cache_product_lookup(
    result: ProductLookupResult,
    now: Optional[datetime] = None,
) -> ProductLookupResult:
    """Persist a provider result with a shorter lifetime for missing products."""
    cached_at = now or datetime.now(timezone.utc)
    ttl = FOUND_CACHE_TTL if result.found else NOT_FOUND_CACHE_TTL
    expires_at = cached_at + ttl
    stored_result = result.model_copy(
        update={
            "cache_hit": False,
            "local_record": False,
            "cached_at": None,
            "cache_expires_at": None,
        }
    )
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        connection.execute(
            """
            INSERT INTO product_lookup_cache
                (barcode, category, result_json, cached_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(barcode, category) DO UPDATE SET
                result_json = excluded.result_json,
                cached_at = excluded.cached_at,
                expires_at = excluded.expires_at
            """,
            (
                result.barcode,
                result.category.value,
                stored_result.model_dump_json(),
                cached_at.isoformat(),
                expires_at.isoformat(),
            ),
        )
    return stored_result.model_copy(
        update={"cached_at": cached_at, "cache_expires_at": expires_at}
    )


def get_local_product_profile(
    barcode: str,
    category: ProductCategory,
) -> Optional[ProductLookupResult]:
    """Return product identity details previously confirmed in this app."""
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        row = connection.execute(
            """
            SELECT product_json, updated_at
            FROM local_product_profiles
            WHERE barcode = ? AND category = ?
            """,
            (barcode, category.value),
        ).fetchone()
    if row is None:
        return None

    product = Product.model_validate_json(row["product_json"])
    return ProductLookupResult(
        found=True,
        barcode=barcode,
        category=category,
        provider_name=LOCAL_PRODUCT_PROVIDER,
        source_url=None,
        license_notice=(
            "Manuell eingegebene Produktangaben aus der lokalen Produktakte. "
            "Sie sind nicht extern verifiziert."
        ),
        product_name=product.name,
        brand=product.brand,
        local_record=True,
        cached_at=datetime.fromisoformat(row["updated_at"]),
    )


def save_local_product_profile(product: Product) -> bool:
    """Remember a scored product locally so its identity can be reused."""
    if not BARCODE_PATTERN.fullmatch(product.product_id):
        return False

    updated_at = datetime.now(timezone.utc)
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        connection.execute(
            """
            INSERT INTO local_product_profiles
                (barcode, category, product_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(barcode, category) DO UPDATE SET
                product_json = excluded.product_json,
                updated_at = excluded.updated_at
            """,
            (
                product.product_id,
                product.category.value,
                product.model_dump_json(),
                updated_at.isoformat(),
            ),
        )
    return True
