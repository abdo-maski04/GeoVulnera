"""Point d'accès unique au score affiché dans l'application — D-021.

Règle : **une seule valeur de score est affichée**, jamais deux. Tant que
`score_global` existe (colonne remplie par le pipeline), c'est lui qui est
affiché ; sinon on retombe sur le score historique `danger × classe_trajet`.

Ce module est le seul endroit où ce choix est fait : les pages ne doivent plus
lire directement `row["score"]` (voir `tests/test_score_provider.py`).
"""

from __future__ import annotations

import math
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# --- Bootstrap des chemins -------------------------------------------------
# Le module est importé de trois façons différentes :
#   1. `streamlit run app\streamlit_app.py` -> sys.path[0] = app/  (ni src, ni racine)
#   2. `pytest` (pythonpath = . src)        -> src/ déjà présent
#   3. `python scripts\...`                  -> racine du dépôt
# On rend la racine ET src/ importables dans tous les cas, sans jamais dépendre
# du répertoire courant.
_RACINE_DEPOT = Path(__file__).resolve().parents[1]
for _chemin in (str(_RACINE_DEPOT), str(_RACINE_DEPOT / "src")):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

try:  # exécution depuis la racine du dépôt
    from src.tta_risk.scoring.score import charger_config
    from src.tta_risk.scoring.score_global import (
        BORNES_DEFAUT,
        compute_score_global,
        niveau_global,
    )
except ImportError:  # pragma: no cover - exécution depuis app/ ou src/
    from tta_risk.scoring.score import charger_config  # type: ignore
    from tta_risk.scoring.score_global import (  # type: ignore
        BORNES_DEFAUT,
        compute_score_global,
        niveau_global,
    )

#: Couleurs de l'interface — mêmes teintes que `global_risk_data.RISK_LEVEL_COLORS`
#: (thème Wellnest). Toute la carte et les cartes KPI doivent partager ce barème.
COULEURS_NIVEAU: dict[str, str] = {
    "vert": "#27966F",
    "jaune": "#FACC15",
    "orange": "#E5A13A",
    "rouge": "#CE5252",
    "gris": "#94A3B8",
}

#: Score considéré quand la configuration est absente.
SCORE_ACTIF_DEFAUT = "global"


def config_score(chemin: str | Path | None = None) -> dict[str, Any]:
    """Bloc `score_global` de `config/scoring_config.yaml` (valeurs par défaut sinon)."""
    defauts = {
        "actif": True,
        "alpha": 0.40,
        "plancher": 0.60,
        "mode_danger": "strict",
        "arrondi": 2,
        "couleurs": dict(BORNES_DEFAUT),
    }
    try:
        conf = charger_config(chemin)
    except Exception:  # configuration illisible : on garde les défauts
        return defauts
    bloc = (conf or {}).get("score_global") or {}
    if not isinstance(bloc, Mapping):
        return defauts
    fusion = dict(defauts)
    fusion.update({k: v for k, v in bloc.items() if k != "couleurs"})
    couleurs = dict(defauts["couleurs"])
    if isinstance(bloc.get("couleurs"), Mapping):
        couleurs.update({k: float(v) for k, v in bloc["couleurs"].items()})
    fusion["couleurs"] = couleurs
    return fusion


def _ligne_vide(row: Any) -> bool:
    """Vrai uniquement si la ligne est absente ou vide (jamais pour une Series)."""
    if row is None:
        return True
    if isinstance(row, Mapping):
        return len(row) == 0
    return False


def score_calcule(row: Mapping[str, Any] | None, config: Mapping[str, Any] | None = None):
    """Calcule le score global 0–100 **à la lecture**, sans base ni pipeline.

    Utilisé quand la colonne `score_global` n'existe pas en base (déploiement
    sans migration SQL, sans modification d'Airflow). Le score historique
    `danger × classe_trajet` n'est pas touché.

    Retourne `(score, niveau, detail)` ou `(None, None, {})` si les données
    nécessaires manquent (jamais 0 : une donnée absente n'est pas un risque nul).
    """
    if _ligne_vide(row):
        return None, None, {}
    statut = row.get("data_status")
    if statut is not None and str(statut) != "DATA_AVAILABLE":
        return None, None, {}
    cfg = dict(config or config_score())

    pluie = row.get("rain_danger_score")
    if _manquant(pluie):
        pluie = row.get("rain_level")
    chaleur = row.get("heat_danger_score")
    if _manquant(chaleur):
        chaleur = row.get("heat_level")
    temps = row.get("temps_min")
    if _manquant(temps):
        return None, None, {}

    score, niveau, detail = compute_score_global(
        pluie,
        chaleur,
        temps,
        mode_danger=cfg.get("mode_danger", "strict"),
        alpha=float(cfg.get("alpha", 0.40)),
        plancher=float(cfg.get("plancher", 0.60)),
        arrondi=int(cfg.get("arrondi", 2)),
        bornes=cfg.get("couleurs"),
    )
    return score, niveau, detail


