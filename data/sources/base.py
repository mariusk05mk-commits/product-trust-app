"""Contracts for retrieving normalized product data from external sources."""

from typing import Optional, Protocol

from schemas.product import Product


class ProductSource(Protocol):
    """Interface implemented by a product data provider."""

    def get_product_by_barcode(self, barcode: str) -> Optional[Product]:
        """Return the matching product, or None if this source has no match."""
