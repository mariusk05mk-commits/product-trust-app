"""Normalized product lookup response from public product catalogs."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from schemas.product import ProductCategory


class NutrientValue(BaseModel):
    name: str
    amount: float
    unit: str


class ProductLookupResult(BaseModel):
    found: bool
    barcode: str
    category: ProductCategory
    provider_name: str
    source_url: Optional[str]
    license_notice: str
    product_name: Optional[str] = None
    brand: Optional[str] = None
    categories: List[str] = Field(default_factory=list)
    labels: List[str] = Field(default_factory=list)
    ingredients_text: Optional[str] = None
    nutrition_score_grade: Optional[str] = None
    environment_score_grade: Optional[str] = None
    nutrition_values: List[NutrientValue] = Field(default_factory=list)
    nutrition_basis: Optional[str] = None
    providers_checked: List[str] = Field(default_factory=list)
    cache_hit: bool = False
    local_record: bool = False
    cached_at: Optional[datetime] = None
    cache_expires_at: Optional[datetime] = None
