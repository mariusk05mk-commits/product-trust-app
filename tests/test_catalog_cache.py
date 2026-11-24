"""Tests for reusable local product lookup data."""

import os
from pathlib import Path
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from data.catalog_store import (
    cache_product_lookup,
    get_cached_product_lookup,
    get_local_product_profile,
    save_local_product_profile,
)
from fastapi.testclient import TestClient
from main import app
from schemas.catalog import ProductLookupResult
from schemas.product import Product, ProductCategory


BARCODE = "4066447814316"


class ProductCatalogStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        environment = patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(self.directory.name) / "test.sqlite3")},
        )
        environment.start()
        self.addCleanup(environment.stop)

    def _lookup_result(self, found: bool) -> ProductLookupResult:
        return ProductLookupResult(
            found=found,
            barcode=BARCODE,
            category=ProductCategory.FOOD,
            provider_name="Open Food Facts",
            source_url=f"https://world.openfoodfacts.org/product/{BARCODE}",
            license_notice="SYNTHETIC TEST DATA ONLY",
            product_name="SYNTHETIC WATER" if found else None,
        )

    def test_found_lookup_is_cached_until_expiration(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        first = cache_product_lookup(self._lookup_result(True), now=now)

        cached = get_cached_product_lookup(
            BARCODE,
            ProductCategory.FOOD,
            now=now + timedelta(days=29),
        )
        expired = get_cached_product_lookup(
            BARCODE,
            ProductCategory.FOOD,
            now=now + timedelta(days=30),
        )

        self.assertFalse(first.cache_hit)
        self.assertTrue(cached.cache_hit)
        self.assertEqual(cached.product_name, "SYNTHETIC WATER")
        self.assertIsNone(expired)

    def test_not_found_lookup_uses_shorter_cache_lifetime(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        cache_product_lookup(self._lookup_result(False), now=now)

        cached = get_cached_product_lookup(
            BARCODE,
            ProductCategory.FOOD,
            now=now + timedelta(hours=23),
        )
        expired = get_cached_product_lookup(
            BARCODE,
            ProductCategory.FOOD,
            now=now + timedelta(days=1),
        )

        self.assertFalse(cached.found)
        self.assertIsNone(expired)

    def test_manual_profile_is_reused_and_marked_unverified(self) -> None:
        product = Product(
            product_id=BARCODE,
            name="Wasser",
            category=ProductCategory.FOOD,
            comparison_group="water",
            brand="dm",
        )

        self.assertTrue(save_local_product_profile(product))
        profile = get_local_product_profile(BARCODE, ProductCategory.FOOD)

        self.assertTrue(profile.found)
        self.assertTrue(profile.local_record)
        self.assertEqual(profile.product_name, "Wasser")
        self.assertEqual(profile.brand, "dm")
        self.assertIsNone(profile.source_url)
        self.assertFalse(save_local_product_profile(product.model_copy(update={"product_id": "manual"})))

    def test_scored_manual_profile_is_reused_without_provider_lookup(self) -> None:
        payload = {
            "product": {
                "product_id": BARCODE,
                "name": "Wasser",
                "category": "food",
                "comparison_group": "water",
                "brand": "dm",
            },
            "assessments": [],
        }
        with patch("main.lookup_product_by_barcode", new_callable=AsyncMock) as lookup:
            response = TestClient(app).post("/scores", json=payload)
            result = TestClient(app).get(
                f"/api/products/lookup/{BARCODE}?category=food"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["local_record"])
        self.assertEqual(result.json()["product_name"], "Wasser")
        self.assertEqual(result.json()["brand"], "dm")
        lookup.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
