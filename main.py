"""FastAPI application entry point."""

from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException, Path as ApiPath, Query
from fastapi.responses import FileResponse

from data.audit_store import (
    get_open_review_queue,
    record_assessment_run,
    record_source_verification,
)
from data.catalog_store import (
    cache_product_lookup,
    get_cached_product_lookup,
    get_local_product_profile,
    save_local_product_profile,
)
from data.research_store import (
    cache_product_research,
    get_cached_product_research,
)
from data.sources.open_facts import (
    ProductLookupError,
    lookup_product_by_barcode,
)
from data.sources.research_registry import get_research_sources
from data.sources.verification import verify_source_metadata
from schemas.catalog import ProductLookupResult
from schemas.comparison import ComparisonReport, ComparisonRequest
from schemas.cost import CostPerUseRequest, CostPerUseResult
from schemas.governance import ReviewQueueItem, SourceVerificationReport
from schemas.product import ProductCategory, ProductEvaluation, SourceReference
from schemas.rubric import (
    AlternativesRequest,
    AlternativesResponse,
    PriceInfo,
    RubricAssessmentRequest,
    RubricAssessmentResponse,
)
from schemas.research import (
    ProductResearchReport,
    ProductResearchRequest,
    ResearchSourceInfo,
)
from schemas.scoring import ScoreReport
from agents.orchestrator import run_product_research
from agents.summarizer import summarize_research
from scoring.calculator import calculate_score
from scoring.comparison import compare_products
from scoring.cost_per_use import calculate_cost_per_use
from scoring.alternatives import rank_alternatives, score_candidate
from scoring.plausibility import check_plausibility
from scoring.rubrics import RUBRIC_VERSION, RubricInput, assess_all_pillars
from data.sources.alternatives import (
    TIMEOUT_SECONDS as ALTERNATIVES_TIMEOUT,
    candidate_category_tags,
    fetch_prices,
    search_similar_products,
)
import httpx
from scoring.source_review import apply_source_review

app = FastAPI(
    title="Product Trust API",
    description=(
        "Transparent product assessments. Scores use source-backed or explicitly "
        "estimated inputs supplied to the API."
    ),
    version="0.1.0",
)
DEMO_PAGE = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", include_in_schema=False)
def demo_home() -> FileResponse:
    return FileResponse(DEMO_PAGE)


@app.get("/health")
def health_check() -> dict:
    return {"status": "ok"}


@app.get("/api/products/lookup/{barcode}", response_model=ProductLookupResult)
async def product_lookup(
    barcode: str = ApiPath(pattern=r"^(?:\d{8}|\d{12,14})$"),
    category: ProductCategory = Query(default=ProductCategory.FOOD),
    refresh: bool = Query(default=False),
) -> ProductLookupResult:
    if not refresh:
        cached = get_cached_product_lookup(barcode, category)
        if cached is not None and cached.found:
            return cached
        local_profile = get_local_product_profile(barcode, category)
        if local_profile is not None:
            return local_profile
        if cached is not None:
            return cached

    try:
        result = await lookup_product_by_barcode(barcode, category)
    except ProductLookupError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    cached_result = cache_product_lookup(result)
    if cached_result.found:
        return cached_result
    return get_local_product_profile(barcode, category) or cached_result


@app.post("/api/research", response_model=ProductResearchReport)
async def research_product(
    request: ProductResearchRequest,
    refresh: bool = Query(default=False),
) -> ProductResearchReport:
    if not refresh:
        cached = get_cached_product_research(request.product)
        if cached is not None:
            if cached.zusammenfassung is None:
                summarized = await summarize_research(request.product, cached)
                return cache_product_research(request.product, summarized).model_copy(
                    update={"cache_hit": True}
                )
            return cached
    report = await run_product_research(request.product)
    return cache_product_research(request.product, report)


@app.get("/api/research/sources", response_model=List[ResearchSourceInfo])
def research_sources() -> List[ResearchSourceInfo]:
    return get_research_sources()


def _score_and_record(evaluation: ProductEvaluation) -> ScoreReport:
    report, verifications = apply_source_review(
        evaluation,
        calculate_score(evaluation),
    )
    for _, source, verification in verifications:
        record_source_verification(source, verification)
    record_assessment_run(
        evaluation.product.product_id,
        evaluation.model_dump_json(),
        report.model_dump_json(),
        report.needs_human_review,
        report.review_reasons,
    )
    save_local_product_profile(evaluation.product)
    return report


@app.post("/scores", response_model=ScoreReport)
def score_product(evaluation: ProductEvaluation) -> ScoreReport:
    return _score_and_record(evaluation)


