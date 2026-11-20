"""FastAPI application entry point."""

from fastapi import FastAPI

from schemas.comparison import ComparisonReport, ComparisonRequest
from schemas.cost import CostPerUseRequest, CostPerUseResult
from schemas.product import ProductEvaluation
from schemas.scoring import ScoreReport
from scoring.calculator import calculate_score
from scoring.comparison import compare_products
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


@app.post("/comparisons", response_model=ComparisonReport)
def compare(request: ComparisonRequest) -> ComparisonReport:
    return compare_products(request)