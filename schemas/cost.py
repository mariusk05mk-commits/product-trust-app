"""Cost-per-use request and response models."""

from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from schemas.product import DataStatus, Evidence

MAX_AMOUNT = Decimal("1000000")


class CostPerUseRequest(BaseModel):
    purchase_price: Optional[Decimal] = Field(default=None, ge=0, le=MAX_AMOUNT)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    usage_unit_label: str
    price_status: DataStatus = DataStatus.UNKNOWN
    price_evidence: List[Evidence] = Field(default_factory=list)
    price_estimation_basis: Optional[str] = None
    usage_units: Optional[Decimal] = Field(default=None, gt=0, le=MAX_AMOUNT)
    usage_status: DataStatus = DataStatus.UNKNOWN
    usage_evidence: List[Evidence] = Field(default_factory=list)
    usage_estimation_basis: Optional[str] = None

    @field_validator("usage_unit_label")
    @classmethod
    def normalize_usage_unit_label(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("Usage unit label must not be blank.")
        return normalized

    @model_validator(mode="after")
    def validate_cost_inputs(self) -> "CostPerUseRequest":
        self._validate_input(
            "purchase price",
            self.purchase_price,
            self.price_status,
            self.price_evidence,
            self.price_estimation_basis,
        )
        self._validate_input(
            "usage units",
            self.usage_units,
            self.usage_status,
            self.usage_evidence,
            self.usage_estimation_basis,
        )
        return self

    @staticmethod
    def _validate_input(
        name: str,
        value: Optional[Decimal],
        status: DataStatus,
        evidence: List[Evidence],
        estimation_basis: Optional[str],
    ) -> None:
        if status == DataStatus.UNKNOWN:
            if value is not None or estimation_basis is not None:
                raise ValueError(f"Unknown {name} cannot have a value or estimation basis.")
        elif value is None:
            raise ValueError(f"{status.value.capitalize()} {name} must include a value.")
        elif status == DataStatus.DOCUMENTED:
            if not evidence:
                raise ValueError(f"Documented {name} must include source-backed evidence.")
            if estimation_basis is not None:
                raise ValueError(f"Documented {name} cannot include an estimation basis.")
        elif not estimation_basis or not estimation_basis.strip():
            raise ValueError(f"Estimated {name} must include its estimation basis.")


class CostPerUseResult(BaseModel):
    purchase_price: Optional[Decimal]
    currency: str
    usage_unit_label: str
    price_status: DataStatus
    price_evidence: List[Evidence]
    price_estimation_basis: Optional[str]
    usage_units: Optional[Decimal]
    usage_status: DataStatus
    usage_evidence: List[Evidence]
    usage_estimation_basis: Optional[str]
    data_status: DataStatus
    cost_per_use: Optional[float]
