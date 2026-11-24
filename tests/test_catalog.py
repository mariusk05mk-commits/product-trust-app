"""Synthetic tests for public catalog lookup and the browser demo."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from data.sources.open_facts import (
    ProductLookupError,
    lookup_product_by_barcode,
)
from data.sources.usda import lookup_usda_by_barcode
from main import app
from schemas.catalog import ProductLookupResult
from schemas.product import ProductCategory


BARCODE = "0000000000000"


class OpenFactsLookupTests(unittest.IsolatedAsyncioTestCase):
    async def test_lookup_normalizes_catalog_fields(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "world.openfoodfacts.org")
            self.assertEqual(request.url.path, f"/api/v3/product/{BARCODE}")
            self.assertEqual(request.headers["user-agent"], "ProductTrustApp/0.1")
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "product": {
                        "product_name": "SYNTHETIC TEST PRODUCT",
                        "brands": "SYNTHETIC TEST BRAND",
                        "categories_tags": ["en:synthetic"],
                        "labels_tags": ["en:synthetic-label"],
                        "ingredients_text": "SYNTHETIC TEST DATA ONLY",
                        "nutriscore_grade": "a",
                        "ecoscore_grade": "b",
                        "nutriments": {
                            "energy-kcal_100g": 40,
                            "proteins_100g": 1.5,
                            "fat_100g": 0.2,
                        },
                    },
                },
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            result = await lookup_product_by_barcode(
                BARCODE,
                ProductCategory.FOOD,
                client=client,
            )

        self.assertTrue(result.found)
        self.assertEqual(result.product_name, "SYNTHETIC TEST PRODUCT")
        self.assertEqual(result.categories, ["en:synthetic"])
        self.assertIn("licensing can differ", result.license_notice)
        self.assertEqual(len(result.nutrition_values), 3)
        self.assertEqual(result.nutrition_basis, "per 100 g (or 100 ml)")

    async def test_unknown_barcode_is_a_not_found_result(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"status": "failure", "product": None, "result": {"id": "product_not_found"}},
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            result = await lookup_product_by_barcode(
                BARCODE,
                ProductCategory.FOOD,
                client=client,
            )

        self.assertFalse(result.found)
        self.assertIsNone(result.product_name)
        self.assertEqual(result.barcode, BARCODE)

    async def test_catalog_http_404_is_a_not_found_result(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            result = await lookup_product_by_barcode(
                BARCODE,
                ProductCategory.FOOD,
                client=client,
            )

        self.assertFalse(result.found)
        self.assertEqual(result.barcode, BARCODE)
        self.assertIsNone(result.product_name)
        self.assertEqual(result.providers_checked, ["Open Food Facts"])

    async def test_provider_http_failure_is_reported(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            with self.assertRaisesRegex(ProductLookupError, "HTTP 503"):
                await lookup_product_by_barcode(
                    BARCODE,
                    ProductCategory.FOOD,
                    client=client,
                )

    async def test_usda_fallback_requires_exact_gtin_and_returns_nutrients(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "world.openfoodfacts.org":
                return httpx.Response(
                    200,
                    json={"status": "failure", "product": None},
                )
            self.assertEqual(request.url.host, "api.nal.usda.gov")
            self.assertEqual(request.url.params["api_key"], "test-key")
            self.assertEqual(request.url.params["query"], BARCODE)
            self.assertEqual(request.url.params["dataType"], "Branded")
            return httpx.Response(
                200,
                json={
                    "foods": [
                        {
                            "fdcId": 123,
                            "gtinUpc": BARCODE,
                            "description": "SYNTHETIC BRANDED FOOD",
                            "brandOwner": "SYNTHETIC BRAND",
                            "ingredients": "SYNTHETIC INGREDIENTS",
                            "servingSize": 250,
                            "servingSizeUnit": "ml",
                            "foodNutrients": [
                                {
                                    "nutrientName": "Energy",
                                    "value": 20,
                                    "unitName": "KCAL",
                                },
                                {
                                    "nutrientName": "Protein",
                                    "value": 0,
                                    "unitName": "G",
                                },
                            ],
                        }
                    ]
                },
            )

        with patch.dict(os.environ, {"USDA_FDC_API_KEY": "test-key"}):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                result = await lookup_product_by_barcode(
                    BARCODE,
                    ProductCategory.FOOD,
                    client=client,
                )

        self.assertTrue(result.found)
        self.assertEqual(result.provider_name, "USDA FoodData Central")
        self.assertEqual(result.providers_checked, ["Open Food Facts", "USDA FoodData Central"])
        self.assertEqual(result.product_name, "SYNTHETIC BRANDED FOOD")
        self.assertEqual(result.nutrition_basis, "per 250 ml")
        self.assertEqual([item.name for item in result.nutrition_values], ["Energy", "Protein"])

    async def test_usda_is_skipped_when_api_key_is_not_configured(self) -> None:
        self.assertIsNone(
            await lookup_usda_by_barcode(BARCODE, api_key="")
        )


class CatalogAndDemoApiTests(unittest.TestCase):
    def test_homepage_serves_the_demo(self) -> None:
        response = TestClient(app).get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Produktbewertung", response.text)
        self.assertIn("kein Scanner", response.text)

    def test_lookup_endpoint_returns_catalog_result(self) -> None:
        result = ProductLookupResult(
            found=False,
            barcode=BARCODE,
            category=ProductCategory.FOOD,
            provider_name="Open Food Facts",
            source_url="https://world.openfoodfacts.org/product/" + BARCODE,
            license_notice="SYNTHETIC TEST DATA ONLY",
        )
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(directory) / "test.sqlite3")},
        ):
            client = TestClient(app)
            with (
                patch("main.get_cached_product_lookup", return_value=None),
                patch("main.get_local_product_profile", return_value=None),
                patch("main.cache_product_lookup", side_effect=lambda item: item),
                patch("main.lookup_product_by_barcode", new_callable=AsyncMock) as lookup,
            ):
                lookup.return_value = result
                response = client.get(f"/api/products/lookup/{BARCODE}")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["found"])
        self.assertEqual(response.json()["barcode"], BARCODE)

    def test_lookup_endpoint_rejects_malformed_barcode(self) -> None:
        response = TestClient(app).get("/api/products/lookup/not-a-barcode")

        self.assertEqual(response.status_code, 422)

    def test_lookup_provider_failure_is_reported_as_bad_gateway(self) -> None:
        with (
            patch("main.get_cached_product_lookup", return_value=None),
            patch("main.get_local_product_profile", return_value=None),
            patch(
                "main.lookup_product_by_barcode",
                new_callable=AsyncMock,
                side_effect=ProductLookupError("Provider unavailable."),
            ),
        ):
            response = TestClient(app).get(f"/api/products/lookup/{BARCODE}")

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"], "Provider unavailable.")

    def test_lookup_uses_cache_and_can_force_refresh(self) -> None:
        initial = ProductLookupResult(
            found=True,
            barcode=BARCODE,
            category=ProductCategory.FOOD,
            provider_name="Open Food Facts",
            source_url=f"https://world.openfoodfacts.org/product/{BARCODE}",
            license_notice="SYNTHETIC TEST DATA ONLY",
            product_name="FIRST SYNTHETIC RESULT",
        )
        refreshed = initial.model_copy(update={"product_name": "UPDATED SYNTHETIC RESULT"})
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"PRODUCT_TRUST_DATABASE": str(Path(directory) / "test.sqlite3")},
        ):
            with patch(
                "main.lookup_product_by_barcode",
                new_callable=AsyncMock,
                side_effect=[initial, refreshed],
            ) as lookup:
                client = TestClient(app)
                first = client.get(f"/api/products/lookup/{BARCODE}")
                cached = client.get(f"/api/products/lookup/{BARCODE}")
                refreshed_response = client.get(
                    f"/api/products/lookup/{BARCODE}?refresh=true"
                )

        self.assertEqual(lookup.await_count, 2)
        self.assertFalse(first.json()["cache_hit"])
        self.assertTrue(cached.json()["cache_hit"])
        self.assertEqual(cached.json()["product_name"], "FIRST SYNTHETIC RESULT")
        self.assertFalse(refreshed_response.json()["cache_hit"])
        self.assertEqual(
            refreshed_response.json()["product_name"],
            "UPDATED SYNTHETIC RESULT",
        )


if __name__ == "__main__":
    unittest.main()
