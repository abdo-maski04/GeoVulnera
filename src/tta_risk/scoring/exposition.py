"""Exposition démographique — axe SÉPARÉ du score (D-020).

Règle du projet : `population_2024` **n'entre jamais** dans la formule du score
(`score.py` L12 : « axe séparé, jamais multiplié »). Elle sert uniquement à
mesurer **combien de personnes** sont concernées par un risque donné.

Ancienne règle (score historique) :  `personnes_exposees = population si rouge, sinon 0`
Nouvelle règle (score 0–100)     :  `population_exposee = population × S / 100`

La nouvelle règle est **continue** : elle ne saute plus de 0 à la population
totale quand une commune passe du jaune au rouge. Elle ne modifie pas le score,
elle s'y ajoute comme propriété dérivée.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd


def population_exposee(population: Any, score_global: Any) -> int | None:
    """Nombre de personnes potentiellement concernées : `population × S / 100`.

    - `population` manquante ou <= 0        -> `None`
    - `score_global` manquant (gris)         -> `None` (jamais 0 : on ne sait pas)
    - `score_global = 0` (temps calme)       -> `0`
    """
    if _manquant(population) or _manquant(score_global):
        return None
    pop = float(population)
    if pop <= 0:
        return None
    score = max(0.0, min(100.0, float(score_global)))
    return int(round(pop * score / 100.0))


def ajouter_exposition(
    df: pd.DataFrame,
    *,
    colonne_population: str = "population_2024",
    colonne_score: str = "score_global",
    colonne_cible: str = "population_exposee",
) -> pd.DataFrame:
    """Ajoute `population_exposee` au DataFrame, sans toucher au score.

    La jointure population se fait par `commune_code` (jamais par `name_fr`).
    """
    if colonne_population not in df.columns:
        raise ValueError(f"colonne '{colonne_population}' absente")
    if colonne_score not in df.columns:
        raise ValueError(f"colonne '{colonne_score}' absente")
    out = df.copy()
    out[colonne_cible] = [
        population_exposee(pop, score)
        for pop, score in zip(out[colonne_population], out[colonne_score])
    ]
    return out


def total_expose(df: pd.DataFrame, colonne: str = "population_exposee") -> int:
    """Somme des personnes exposées (0 si la colonne est vide ou absente)."""
    if colonne not in df.columns:
        return 0
    serie = pd.to_numeric(df[colonne], errors="coerce").dropna()
    return int(serie.sum())


def _manquant(valeur: Any) -> bool:
    if valeur is None:
        return True
    try:
        return math.isnan(float(valeur)) or math.isinf(float(valeur))
    except (TypeError, ValueError):
        return True
