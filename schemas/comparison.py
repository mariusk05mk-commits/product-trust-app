"""Request and response models for fair product comparisons."""

from typing import List, Optional

from pydantic import BaseModel, Field, model_validator

from schemas.cost import CostPerUseRequest
from schemas.product import DataStatus, ProductEvaluation


class ComparisonItem(BaseModel):
    evaluation: ProductEvaluation
    cost: CostPerUseRequest


class ComparisonRequest(BaseModel):
    items: List[ComparisonItem] = Field(max_length=20)

    @model_validator(mode="after")
    def validate_comparison_items(self) -> "ComparisonRequest":
        if len(self.items) < 2:
            raise ValueError("A comparison requires at least 2 products.")

        product_ids = [item.evaluation.product.product_id for item in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("Product IDs in a comparison must be unique.")

        groups = {
            item.evaluation.product.comparison_group for item in self.items
        }
        if len(groups) != 1:
            raise ValueError("All products in a comparison must share a comparison group.")

        currencies = {item.cost.currency for item in self.items}
        if len(currencies) != 1:
            raise ValueError("All products in a comparison must use the same currency.")

        usage_units = {item.cost.usage_unit_label for item in self.items}
        if len(usage_units) != 1:
            raise ValueError(
                "All products in a comparison must use the same usage unit label."
            )
        return self


class ItemResult(BaseModel):
    product_id: str
    quality_score: Optional[float]
    quality_status: DataStatus
    cost_per_use: Optional[float]
    cost_status: DataStatus
    relative_cost: Optional[float]
    index_value: Optional[float]
    index_status: DataStatus
    reason: Optional[str]
    below_quality_floor: bool
    rank: Optional[int]
    needs_human_review: bool
    review_reasons: List[str]


class ComparisonReport(BaseModel):
    comparison_group: str
    usage_unit_label: str
    currency: str
    benchmark_cost_per_use: Optional[float]
    benchmark_status: DataStatus
    benchmark_product_count: int
    benchmark_method: str
    benchmark_warning: Optional[str]
    exponent: float
    min_quality: float
    formula: str
    items: List[ItemResult]