def _rubric_input(request: RubricAssessmentRequest) -> RubricInput:
    return RubricInput(
        ingredients_text=request.ingredients_text or "",
        additives=request.additives,
        labels=request.labels,
        environment_score_grade=request.environment_score_grade,
    )


@app.post("/api/rubric-assessment", response_model=RubricAssessmentResponse)
def rubric_assessment(request: RubricAssessmentRequest) -> RubricAssessmentResponse:
    data = _rubric_input(request)
    full = assess_all_pillars(request.product.category, data)
    evaluation = ProductEvaluation(product=request.product, assessments=full.assessments)
    report = _score_and_record(evaluation)
    plausibility = (
        check_plausibility(data, report, request.categories, full.placeholders)
        if full.applicable
        else None
    )
    return RubricAssessmentResponse(
        applicable=full.applicable,
        note=full.note,
        rubric_version=RUBRIC_VERSION,
        report=report,
        plausibility=plausibility,
        pillar_quality=full.quality,
    )


@app.post("/api/alternatives", response_model=AlternativesResponse)
async def alternatives(request: AlternativesRequest) -> AlternativesResponse:
    data = _rubric_input(request)
    full = assess_all_pillars(request.product.category, data)
    notes = [
        "Alternativen stammen aus Open Food Facts und werden mit derselben "
        "Schätz-Rubrik bewertet; Preise sind Community-Angaben und gelten pro "
        "Packung, Packungsgrößen können abweichen."
    ]
    if not full.applicable:
        return AlternativesResponse(
            current_score=None, current_price=None, category_used=None, items=[], notes=[full.note]
        )
    current = calculate_score(
        ProductEvaluation(product=request.product, assessments=full.assessments)
    )
    current_score = (
        current.overall_score if current.overall_score is not None else current.provisional_score
    )
    current_price = (
        PriceInfo(
            amount=float(request.price),
            currency=request.currency.upper(),
            source="Eigene Eingabe",
        )
        if request.price is not None
        else None
    )

    tags = candidate_category_tags(request.categories)
    if not tags:
        notes.append("Keine ausreichend spezifische Kategorie für eine Suche gefunden.")
        return AlternativesResponse(
            current_score=current_score, current_price=current_price,
            category_used=None, items=[], notes=notes,
        )

    candidates: list = []
    used_tag = None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(ALTERNATIVES_TIMEOUT)) as client:
            for tag in tags:
                try:
                    candidates = await search_similar_products(client, tag, request.barcode)
                except (httpx.HTTPError, ValueError):
                    continue
                if len(candidates) >= 3:
                    used_tag = tag
                    break
            scored = [item for item in (score_candidate(c) for c in candidates) if item]
            prices = (
                await fetch_prices(client, [i.barcode for i in scored], request.currency.upper())
                if scored
                else {}
            )
    except httpx.HTTPError:
        notes.append("Die Produktsuche ist gerade nicht erreichbar.")
        scored, prices = [], {}

    if not scored:
        notes.append("Keine ähnlichen Produkte gefunden.")
    items = rank_alternatives(current_score, current_price, scored, prices)
    if items and not any(item.price for item in items):
        notes.append("Für diese Alternativen liegen keine Preise vor; Preis selbst eintragen.")
    return AlternativesResponse(
        current_score=current_score,
        current_price=current_price,
        category_used=used_tag,
        items=items,
        notes=notes,
    )


@app.post("/cost-per-use", response_model=CostPerUseResult)
def cost_per_use(request: CostPerUseRequest) -> CostPerUseResult:
    return calculate_cost_per_use(request)


@app.post("/comparisons", response_model=ComparisonReport)
def compare(request: ComparisonRequest) -> ComparisonReport:
    report = compare_products(request)
    results_by_product = {result.product_id: result for result in report.items}
    for item in request.items:
        product_id = item.evaluation.product.product_id
        result = results_by_product[product_id]
        for assessment in item.evaluation.assessments:
            for evidence in assessment.evidence + assessment.contradicting_evidence:
                verification = verify_source_metadata(evidence.source)
                record_source_verification(evidence.source, verification)
        record_assessment_run(
            product_id,
            item.evaluation.model_dump_json(),
            result.model_dump_json(),
            result.needs_human_review,
            result.review_reasons,
        )
        save_local_product_profile(item.evaluation.product)
    return report


@app.post("/sources/verify", response_model=SourceVerificationReport)
def verify_source(source: SourceReference) -> SourceVerificationReport:
    report = verify_source_metadata(source)
    record_source_verification(source, report)
    return report


@app.get("/review-queue", response_model=List[ReviewQueueItem])
def review_queue() -> List[ReviewQueueItem]:
    return get_open_review_queue()