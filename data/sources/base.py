"""Contracts for retrieving normalized product data from external sources."""

from typing import Optional, Protocol

from schemas.product import Product


class ProductSource(Protocol):
    """Interface implemented by a product data provider."""

    def get_product(self, product_id: str) -> Optional[Product]:
        """Return a product from this source, or None if it is not found."""
