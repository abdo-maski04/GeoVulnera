"""Ajoute le score aux lignes de danger quotidien (module A, decision D-018).

Entree : un DataFrame contenant, pour chaque commune et chaque jour vise,
`rain_level`, `heat_level` et `danger` (produits par `danger.py`), plus le temps
de trajet `temps_min` (issu de la version v2 de `travel_time_TTA_2024.csv`).

Sortie : le meme DataFrame avec cinq colonnes :

    classe_trajet   1 (< 15 min) / 2 (15 a 45 min) / 3 (> 45 min), ou <NA> si invalide
    score           danger x classe_trajet -> 0, 1, 2, 3, 4, 6, 9, ou <NA> si indisponible
    niveau          vert / jaune / orange / rouge, ou None si indisponible
    raison          pluie / chaleur / eloignement (D-018), ou None si indisponible
    data_status     DATA_AVAILABLE | DATA_INSUFFICIENT | DATA_UNAVAILABLE
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .danger import DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE
from .score import (
    DEFAUTS,
    MAX_TRAVEL_MINUTES,
    charger_config,
    classe_trajet,
    couleur,
    est_manquant,
    raison,
    score,
)

CHEMIN_TRAJET = "data/processed/travel_time_TTA_2024.csv"
COLONNES_REQUISES = ("commune_code", "rain_level", "heat_level", "danger", "temps_min")
STATUTS_RISQUE_VALIDES = (DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE)


def _detecter_doublons_temps_contradictoires(df: pd.DataFrame) -> None:
    """Leve ValueError si un `commune_code` possede plusieurs temps de trajet distincts."""
    codes = df["commune_code"].fillna("").astype(str).str.strip()
    dups_mask = codes.duplicated(keep=False)
    if not dups_mask.any():
        return
    subset = pd.DataFrame(
        {
            "commune_code": codes.loc[dups_mask],
            "temps_min": pd.to_numeric(df.loc[dups_mask, "temps_min"], errors="coerce"),
        }
    )
    contradictoires = [
        code
        for code, grp in subset.groupby("commune_code", sort=True)
        if grp["temps_min"].nunique(dropna=False) > 1
    ]
    if contradictoires:
        raise ValueError(
            "Doublon(s) contradictoire(s) de commune_code dans les temps de trajet : "
            + ", ".join(contradictoires)
        )


def charger_temps(chemin: str = CHEMIN_TRAJET) -> pd.DataFrame:
    """Deux colonnes : `commune_code` (texte) et `temps_min` (minutes)."""
    cible = Path(chemin)
    if not cible.is_absolute() and not cible.exists():
        alt = Path(__file__).resolve().parents[3] / cible
        if alt.exists():
            cible = alt
    temps = pd.read_csv(
        cible,
        usecols=["commune_code", "temps_min"],
        dtype={"commune_code": str},
    )
    temps["commune_code"] = temps["commune_code"].fillna("").astype(str).str.strip()
    temps["temps_min"] = pd.to_numeric(temps["temps_min"], errors="coerce")
    _detecter_doublons_temps_contradictoires(temps)
    return temps.drop_duplicates(subset="commune_code")


def verifier_temps(df: pd.DataFrame) -> None:
    """Leve ValueError si une commune n'a pas de temps de trajet valide.

    Rejette les valeurs manquantes, infinies, negatives ou > 600 minutes, ainsi que
    les doublons contradictoires par `commune_code`.
    """
    for colonne in COLONNES_REQUISES:
        if colonne not in df.columns:
            raise ValueError(f"colonne manquante : {colonne}")
    _detecter_doublons_temps_contradictoires(df)
    numeric_temps = pd.to_numeric(df["temps_min"], errors="coerce")
    invalides = (
        numeric_temps.isna()
        | ~np.isfinite(numeric_temps)
        | (numeric_temps < 0)
        | (numeric_temps > MAX_TRAVEL_MINUTES)
    )
    manquantes = sorted(set(df.loc[invalides, "commune_code"].astype(str)))
    if manquantes:
        raise ValueError(
            f"{len(manquantes)} commune(s) sans temps de trajet valide : " + ", ".join(manquantes)
        )


def _weather_status_for_row(ligne, has_weather_status: bool) -> str:
    weather_missing = (
        est_manquant(ligne.danger)
        or est_manquant(ligne.rain_level)
        or est_manquant(ligne.heat_level)
    )
    if has_weather_status:
        raw_status = ligne.weather_status
        if pd.isna(raw_status) or not isinstance(raw_status, str) or raw_status not in STATUTS_RISQUE_VALIDES:
            raise ValueError(f"weather_status invalide ou manquant : {raw_status!r}")
        if raw_status == DATA_AVAILABLE:
            return DATA_AVAILABLE if not weather_missing else DATA_UNAVAILABLE
        return raw_status
    return DATA_AVAILABLE if not weather_missing else DATA_UNAVAILABLE


def ajouter_score(
    df: pd.DataFrame,
    config: dict | None = None,
    *,
    strict_temps: bool = True,
) -> pd.DataFrame:
    """Ajoute `classe_trajet`, `score`, `niveau`, `raison` et `data_status`.

    Propagation stricte :
    - Si la meteo ou ses seuils sont indisponibles/insuffisants, `score`, `niveau`
      et `raison` restent `pd.NA` / `None` (jamais 0 ni 'vert') et `data_status`
      conserve `DATA_UNAVAILABLE` ou `DATA_INSUFFICIENT`.
    - Si `temps_min` manque ou est invalide : leve `ValueError` lorsque
      `strict_temps=True`, ou marque la ligne `DATA_UNAVAILABLE` sans score
      lorsque `strict_temps=False`.
    """
    if config is None:
        config = charger_config()
    bornes = config.get("bornes_trajet", DEFAUTS["bornes_trajet"])
    couleurs = config.get("couleurs", DEFAUTS["couleurs"])

    for colonne in COLONNES_REQUISES:
        if colonne not in df.columns:
            raise ValueError(f"colonne manquante : {colonne}")

    resultat = df.copy()
    has_weather_status = "weather_status" in resultat.columns

    classes: list[int | object] = []
    valeurs: list[int | object] = []
    niveaux: list[str | None] = []
    raisons: list[str | None] = []
    statuts: list[str] = []

    for ligne in resultat.itertuples(index=False):
        try:
            classe: int | None = classe_trajet(ligne.temps_min, bornes)
        except ValueError:
            if strict_temps:
                raise
            classe = None

        row_weather_status = _weather_status_for_row(ligne, has_weather_status)

        if classe is None:
            classes.append(pd.NA)
            valeurs.append(pd.NA)
            niveaux.append(None)
            raisons.append(None)
            statuts.append(DATA_UNAVAILABLE)
            continue

        if row_weather_status != DATA_AVAILABLE:
            classes.append(classe)
            valeurs.append(pd.NA)
            niveaux.append(None)
            raisons.append(None)
            statuts.append(row_weather_status)
            continue

        valeur = score(int(ligne.danger), classe)
        classes.append(classe)
        valeurs.append(valeur)
        niveaux.append(couleur(valeur, couleurs))
        raisons.append(raison(int(ligne.rain_level), int(ligne.heat_level), classe))
        statuts.append(DATA_AVAILABLE)

    resultat["classe_trajet"] = pd.array(classes, dtype="Int64")
    resultat["score"] = pd.array(valeurs, dtype="Int64")
    resultat["niveau"] = niveaux
    resultat["raison"] = raisons
    resultat["data_status"] = statuts
    return resultat


def est_ligne_risque_valide(row: tuple, couleurs: dict | None = None) -> bool:
    """Valide une ligne de `weather.risk_daily` selon le contrat `data_status`.

    Ordre attendu (11 champs) :
        (commune_code, target_date, rain_level, heat_level, danger, dominant,
         classe_trajet, score, niveau, raison, data_status)
    """
    if len(row) != 11:
        return False

    (
        _commune,
        _target_date,
        rain_level,
        heat_level,
        danger,
        dominant,
        classe,
        valeur_score,
        niveau_val,
        raison_val,
        data_status,
    ) = row

    if data_status not in STATUTS_RISQUE_VALIDES:
        return False

    if data_status == DATA_AVAILABLE:
        if (
            rain_level not in (0, 1, 2, 3)
            or heat_level not in (0, 1, 2, 3)
            or danger not in (0, 1, 2, 3)
            or danger != max(rain_level, heat_level)
            or dominant not in ("rain", "heat", "both", "none")
            or classe not in (1, 2, 3)
            or valeur_score != danger * classe
            or raison_val not in ("pluie", "chaleur", "eloignement")
        ):
            return False
        try:
            return niveau_val == couleur(valeur_score, couleurs)
        except ValueError:
            return False

    # DATA_INSUFFICIENT ou DATA_UNAVAILABLE : jamais de danger=0 ni score=0 ni vert
    if (
        danger is not None
        or dominant is not None
        or valeur_score is not None
        or niveau_val is not None
        or raison_val is not None
    ):
        return False
    if rain_level is not None and rain_level not in (0, 1, 2, 3):
        return False
    if heat_level is not None and heat_level not in (0, 1, 2, 3):
        return False
    if classe is not None and classe not in (1, 2, 3):
        return False
    return True


def valider_resultats_risque(
    rows: list[tuple],
    forecast_pairs: set[tuple],
    expected_rows: int,
    couleurs: dict | None = None,
) -> dict:
    """Controle la completude et la coherence des lignes de `weather.risk_daily`."""
    actual_pairs = {(row[0], row[1]) for row in rows}
    missing_pairs = forecast_pairs - actual_pairs
    unexpected_pairs = actual_pairs - forecast_pairs
    invalid_rows = [row for row in rows if not est_ligne_risque_valide(row, couleurs)]

    counts = {
        DATA_AVAILABLE: sum(1 for row in rows if len(row) == 11 and row[10] == DATA_AVAILABLE),
        DATA_INSUFFICIENT: sum(1 for row in rows if len(row) == 11 and row[10] == DATA_INSUFFICIENT),
        DATA_UNAVAILABLE: sum(1 for row in rows if len(row) == 11 and row[10] == DATA_UNAVAILABLE),
    }
    valid = (
        len(rows) == expected_rows
        and len(forecast_pairs) == expected_rows
        and not missing_pairs
        and not unexpected_pairs
        and not invalid_rows
    )
    return {
        "valid": valid,
        "stored_rows": len(rows),
        "expected_rows": expected_rows,
        "missing_pairs": missing_pairs,
        "unexpected_pairs": unexpected_pairs,
        "invalid_rows": invalid_rows,
        "counts": counts,
    }
