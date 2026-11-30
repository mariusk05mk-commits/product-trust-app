"""Rank similar products with the same rubric and flag sustainability/price hints."""

from typing import Any, Dict, List, Optional

from schemas.product import Pillar, Product, ProductCategory, ProductEvaluation
from schemas.rubric import AlternativeItem, PriceInfo
from scoring.calculator import calculate_score
from scoring.rubrics import RubricInput, assess_all_pillars

BETTER_BY_POINTS = 5.0
MAX_ALTERNATIVES = 8


def _slug(value: str) -> str:
    return "".join(char if char.isalnum() else "-" for char in value.lower()).strip("-")[:80] or "produkt"


def score_candidate(candidate: Dict[str, Any]) -> Optional[AlternativeItem]:
    labels = candidate.get("labels_tags")
    data = RubricInput(
        ingredients_text=candidate.get("ingredients_text") or "",
        labels=[tag for tag in labels if isinstance(tag, str)] if isinstance(labels, list) else [],
        environment_score_grade=candidate.get("ecoscore_grade"),
    )
    full = assess_all_pillars(ProductCategory.FOOD, data)
    name = candidate["product_name"].strip()
    product = Product(
        product_id=candidate["code"],
        name=name[:200],
        category=ProductCategory.FOOD,
        comparison_group=_slug(name),
    )
    report = calculate_score(ProductEvaluation(product=product, assessments=full.assessments))
    score = report.overall_score if report.overall_score is not None else report.provisional_score
    status = (
        report.overall_status.value
        if report.overall_score is not None
        else report.provisional_status.value
    )
    brand = candidate.get("brands")
    return AlternativeItem(
        barcode=candidate["code"],
        name=name[:200],
        brand=brand.strip()[:200] if isinstance(brand, str) and brand.strip() else None,
        score=score,
        score_status=status,
        pillar_scores={
            pillar.value: item.score for pillar, item in report.pillar_scores.items()
        },
        source_url=f"https://world.openfoodfacts.org/product/{candidate['code']}",
    )


def rank_alternatives(
    current_score: Optional[float],
    current_price: Optional[PriceInfo],
    items: List[AlternativeItem],
    prices: Dict[str, Optional[PriceInfo]],
) -> List[AlternativeItem]:
    ranked: List[AlternativeItem] = []
    for item in items:
        price = prices.get(item.barcode)
        cheaper = None
        if (
            price is not None
            and current_price is not None
            and price.currency == current_price.currency
        ):
            cheaper = price.amount < current_price.amount
        ranked.append(
            item.model_copy(
                update={
                    "price": price,
                    "cheaper": cheaper,
                    "more_sustainable": (
                        current_score is not None
                        and item.score is not None
                        and item.score >= current_score + BETTER_BY_POINTS
                    ),
                }
            )
        )
    ranked.sort(key=lambda item: (item.score is None, -(item.score or 0.0)))
    return ranked[:MAX_ALTERNATIVES]
