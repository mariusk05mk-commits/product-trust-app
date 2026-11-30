"""Transparent working-assumption rubrics. Not an empirically validated standard."""

from dataclasses import dataclass, field
from typing import List

from schemas.product import DataStatus, Pillar, PillarAssessment

RUBRIC_VERSION = "food-rubric-v1"

SURFACE_TREATMENTS = ("imazalil", "thiabendazol", "pirimetanil", "chlorpyrifos")
ORGANIC_LABELS = ("en:organic", "en:eu-organic", "de:bio", "en:bio")


@dataclass
class RubricInput:
    ingredients_text: str = ""
    additives: List[str] = field(default_factory=list)
    labels: List[str] = field(default_factory=list)


def assess_ingredients(data: RubricInput) -> PillarAssessment:
    if not data.ingredients_text.strip():
        return PillarAssessment(pillar=Pillar.INGREDIENTS_MATERIALS)  # unknown

    text = data.ingredients_text.lower()
    score = 70.0
    steps = ["Start: unverarbeitetes Lebensmittel = 70"]

    found = sorted({t for t in SURFACE_TREATMENTS if t in text})
    if found:
        score -= 15
        steps.append(f"Oberflaechenbehandlung deklariert ({', '.join(found)}): -15")
    if data.additives and not found:
        score -= 5
        steps.append("Zusatzstoffe deklariert: -5")

    return PillarAssessment(
        pillar=Pillar.INGREDIENTS_MATERIALS,
        status=DataStatus.ESTIMATED,
        score=max(0.0, min(100.0, score)),
        summary="Regelbasierte Schaetzung aus der deklarierten Zutatenliste.",
        estimation_basis=(
            "Zutatenliste aus Open Food Facts (Community-Daten) + Regeln "
            f"{RUBRIC_VERSION}; Regeln sind Arbeitsannahmen."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale="; ".join(steps),
    )


def assess_seals(data: RubricInput) -> PillarAssessment:
    if not data.labels:
        return PillarAssessment(pillar=Pillar.SEALS_CERTIFICATIONS)  # unknown

    labels = [l.lower() for l in data.labels]
    score = 40.0
    steps = ["Start: kein anerkanntes Nachhaltigkeitssiegel = 40"]
    if any(l in ORGANIC_LABELS for l in labels):
        score += 45
        steps.append("Bio-Siegel erkannt: +45")
    if not any(l in ORGANIC_LABELS for l in labels):
        steps.append("Handelsklasse/Qualitaetsklasse zaehlt nicht als Siegel: +/-0")

    return PillarAssessment(
        pillar=Pillar.SEALS_CERTIFICATIONS,
        status=DataStatus.ESTIMATED,
        score=min(100.0, score),
        summary="Regelbasierte Schaetzung aus den Labels im Katalog.",
        estimation_basis=(
            f"Labels aus Open Food Facts + Regeln {RUBRIC_VERSION}; "
            "Siegel nicht gegen das Original-Register geprueft."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale="; ".join(steps),
    )