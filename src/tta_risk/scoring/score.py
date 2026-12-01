"""Module de scoring du risque d'acces aux soins — TTA.

Formule (voir docs/methodology.md) :

    danger_pluie   = niveau(pluie_prevue, [rain_p65, rain_p80, rain_p90])
    danger_chaleur = niveau(tmax_prevue,  [heat_p65, heat_p80, heat_p90])
    danger_meteo   = max(danger_pluie, danger_chaleur)
    classe_trajet  = 1 (< 15 min) | 2 (15-45 min) | 3 (> 45 min)
    score          = danger_meteo x classe_trajet     -> 0, 1, 2, 3, 4, 6, 9
    couleur        = vert 0 | jaune 1-2 | orange 3-4 | rouge 6-9
    raison         = composante dominante (egalite : pluie, puis chaleur, puis eloignement)
    personnes_exposees = population si rouge, sinon 0 (axe separe)
"""

from __future__ import annotations

import copy
import math
from pathlib import Path

from .danger import DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE

DEFAUTS = {
    "seuils": {
        "pluie": {"niveau_1": "rain_p65", "niveau_2": "rain_p80", "niveau_3": "rain_p90"},
        "chaleur": {"niveau_1": "heat_p65", "niveau_2": "heat_p80", "niveau_3": "heat_p90"},
    },
    "bornes_trajet": {"classe_1_max_min": 15.0, "classe_2_max_min": 45.0},
    "couleurs": {"vert": [0], "jaune": [1, 2], "orange": [3, 4], "rouge": [6, 9]},
}

ORDRE_DEPARTAGE = ("pluie", "chaleur", "eloignement")
MAX_TRAVEL_MINUTES = 600.0
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "scoring_config.yaml"


def est_manquant(valeur) -> bool:
    """True si la valeur est absente (None, pd.NA, NaN ou infinie)."""
    if valeur is None:
        return True
    try:
        return not math.isfinite(float(valeur))
    except (TypeError, ValueError):
        return True


def seuils_complets(seuils) -> bool:
    """True si les 3 seuils (p65, p80, p90) sont presents, finis et ordonnes."""
    if seuils is None or len(seuils) != 3:
        return False
    if any(est_manquant(s) for s in seuils):
        return False
    p65, p80, p90 = (float(s) for s in seuils)
    return p65 <= p80 <= p90


def charger_config(chemin=None) -> dict:
    """Lit config/scoring_config.yaml si PyYAML est installe, sinon utilise DEFAUTS.

    - Resout le chemin par defaut (ou relatif) depuis la racine du depot si le CWD differe.
    - Un YAML absent ou vide retourne une copie propre de `DEFAUTS`.
    - Un YAML syntaxiquement invalide ou non-dictionnaire leve `ValueError`.
    """
    if chemin is None:
        cible = DEFAULT_CONFIG_PATH
    else:
        cible = Path(chemin)
        if not cible.is_absolute() and not cible.exists():
            alt = DEFAULT_CONFIG_PATH.parents[1] / cible
            if alt.exists():
                cible = alt

    try:
        import yaml
    except ImportError:
        return copy.deepcopy(DEFAUTS)

    try:
        with cible.open(encoding="utf-8") as fichier:
            contenu = yaml.safe_load(fichier)
    except FileNotFoundError:
        return copy.deepcopy(DEFAUTS)
    except yaml.YAMLError as exc:
        raise ValueError(f"Configuration YAML mal formee ({cible}) : {exc}") from exc

    if contenu is None:
        return copy.deepcopy(DEFAUTS)
    if not isinstance(contenu, dict):
        raise ValueError(
            f"Configuration YAML invalide ({cible}) : un dictionnaire est attendu, recu {type(contenu).__name__}"
        )

    config = copy.deepcopy(DEFAUTS)
    for cle, valeur in contenu.items():
        if isinstance(valeur, dict) and isinstance(config.get(cle), dict):
            config[cle].update(valeur)
        else:
            config[cle] = valeur
    return config


def niveau(valeur, seuils) -> int:
    """Niveau 0 a 3 d'une valeur face a trois seuils croissants.

    `seuils` = (niveau_1, niveau_2, niveau_3). Un seuil absent est ignore.
    Une valeur absente, ou un seuil de niveau 1 absent, donne 0.
    """
    if est_manquant(valeur):
        return 0
    valeur = float(valeur)
    for rang, seuil in ((3, seuils[2]), (2, seuils[1]), (1, seuils[0])):
        if not est_manquant(seuil) and valeur >= float(seuil):
            return rang
    return 0


def classe_trajet(temps_min, bornes=None) -> int:
    """1 si < 15 min, 2 de 15 a 45 min, 3 au-dela. Jamais 0.

    Une duree inconnue ou hors bornes [0, 600] leve ValueError : on ne fabrique pas une classe.
    """
    if est_manquant(temps_min):
        raise ValueError("temps de trajet inconnu : la classe ne peut pas etre calculee")
    if bornes is None:
        bornes = DEFAUTS["bornes_trajet"]
    temps_min = float(temps_min)
    if temps_min < 0.0 or temps_min > MAX_TRAVEL_MINUTES:
        raise ValueError(f"temps de trajet invalide : {temps_min}")
    if temps_min < float(bornes["classe_1_max_min"]):
        return 1
    if temps_min <= float(bornes["classe_2_max_min"]):
        return 2
    return 3


