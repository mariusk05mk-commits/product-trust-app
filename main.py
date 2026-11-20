"""FastAPI application entry point."""

from fastapi import FastAPI

from schemas.cost import CostPerUseRequest, CostPerUseResult
from schemas.product import ProductEvaluation
from schemas.scoring import (
    PricePerformanceReport,
    PricePerformanceRequest,
    ScoreReport,
)
from scoring.calculator import calculate_price_performance_index, calculate_score
from scoring.cost_per_use import calculate_cost_per_use

app = FastAPI(
    title="Product Trust API",
    description=(
        "Transparent product assessments. Scores use source-backed or explicitly "
        "estimated inputs supplied to the API."
    ),
    version="0.1.0",
)


@app.get("/health")
def health_check() -> dict:
    return {"status": "ok"}


@app.post("/scores", response_model=ScoreReport)
def score_product(evaluation: ProductEvaluation) -> ScoreReport:
    return calculate_score(evaluation)


@app.post("/cost-per-use", response_model=CostPerUseResult)
def cost_per_use(request: CostPerUseRequest) -> CostPerUseResult:
    return calculate_cost_per_use(request)


@app.post("/price-performance", response_model=PricePerformanceReport)
def price_performance(request: PricePerformanceRequest) -> PricePerformanceReport:
    quality = calculate_score(request.evaluation)
    cost = calculate_cost_per_use(request.cost)
    return PricePerformanceReport(
        quality=quality,
        cost_per_use=cost,
        price_performance_index=calculate_price_performance_index(quality, cost),
    )