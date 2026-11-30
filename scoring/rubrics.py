"""Transparent working-assumption rubrics. Not an empirically validated standard.

Every number below is a documented assumption of this methodology, not a
finding. Results are always marked as estimates and queued for human review.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from schemas.product import DataStatus, Pillar, PillarAssessment, ProductCategory
from schemas.rubric import PillarQuality

RUBRIC_VERSION = "food-rubric-v1"

# Post-harvest fungicides named on labels (E230-E233: biphenyl, OPP, SOPP, TBZ).
FUNGICIDE_NAMES = (
    "imazalil",
    "thiabendazol",
    "pirimetanil",
    "orthophenylphenol",
    "ortho-phenylphenol",
    "biphenyl",
)
FUNGICIDE_CODES = {"E230", "E231", "E232", "E233"}
# Surface waxes and glazing agents (beeswax, candelilla, carnauba, shellac, ...).
WAX_CODES = {"E901", "E902", "E903", "E904", "E905", "E912", "E914"}

ECO_SCORE_POINTS = {"a": 90.0, "b": 75.0, "c": 55.0, "d": 35.0, "e": 15.0}

_ADDITIVE_PATTERN = re.compile(r"\bE[\s-]?(\d{3,4})[a-z]?\b", re.IGNORECASE)

BASE_INGREDIENTS = 70.0
FUNGICIDE_PENALTY = 15.0
WAX_PENALTY = 3.0
OTHER_ADDITIVE_PENALTY = 5.0

BASE_SEALS = 40.0
ORGANIC_BONUS = 45.0
FAIRTRADE_BONUS = 10.0


@dataclass
class RubricInput:
    ingredients_text: str = ""
    additives: List[str] = field(default_factory=list)
    labels: List[str] = field(default_factory=list)
    environment_score_grade: Optional[str] = None


def extract_additive_codes(text: str) -> List[str]:
    """Return normalized E-numbers such as 'E904' found in free text."""
    return sorted({f"E{match.group(1)}" for match in _ADDITIVE_PATTERN.finditer(text)})


def _is_organic(label: str) -> bool:
    label = label.lower()
    return (
        "organic" in label
        or "biologique" in label
        or "ecologico" in label
        or label.endswith(":bio")
        or label.endswith("-bio")
    )


def _is_fairtrade(label: str) -> bool:
    label = label.lower()
    return "fairtrade" in label or "fair-trade" in label


def assess_ingredients(data: RubricInput) -> PillarAssessment:
    if not data.ingredients_text.strip():
        return PillarAssessment(pillar=Pillar.INGREDIENTS_MATERIALS)

    text = data.ingredients_text.lower()
    codes = set(extract_additive_codes(data.ingredients_text))
    for additive in data.additives:
        codes.update(extract_additive_codes(additive))

    fungicides = sorted(
        {name for name in FUNGICIDE_NAMES if name in text}
        | {code for code in codes if code in FUNGICIDE_CODES}
    )
    waxes = sorted(code for code in codes if code in WAX_CODES)
    other_additives = sorted(codes - FUNGICIDE_CODES - WAX_CODES)

    score = BASE_INGREDIENTS
    steps = [
        f"Ausgangswert {BASE_INGREDIENTS:g} (Arbeitsannahme; "
        "sagt nichts über den Verarbeitungsgrad aus)"
    ]
    if fungicides:
        score -= FUNGICIDE_PENALTY
        steps.append(
            f"Fungizid/Konservierung auf der Oberfläche deklariert "
            f"({', '.join(fungicides)}): -{FUNGICIDE_PENALTY:g}"
        )
    if waxes:
        score -= WAX_PENALTY
        steps.append(f"Oberflächenwachs/Überzug deklariert ({', '.join(waxes)}): -{WAX_PENALTY:g}")
    if other_additives:
        score -= OTHER_ADDITIVE_PENALTY
        steps.append(
            f"Weitere Zusatzstoffe deklariert ({', '.join(other_additives)}): "
            f"-{OTHER_ADDITIVE_PENALTY:g}"
        )
    if len(steps) == 1:
        steps.append("Keine auffälligen Zusatzstoffe in der Zutatenliste erkannt: ±0")

    return PillarAssessment(
        pillar=Pillar.INGREDIENTS_MATERIALS,
        status=DataStatus.ESTIMATED,
        score=max(0.0, min(100.0, score)),
        summary="Regelbasierte Schätzung aus der deklarierten Zutatenliste.",
        estimation_basis=(
            "Zutatenliste aus einem Community-Katalog (nicht geprüft) und Regeln "
            f"{RUBRIC_VERSION}; die Regeln sind Arbeitsannahmen."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale="; ".join(steps),
    )


def assess_seals(data: RubricInput) -> PillarAssessment:
    labels = [label.strip() for label in data.labels if label.strip()]
    score = BASE_SEALS
    steps = [f"Ausgangswert {BASE_SEALS:g}: kein anerkanntes Nachhaltigkeitssiegel erkannt"]

    if any(_is_organic(label) for label in labels):
        score += ORGANIC_BONUS
        steps.append(f"Bio-Kennzeichnung im Katalog: +{ORGANIC_BONUS:g}")
    if any(_is_fairtrade(label) for label in labels):
        score += FAIRTRADE_BONUS
        steps.append(f"Fairtrade-Kennzeichnung im Katalog: +{FAIRTRADE_BONUS:g}")
    if not labels:
        steps.append("Katalog nennt keine Labels (kann unvollständig sein)")
    elif len(steps) == 1:
        steps.append(
            "Vorhandene Labels (z. B. Handelsklasse) zählen nicht als Nachhaltigkeitssiegel: ±0"
        )

    return PillarAssessment(
        pillar=Pillar.SEALS_CERTIFICATIONS,
        status=DataStatus.ESTIMATED,
        score=min(100.0, score),
        summary="Regelbasierte Schätzung aus den Labels im Katalog.",
        estimation_basis=(
            f"Labels aus einem Community-Katalog und Regeln {RUBRIC_VERSION}; "
            "Siegel wurden nicht gegen das Register des Zertifizierers geprüft."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale="; ".join(steps),
    )


def assess_environment(data: RubricInput) -> PillarAssessment:
    grade = (data.environment_score_grade or "").strip().lower()
    if grade not in ECO_SCORE_POINTS:
        return PillarAssessment(pillar=Pillar.PERFORMANCE_LCA)

    return PillarAssessment(
        pillar=Pillar.PERFORMANCE_LCA,
        status=DataStatus.ESTIMATED,
        score=ECO_SCORE_POINTS[grade],
        summary="Umweltklasse (Eco-Score) aus dem Katalog in Punkte umgerechnet.",
        estimation_basis=(
            "Eco-Score-Klasse aus einem Community-Katalog, Umrechnung A=90, B=75, "
            f"C=55, D=35, E=15 nach Regeln {RUBRIC_VERSION}."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale=f"Eco-Score-Klasse {grade.upper()} ergibt {ECO_SCORE_POINTS[grade]:g} Punkte",
    )


def assess_product(
    category: ProductCategory, data: RubricInput
) -> Tuple[bool, Optional[str], List[PillarAssessment]]:
    """Return (applicable, note, assessments). ESG has no automatic source."""
    if category != ProductCategory.FOOD:
        return (
            False,
            "Für diesen Produktbereich gibt es keine Bewertungsrubrik; "
            "eine Bewertung ist hier nicht möglich.",
            [],
        )
    assessments = [
        assess_ingredients(data),
        assess_seals(data),
        assess_environment(data),
    ]
    return True, None, assessments


PLACEHOLDER_SCORE = 50.0
ESG_FAIRTRADE_BONUS = 10.0


def assess_esg(data: RubricInput) -> PillarAssessment:
    """ESG has no company data source yet: neutral placeholder, adjusted only by labels."""
    score = PLACEHOLDER_SCORE
    steps = [
        f"Platzhalter {PLACEHOLDER_SCORE:g}: keine Unternehmensdaten angebunden "
        "(neutral, weder gut noch schlecht)"
    ]
    if any(_is_fairtrade(label) for label in data.labels):
        score += ESG_FAIRTRADE_BONUS
        steps.append(f"Fairtrade-Kennzeichnung im Katalog: +{ESG_FAIRTRADE_BONUS:g}")
    return PillarAssessment(
        pillar=Pillar.ESG,
        status=DataStatus.ESTIMATED,
        score=score,
        summary="Neutraler Platzhalter; es wurden keine Unternehmensdaten ausgewertet.",
        estimation_basis=(
            f"Regeln {RUBRIC_VERSION}: neutraler Platzhalter ohne Unternehmensquelle."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale="; ".join(steps),
        needs_human_review=True,
        review_reasons=["ESG ist ein Platzhalter ohne Unternehmensdaten"],
    )


def _placeholder_lca() -> PillarAssessment:
    return PillarAssessment(
        pillar=Pillar.PERFORMANCE_LCA,
        status=DataStatus.ESTIMATED,
        score=PLACEHOLDER_SCORE,
        summary="Neutraler Platzhalter; keine Umweltdaten im Katalog.",
        estimation_basis=(
            f"Regeln {RUBRIC_VERSION}: kein Eco-Score vorhanden, neutraler Platzhalter."
        ),
        rubric_version=RUBRIC_VERSION,
        scoring_rationale=(
            f"Platzhalter {PLACEHOLDER_SCORE:g}: keine Umweltdaten im Katalog"
        ),
        needs_human_review=True,
        review_reasons=["Leistung/LCA ist ein Platzhalter ohne Umweltdaten"],
    )


@dataclass
class FullAssessment:
    applicable: bool
    note: Optional[str]
    assessments: List[PillarAssessment]
    quality: Dict[Pillar, PillarQuality]
    placeholders: List[Pillar]


def assess_all_pillars(category: ProductCategory, data: RubricInput) -> FullAssessment:
    """Every pillar gets a value; thin data is shown through a quality level."""
    applicable, note, assessments = assess_product(category, data)
    if not applicable:
        return FullAssessment(False, note, [], {}, [])

    by_pillar = {item.pillar: item for item in assessments}
    placeholders: List[Pillar] = []
    quality: Dict[Pillar, PillarQuality] = {}

    ingredients = by_pillar[Pillar.INGREDIENTS_MATERIALS]
    if ingredients.status == DataStatus.UNKNOWN:
        quality[Pillar.INGREDIENTS_MATERIALS] = PillarQuality(
            level="gering", note="Keine Zutatenliste im Katalog; Säule bleibt offen."
        )
    else:
        quality[Pillar.INGREDIENTS_MATERIALS] = PillarQuality(
            level="mittel",
            note="Zutatenliste aus Community-Katalog, regelbasiert bewertet.",
        )
    quality[Pillar.SEALS_CERTIFICATIONS] = PillarQuality(
        level="mittel" if data.labels else "gering",
        note=(
            "Labels aus Community-Katalog, nicht gegen Register geprüft."
            if data.labels
            else "Katalog nennt keine Labels; kann unvollständig sein."
        ),
    )

    assessments = list(assessments)
    esg = assess_esg(data)
    assessments.append(esg)
    placeholders.append(Pillar.ESG)
    quality[Pillar.ESG] = PillarQuality(
        level="gering", note="Keine Unternehmensdaten angebunden; neutraler Platzhalter."
    )

    lca = by_pillar[Pillar.PERFORMANCE_LCA]
    if lca.status == DataStatus.UNKNOWN:
        assessments = [a for a in assessments if a.pillar != Pillar.PERFORMANCE_LCA]
        assessments.append(_placeholder_lca())
        placeholders.append(Pillar.PERFORMANCE_LCA)
        quality[Pillar.PERFORMANCE_LCA] = PillarQuality(
            level="gering", note="Kein Eco-Score im Katalog; neutraler Platzhalter."
        )
    else:
        quality[Pillar.PERFORMANCE_LCA] = PillarQuality(
            level="mittel", note="Eco-Score-Klasse aus Community-Katalog umgerechnet."
        )
    return FullAssessment(True, None, assessments, quality, placeholders)