def score(danger_meteo: int, classe: int) -> int:
    """Score = danger x classe. Valeurs possibles : 0, 1, 2, 3, 4, 6, 9."""
    if est_manquant(danger_meteo):
        raise ValueError("danger_meteo manquant : impossible de calculer le score")
    if est_manquant(classe):
        raise ValueError("classe de trajet manquante : impossible de calculer le score")
    danger_int = int(danger_meteo)
    classe_int = int(classe)
    if not 0 <= danger_int <= 3:
        raise ValueError("danger_meteo doit etre entre 0 et 3")
    if not 1 <= classe_int <= 3:
        raise ValueError("classe de trajet doit etre entre 1 et 3")
    return danger_int * classe_int


def couleur(valeur_score: int, couleurs=None) -> str:
    """vert / jaune / orange / rouge."""
    if est_manquant(valeur_score):
        raise ValueError("score manquant : couleur impossible")
    if couleurs is None:
        couleurs = DEFAUTS["couleurs"]
    for nom, valeurs in couleurs.items():
        if int(valeur_score) in [int(v) for v in valeurs]:
            return nom
    raise ValueError(f"score impossible : {valeur_score}")


def raison(danger_pluie: int, danger_chaleur: int, classe: int) -> str:
    """Composante dominante : pluie, chaleur ou eloignement."""
    composantes = {"pluie": int(danger_pluie), "chaleur": int(danger_chaleur), "eloignement": int(classe)}
    maximum = max(composantes.values())
    for nom in ORDRE_DEPARTAGE:
        if composantes[nom] == maximum:
            return nom
    raise AssertionError("inatteignable")


def personnes_exposees(population, niveau_couleur: str | None) -> int:
    """Population des communes rouges ; 0 sinon (axe separe, jamais multiplie)."""
    if niveau_couleur != "rouge" or est_manquant(population):
        return 0
    return int(population)


def scorer_commune(pluie_mm, tmax_c, temps_min, population=None,
                   seuils_pluie=(None, None, None), seuils_chaleur=(None, None, None),
                   config=None) -> dict:
    """Scoring complet d'une commune pour un jour donne."""
    if config is None:
        config = DEFAUTS
    bornes = config.get("bornes_trajet", DEFAUTS["bornes_trajet"])
    couleurs = config.get("couleurs", DEFAUTS["couleurs"])

    danger_pluie = niveau(pluie_mm, seuils_pluie)
    danger_chaleur = niveau(tmax_c, seuils_chaleur)
    danger_meteo = max(danger_pluie, danger_chaleur)
    classe = classe_trajet(temps_min, bornes)
    valeur = score(danger_meteo, classe)
    niveau_couleur = couleur(valeur, couleurs)

    return {
        "composante_pluie": danger_pluie,
        "composante_chaleur": danger_chaleur,
        "danger_meteo": danger_meteo,
        "classe_trajet": classe,
        "score": valeur,
        "niveau": niveau_couleur,
        "raison": raison(danger_pluie, danger_chaleur, classe),
        "personnes_exposees": personnes_exposees(population, niveau_couleur),
    }


def scorer_commune_strict(
    pluie_mm,
    tmax_c,
    temps_min,
    population=None,
    seuils_pluie=(None, None, None),
    seuils_chaleur=(None, None, None),
    config=None,
) -> dict:
    """Scoring strict : ne calcule jamais `score = 0` si meteo ou seuils manquent."""
    if config is None:
        config = DEFAUTS
    bornes = config.get("bornes_trajet", DEFAUTS["bornes_trajet"])
    couleurs = config.get("couleurs", DEFAUTS["couleurs"])

    try:
        classe: int | None = classe_trajet(temps_min, bornes)
    except ValueError:
        classe = None

    pluie_valide = not est_manquant(pluie_mm) and float(pluie_mm) >= 0.0
    tmax_valide = not est_manquant(tmax_c) and -50.0 <= float(tmax_c) <= 60.0
    seuils_pluie_ok = seuils_complets(seuils_pluie)
    seuils_chaleur_ok = seuils_complets(seuils_chaleur)

    if classe is None or not (pluie_valide and tmax_valide):
        statut = DATA_UNAVAILABLE
    elif not (seuils_pluie_ok and seuils_chaleur_ok):
        statut = DATA_INSUFFICIENT
    else:
        statut = DATA_AVAILABLE

    if statut != DATA_AVAILABLE:
        return {
            "composante_pluie": None,
            "composante_chaleur": None,
            "danger_meteo": None,
            "classe_trajet": classe,
            "score": None,
            "niveau": None,
            "raison": None,
            "personnes_exposees": 0,
            "data_status": statut,
        }

    danger_pluie = 0 if float(pluie_mm) < 1.0 else niveau(pluie_mm, seuils_pluie)
    danger_chaleur = niveau(tmax_c, seuils_chaleur)
    danger_meteo = max(danger_pluie, danger_chaleur)
    valeur = score(danger_meteo, classe)
    niveau_couleur = couleur(valeur, couleurs)

    return {
        "composante_pluie": danger_pluie,
        "composante_chaleur": danger_chaleur,
        "danger_meteo": danger_meteo,
        "classe_trajet": classe,
        "score": valeur,
        "niveau": niveau_couleur,
        "raison": raison(danger_pluie, danger_chaleur, classe),
        "personnes_exposees": personnes_exposees(population, niveau_couleur),
        "data_status": DATA_AVAILABLE,
    }
