"""Score global de vulnérabilité 0–100 — D-021 / D-022.

Ce module **ajoute** un score continu à côté du score historique
(`score = danger × classe_trajet ∈ {0,1,2,3,4,6,9}`). Il ne le remplace pas en
base : le score historique reste écrit dans `weather.risk_daily.score` et sert
d'archive pour la comparaison et le rapport.

Formule (documentée dans `docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md`) :

    R = rain_danger_score / 3          H = heat_danger_score / 3
    M = 1 − (1 − R)(1 − H)             danger météo, 0 → 1
    A = (temps_min − 1,0) / 119,2      accessibilité, 0 → 1
    S = 100 × M × (0,60 + 0,40 × A)    score global, 0 → 100

Propriétés garanties :

- `M = 0`  => `S = 0` (temps calme) ;
- `M = 1`  => `60 <= S <= 100` (plancher de vigilance : une ville n'est jamais à 0
  pendant une tempête) ;
- une donnée manquante ne vaut **jamais** 0 : `score_global` reste `NULL`.

Barème de couleurs (D-022) :

    vert   : S < 25          (aucun aléa, ou pluie faible et trajet < 45 min)
    jaune  : 25 <= S < 50    (pluie faible mais commune déjà isolée)
    orange : 50 <= S < 85    (aléa fort, ou aléa maximal jusqu'à 75 min)
    rouge  : S >= 85         (danger maximal ET plus de 75 min de trajet)
    gris   : NULL            (données manquantes)
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

# --- Constantes par défaut (surchargées par config/scoring_config.yaml) ---
ALPHA_DEFAUT = 0.40
PLANCHER_DEFAUT = 0.60
TEMPS_MIN_DEFAUT = 1.0
TEMPS_MAX_DEFAUT = 120.2
ARRONDI_DEFAUT = 2
BORNES_DEFAUT: dict[str, float] = {"jaune": 25.0, "orange": 50.0, "rouge": 85.0}

DANGER_MAX = 3.0
SCORE_MIN = 0.0
SCORE_MAX = 100.0


def est_manquant(valeur: Any) -> bool:
    """Vrai si la valeur est absente (None, NaN ou infini)."""
    if valeur is None:
        return True
    try:
        return math.isnan(float(valeur)) or math.isinf(float(valeur))
    except (TypeError, ValueError):
        return True


def normaliser_danger(
    rain_danger_score: Any,
    heat_danger_score: Any,
    *,
    mode: str = "strict",
) -> float | None:
    """`M = 1 − (1 − R)(1 − H)` — danger météo combiné dans [0, 1].

    Parameters
    ----------
    mode : "strict" (défaut)
        Si l'un des deux dangers est manquant, `M` vaut `None` : on ne masque
        jamais une indisponibilité par un zéro (règle du dépôt).
    mode : "partiel"
        Si un seul danger est disponible, `M` prend sa valeur ; la ligne doit
        alors être étiquetée `PARTIAL_WEATHER` par l'appelant.
    """
    rain_ok = not est_manquant(rain_danger_score)
    heat_ok = not est_manquant(heat_danger_score)

    if not rain_ok or not heat_ok:
        if mode == "partiel" and (rain_ok or heat_ok):
            disponible = rain_danger_score if rain_ok else heat_danger_score
            return _borner(float(disponible) / DANGER_MAX)
        if mode not in {"strict", "partiel"}:
            raise ValueError(f"mode inconnu : {mode!r}")
        return None

    r = _borner(float(rain_danger_score) / DANGER_MAX)
    h = _borner(float(heat_danger_score) / DANGER_MAX)
    return _borner(1.0 - (1.0 - r) * (1.0 - h))


def normaliser_accessibilite(
    temps_min: Any,
    *,
    temps_min_reference: float = TEMPS_MIN_DEFAUT,
    temps_max_reference: float = TEMPS_MAX_DEFAUT,
) -> float | None:
    """`A = (temps_min − 1,0) / (120,2 − 1,0)` — accessibilité dans [0, 1].

    Les bornes sont **figées** sur l'étendue réelle des temps ORS v2 de la
    région (`[1,0 ; 120,2] min`) : un futur recalcul ORS ne doit pas déplacer
    silencieusement tout le barème.
    """
    if est_manquant(temps_min):
        return None
    if temps_max_reference <= temps_min_reference:
        raise ValueError("bornes de temps incohérentes")
    a = (float(temps_min) - temps_min_reference) / (
        temps_max_reference - temps_min_reference
    )
    return _borner(a)


def score_global(
    m: Any,
    a: Any,
    *,
    alpha: float = ALPHA_DEFAUT,
    plancher: float = PLANCHER_DEFAUT,
    arrondi: int = ARRONDI_DEFAUT,
) -> float | None:
    """`S = 100 × M × (plancher + alpha × A)`, arrondi (2 décimales par défaut).

    L'arrondi est **indispensable** : `100 × (1/3) × 0,60` vaut
    `19.999999999999996` en flottant. Sans arrondi, une commune peut changer de
    couleur pour un artefact de représentation.
    """
    if est_manquant(m) or est_manquant(a):
        return None
    if not 0.0 <= float(alpha) <= 1.0:
        raise ValueError("alpha doit être dans [0, 1]")
    if not 0.0 <= float(plancher) <= 1.0:
        raise ValueError("plancher doit être dans [0, 1]")
    if abs(float(alpha) + float(plancher) - 1.0) > 1e-9:
        raise ValueError("alpha + plancher doit valoir 1 (structure du modèle)")
    s = 100.0 * float(m) * (float(plancher) + float(alpha) * float(a))
    return round(_borner(s, SCORE_MIN, SCORE_MAX), int(arrondi))


def niveau_global(
    valeur_score: Any,
    *,
    bornes: Mapping[str, float] | None = None,
) -> str | None:
    """Couleur du score global : `vert`, `jaune`, `orange`, `rouge` ou `None`.

    `None` (=> gris) si le score est manquant.
    """
    if est_manquant(valeur_score):
        return None
    b = dict(BORNES_DEFAUT)
    if bornes:
        b.update({k: float(v) for k, v in bornes.items()})
    s = float(valeur_score)
    if s < b["jaune"]:
        return "vert"
    if s < b["orange"]:
        return "jaune"
    if s < b["rouge"]:
        return "orange"
    return "rouge"


def compute_score_global(
    rain_danger_score: Any,
    heat_danger_score: Any,
    temps_min: Any,
    *,
    mode_danger: str = "strict",
    alpha: float = ALPHA_DEFAUT,
    plancher: float = PLANCHER_DEFAUT,
    temps_min_reference: float = TEMPS_MIN_DEFAUT,
    temps_max_reference: float = TEMPS_MAX_DEFAUT,
    arrondi: int = ARRONDI_DEFAUT,
    bornes: Mapping[str, float] | None = None,
) -> tuple[float | None, str | None, dict[str, float | None]]:
    """Calcule `S`, sa couleur et les composantes (traçabilité).

    Returns
    -------
    (score_global, niveau_global, detail)
        `detail` contient `M`, `A`, `R`, `H` pour l'audit et les infobulles.
    """
    m = normaliser_danger(rain_danger_score, heat_danger_score, mode=mode_danger)
    a = normaliser_accessibilite(
        temps_min,
        temps_min_reference=temps_min_reference,
        temps_max_reference=temps_max_reference,
    )
    s = score_global(m, a, alpha=alpha, plancher=plancher, arrondi=arrondi)
    detail: dict[str, float | None] = {
        "R": None if est_manquant(rain_danger_score) else _borner(float(rain_danger_score) / DANGER_MAX),
        "H": None if est_manquant(heat_danger_score) else _borner(float(heat_danger_score) / DANGER_MAX),
        "M": m,
        "A": a,
    }
    return s, niveau_global(s, bornes=bornes), detail


def ajouter_colonnes(df, config: Mapping[str, Any] | None = None):
    """Ajoute `score_global`, `niveau_global`, `M`, `A` à un DataFrame.

    Colonnes attendues en entrée : `rain_danger_score`, `heat_danger_score`,
    `temps_min` (ou à défaut `classe_trajet` n'est **pas** utilisée : le score
    global exige le temps réel).

    Ne modifie jamais les colonnes existantes.
    """
    import pandas as pd  # import local : le module reste utilisable sans pandas

    cfg = dict(config or {})
    if "rain_danger_score" not in df.columns:
        raise ValueError("colonne 'rain_danger_score' absente")
    if "temps_min" not in df.columns:
        raise ValueError("colonne 'temps_min' absente")

    heat = df["heat_danger_score"] if "heat_danger_score" in df.columns else pd.Series(
        [None] * len(df), index=df.index
    )
    resultats = [
        compute_score_global(
            row_rain,
            row_heat,
            row_temps,
            mode_danger=cfg.get("mode_danger", "strict"),
            alpha=float(cfg.get("alpha", ALPHA_DEFAUT)),
            plancher=float(cfg.get("plancher", PLANCHER_DEFAUT)),
            temps_min_reference=float(cfg.get("temps_min_reference", TEMPS_MIN_DEFAUT)),
            temps_max_reference=float(cfg.get("temps_max_reference", TEMPS_MAX_DEFAUT)),
            arrondi=int(cfg.get("arrondi", ARRONDI_DEFAUT)),
            bornes=cfg.get("bornes"),
        )
        for row_rain, row_heat, row_temps in zip(
            df["rain_danger_score"], heat, df["temps_min"]
        )
    ]
    out = df.copy()
    out["score_global"] = [r[0] for r in resultats]
    out["niveau_global"] = [r[1] for r in resultats]
    out["M"] = [r[2]["M"] for r in resultats]
    out["A"] = [r[2]["A"] for r in resultats]
    return out


def _borner(valeur: float, mini: float = 0.0, maxi: float = 1.0) -> float:
    return max(mini, min(maxi, valeur))
