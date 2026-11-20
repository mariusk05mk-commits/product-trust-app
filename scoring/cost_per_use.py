"""Deterministic cost-per-use calculation."""

from decimal import Decimal, ROUND_HALF_UP

from schemas.cost import CostPerUseRequest, CostPerUseResult
from schemas.product import DataStatus


def calculate_cost_per_use(request: CostPerUseRequest) -> CostPerUseResult:
    """Divide known purchase price by known usage units; unknowns stay empty."""
    cost = None
    if request.purchase_price is not None and request.usage_units is not None:
        cost = float(
            (request.purchase_price / request.usage_units).quantize(
                Decimal("0.0001"),
                rounding=ROUND_HALF_UP,
            )
        )

    data_status = DataStatus.UNKNOWN
    if cost is not None:
        data_status = (
            DataStatus.ESTIMATED
            if DataStatus.ESTIMATED in (request.price_status, request.usage_status)
            else DataStatus.DOCUMENTED
        )

    return CostPerUseResult(
        purchase_price=request.purchase_price,
        currency=request.currency,
        usage_unit_label=request.usage_unit_label,
        price_status=request.price_status,
        price_evidence=request.price_evidence,
        price_estimation_basis=request.price_estimation_basis,
        usage_units=request.usage_units,
        usage_status=request.usage_status,
        usage_evidence=request.usage_evidence,
        usage_estimation_basis=request.usage_estimation_basis,
        data_status=data_status,
        cost_per_use=cost,
    )
