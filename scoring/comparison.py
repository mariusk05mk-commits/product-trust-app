"""Benchmark-normalized product comparison."""

from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Tuple

from schemas.comparison import (
    ComparisonReport,
    ComparisonRequest,
    ItemResult,
)
from schemas.cost import CostPerUseResult
from schemas.product import DataStatus
from schemas.scoring import ScoreReport
from scoring.calculator import calculate_score
from scoring.cost_per_use import calculate_cost_per_use
from scoring.source_review import apply_source_review

PLI_EXPONENT = Decimal("0.6")
MIN_QUALITY_FOR_INDEX = Decimal("30")
MIN_BENCHMARK_PRODUCTS_FOR_CONFIDENCE = 5

BENCHMARK_METHOD = "median of cost per use of the compared products"
BENCHMARK_WARNING = (
    "Benchmark is based on fewer than 5 products; treat the comparison as indicative."
)
FORMULA = "PLI = Q / (CPU / CPU_benchmark) ^ 0.6"
INSUFFICIENT_BENCHMARK_REASON = (
    "A benchmark needs at least 2 products with known cost per use."
)


def _median(values: List[Decimal]) -> Decimal:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / Decimal("2")


def compare_products(request: ComparisonRequest) -> ComparisonReport:
    """Compare products by quality relative to their same-group cost benchmark."""
    processed: List[
        Tuple[ScoreReport, CostPerUseResult, Optional[Decimal]]
    ] = []
    benchmark_values: List[Decimal] = []
    benchmark_is_estimated = False

    for item in request.items:
        quality, _ = apply_source_review(
            item.evaluation,
            calculate_score(item.evaluation),
        )
        cost = calculate_cost_per_use(item.cost)
        cpu = (
            Decimal(str(cost.cost_per_use))
            if cost.cost_per_use is not None
            else None
        )
        processed.append((quality, cost, cpu))
        if cpu is not None and cpu > 0:
            benchmark_values.append(cpu)
            benchmark_is_estimated = (
                benchmark_is_estimated or cost.data_status == DataStatus.ESTIMATED
            )

    benchmark_product_count = len(benchmark_values)
    benchmark_cost = (
        _median(benchmark_values)
        if benchmark_product_count >= 2
        else None
    )
    benchmark_status = (
        DataStatus.UNKNOWN
        if benchmark_cost is None
        else (
            DataStatus.ESTIMATED
            if benchmark_is_estimated
            else DataStatus.DOCUMENTED
        )
    )

    item_results: List[ItemResult] = []
    exact_indices: List[Optional[Decimal]] = []
    for item, (quality, cost, cpu) in zip(request.items, processed):
        quality_score = quality.overall_score
        quality_value = (
            Decimal(str(quality_score)) if quality_score is not None else None
        )
        below_quality_floor = (
            quality_value is not None and quality_value < MIN_QUALITY_FOR_INDEX
        )
        relative_cost = (
            cpu / benchmark_cost
            if cpu is not None and benchmark_cost is not None
            else None
        )

        reason = None
        index_value = None
        exact_index = None
        if quality_value is None or quality.overall_status == DataStatus.UNKNOWN:
            reason = "A complete quality score is required."
        elif cpu is None or cost.data_status == DataStatus.UNKNOWN:
            reason = "A known cost per use is required."
        elif cpu == 0:
            reason = "The ratio is undefined when cost per use is zero."
        elif below_quality_floor:
            reason = (
                "Quality score is below the minimum of 30; no index is reported."
            )
        elif benchmark_cost is None:
            reason = INSUFFICIENT_BENCHMARK_REASON
        else:
            exact_index = (
                quality_value / (relative_cost ** PLI_EXPONENT)
            ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            index_value = float(exact_index)

        needs_human_review = quality.needs_human_review
        review_reasons = list(quality.review_reasons)
        if cost.data_status == DataStatus.ESTIMATED:
            needs_human_review = True
            review_reasons.append("cost_per_use: value is an estimate")
        if (
            exact_index is not None
            and benchmark_status == DataStatus.ESTIMATED
        ):
            needs_human_review = True
            benchmark_reason = "benchmark: depends on an estimated cost per use"
            if benchmark_reason not in review_reasons:
                review_reasons.append(benchmark_reason)

        index_status = (
            DataStatus.UNKNOWN
            if exact_index is None
            else (
                DataStatus.ESTIMATED
                if quality.overall_status == DataStatus.ESTIMATED
                or cost.data_status == DataStatus.ESTIMATED
                or benchmark_status == DataStatus.ESTIMATED
                else DataStatus.DOCUMENTED
            )
        )
        item_results.append(
            ItemResult(
                product_id=item.evaluation.product.product_id,
                quality_score=quality_score,
                quality_status=quality.overall_status,
                cost_per_use=cost.cost_per_use,
                cost_status=cost.data_status,
                relative_cost=float(relative_cost) if relative_cost is not None else None,
                index_value=index_value,
                index_status=index_status,
                reason=reason,
                below_quality_floor=below_quality_floor,
                rank=None,
                needs_human_review=needs_human_review,
                review_reasons=review_reasons,
            )
        )
        exact_indices.append(exact_index)

    ranked_values = sorted(
        (value for value in exact_indices if value is not None),
        reverse=True,
    )
    for item_result, value in zip(
        (result for result in item_results if result.index_value is not None),
        (value for value in exact_indices if value is not None),
    ):
        item_result.rank = 1 + sum(ranked > value for ranked in ranked_values)

    return ComparisonReport(
        comparison_group=request.items[0].evaluation.product.comparison_group,
        usage_unit_label=request.items[0].cost.usage_unit_label,
        currency=request.items[0].cost.currency,
        benchmark_cost_per_use=float(benchmark_cost) if benchmark_cost is not None else None,
        benchmark_status=benchmark_status,
        benchmark_product_count=benchmark_product_count,
        benchmark_method=BENCHMARK_METHOD,
        benchmark_warning=(
            BENCHMARK_WARNING
            if benchmark_product_count < MIN_BENCHMARK_PRODUCTS_FOR_CONFIDENCE
            else None
        ),
        exponent=float(PLI_EXPONENT),
        min_quality=float(MIN_QUALITY_FOR_INDEX),
        formula=FORMULA,
        items=item_results,
    )