def score_affiche(row: Mapping[str, Any] | None, config: Mapping[str, Any] | None = None) -> float | int | None:
    """Renvoie **le** score à afficher (score global si disponible, sinon historique).

    `None` signifie « pas de score » : l'application doit afficher « Indisponible »
    ou la couleur grise, jamais 0.
    """
    if _ligne_vide(row):
        return None
    cfg = dict(config or config_score())
    if cfg.get("actif", True):
        global_score = row.get("score_global")
        if not _manquant(global_score):
            return float(global_score)
        # 2e choix : calcul a la lecture (aucune ecriture en base)
        calcule, _, _ = score_calcule(row, cfg)
        if calcule is not None:
            return float(calcule)
        # 3e choix : score historique
    historique = row.get("score")
    if _manquant(historique):
        return None
    return int(historique)


def niveau_affiche(row: Mapping[str, Any] | None, config: Mapping[str, Any] | None = None) -> str | None:
    """Couleur correspondant au score affiché (`None` => gris)."""
    if _ligne_vide(row):
        return None
    cfg = dict(config or config_score())
    if cfg.get("actif", True):
        if not _manquant(row.get("score_global")):
            niveau = row.get("niveau_global")
            if niveau:
                return str(niveau)
            return niveau_global(row.get("score_global"), bornes=cfg.get("couleurs"))
        _, niveau_calcule, _ = score_calcule(row, cfg)
        if niveau_calcule is not None:
            return niveau_calcule
    niveau = row.get("niveau")
    return str(niveau) if niveau else None


def palette() -> dict[str, str]:
    """Palette de référence : celle de `global_risk_data` si importable."""
    try:
        from global_risk_data import RISK_LEVEL_COLORS  # type: ignore

        couleurs = dict(COULEURS_NIVEAU)
        couleurs.update({k: v for k, v in RISK_LEVEL_COLORS.items() if k in couleurs})
        return couleurs
    except Exception:
        try:
            from app.global_risk_data import RISK_LEVEL_COLORS  # type: ignore

            couleurs = dict(COULEURS_NIVEAU)
            couleurs.update({k: v for k, v in RISK_LEVEL_COLORS.items() if k in couleurs})
            return couleurs
        except Exception:
            return dict(COULEURS_NIVEAU)


def couleur_affichee(row: Mapping[str, Any] | None, config: Mapping[str, Any] | None = None) -> str:
    """Code hexadécimal de la couleur affichée (gris si score indisponible)."""
    couleurs = palette()
    return couleurs.get(niveau_affiche(row, config) or "gris", couleurs["gris"])


def libelle_score(row: Mapping[str, Any] | None, config: Mapping[str, Any] | None = None) -> str:
    """Libellé pour les infobulles : « 87,3/100 (rouge) » ou « 6/9 (rouge) »."""
    if _ligne_vide(row):
        return "Indisponible"
    cfg = dict(config or config_score())
    if cfg.get("actif", True):
        valeur = row.get("score_global")
        if _manquant(valeur):
            calcule, _, _ = score_calcule(row, cfg)
            valeur = calcule
        if not _manquant(valeur):
            return f"{float(valeur):.1f}/100 ({niveau_affiche(row, cfg)})".replace(".", ",")
    valeur = score_affiche(row, {**cfg, "actif": False})
    if valeur is None:
        return "Indisponible"
    return f"{valeur}/9 ({niveau_affiche(row, {**cfg, 'actif': False})})"


def _manquant(valeur: Any) -> bool:
    if valeur is None:
        return True
    try:
        return math.isnan(float(valeur))
    except (TypeError, ValueError):
        return True
