"""Rule-based plausibility review ("common sense" checks) of a rubric assessment.

This agent never changes a score. It flags what a human should still look at.
"""

from typing import List

from schemas.product import Pillar
from schemas.rubric import PlausibilityCheck, PlausibilityReport
from schemas.scoring import ScoreReport
from scoring.rubrics import (
    ECO_SCORE_POINTS,
    FUNGICIDE_CODES,
    FUNGICIDE_NAMES,
    RubricInput,
    _is_organic,
    extract_additive_codes,
)

NON_FOOD_MARKERS = ("zigarett", "tabak", "tobacco", "cigarette", "kosmetik", "cosmetic")
PACKAGING_WORDS = ("verpackung", "stück", "stueck", "beutel", " pcs", "klebefläche")
DIVERGENCE_THRESHOLD = 40.0
HIGH_ESTIMATE_THRESHOLD = 90.0


def _check(id_: str, ok: bool, ok_text: str, problem_text: str, level: str = "warnung") -> PlausibilityCheck:
    return PlausibilityCheck(
        id=id_,
        status="ok" if ok else level,
        detail=ok_text if ok else problem_text,
    )


def _readable(text: str) -> bool:
    stripped = "".join(text.split())
    if not stripped:
        return True
    letters = sum(char.isalpha() for char in stripped)
    lowered = text.lower()
    return letters / len(stripped) >= 0.7 and not any(w in lowered for w in PACKAGING_WORDS)


def check_plausibility(
    data: RubricInput,
    report: ScoreReport,
    categories: List[str],
    placeholders: List[Pillar],
) -> PlausibilityReport:
    checks: List[PlausibilityCheck] = []

    category_text = " ".join(categories).lower()
    checks.append(
        _check(
            "kategorie_passt",
            not any(marker in category_text for marker in NON_FOOD_MARKERS),
            "Katalogkategorien passen zu einem Lebensmittel.",
            "Die Katalogkategorien deuten nicht auf ein Lebensmittel hin; "
            "die Lebensmittelrubrik ist hier vermutlich nicht anwendbar.",
        )
    )
    checks.append(
        _check(
            "zutaten_lesbar",
            _readable(data.ingredients_text),
            "Zutatenliste wirkt sauber erfasst." if data.ingredients_text.strip()
            else "Keine Zutatenliste vorhanden; die Säule bleibt offen.",
            "Die Zutatenliste enthält Verpackungs- oder Sonderzeichentext und ist "
            "vermutlich fehlerhaft erfasst.",
        )
    )

    codes = set(extract_additive_codes(data.ingredients_text))
    has_fungicide = bool(codes & FUNGICIDE_CODES) or any(
        name in data.ingredients_text.lower() for name in FUNGICIDE_NAMES
    )
    has_organic = any(_is_organic(label) for label in data.labels)
    checks.append(
        _check(
            "bio_widerspruch",
            not (has_fungicide and has_organic),
            "Kein Widerspruch zwischen Bio-Kennzeichnung und Zutaten.",
            "Bio-Kennzeichnung und deklarierte Fungizide passen nicht zusammen; "
            "Katalogdaten prüfen.",
        )
    )
    if has_organic:
        checks.append(
            PlausibilityCheck(
                id="siegel_ungeprueft",
                status="hinweis",
                detail="Bio-Kennzeichnung stammt aus dem Katalog und wurde nicht "
                "gegen das Zertifizierer-Register geprüft.",
            )
        )

    grade = (data.environment_score_grade or "").strip().lower()
    ingredients = report.pillar_scores[Pillar.INGREDIENTS_MATERIALS].score
    if grade in ECO_SCORE_POINTS and ingredients is not None:
        gap = abs(ingredients - ECO_SCORE_POINTS[grade])
        checks.append(
            _check(
                "eco_score_abweichung",
                gap <= DIVERGENCE_THRESHOLD,
                "Inhaltsstoff- und Umweltwert liegen nicht extrem auseinander.",
                f"Inhaltsstoffwert und Eco-Score weichen um {gap:g} Punkte ab; "
                "ungewöhnlich, bitte prüfen.",
                level="hinweis",
            )
        )

    if placeholders:
        names = ", ".join(pillar.value for pillar in placeholders)
        checks.append(
            PlausibilityCheck(
                id="platzhalter",
                status="hinweis",
                detail=f"Der Gesamtwert enthält neutrale Platzhalter ({names}); "
                "er zeigt die Lage nur grob.",
            )
        )

    score = report.overall_score if report.overall_score is not None else report.provisional_score
    checks.append(
        _check(
            "hoher_wert_nur_schaetzung",
            not (score is not None and score >= HIGH_ESTIMATE_THRESHOLD),
            "Kein auffällig hoher Wert aus reinen Schätzungen.",
            "Sehr hoher Wert, der ausschließlich auf Schätzungen beruht.",
        )
    )

    warnings = sum(check.status == "warnung" for check in checks)
    notes = sum(check.status == "hinweis" for check in checks)
    if warnings:
        verdict = f"{warnings} Auffälligkeit(en): bitte menschlich prüfen."
    elif notes:
        verdict = f"Unauffällig, {notes} Hinweis(e) zur Datenlage; keine menschliche Prüfung zwingend."
    else:
        verdict = "Unauffällig."
    return PlausibilityReport(
        verdict=verdict,
        human_review_required=warnings > 0,
        checks=checks,
    )
