"""Chargement et validation des coordonnées communales pour les requêtes Open-Meteo.

Utilise exclusivement les points représentatifs intérieurs (`start_lat`, `start_lon`)
du référentiel officiel HCP (`communes_TTA_2024.csv`), en cohérence avec
OpenRouteService (`build_travel_time.py`) et `docs/data_dictionary.md`.
"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

DEFAULT_COMMUNES_CSV = "data/processed/communes_TTA_2024.csv"
TTA_LAT_BOUNDS = (34.0, 36.2)
TTA_LON_BOUNDS = (-6.5, -3.5)


def load_commune_coordinates(
    csv_path: str | Path = DEFAULT_COMMUNES_CSV,
    *,
    validate_tta_bounds: bool = False,
) -> pd.DataFrame:
    """Lit et valide `(commune_code, start_lat, start_lon)` depuis le référentiel communal.

    Garantit que :
    - `commune_code` est lu comme chaîne de caractères non vide et sans doublons ;
    - `start_lat` et `start_lon` sont numériques, finis et dans les bornes WGS84
      (et dans l'emprise TTA si `validate_tta_bounds=True`).
    """
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Référentiel communal introuvable : {path}")

    df = pd.read_csv(
        path,
        usecols=["commune_code", "start_lat", "start_lon"],
        dtype={"commune_code": str},
    )
    if df.empty:
        raise ValueError(f"Le référentiel communal est vide : {path}")

    df["commune_code"] = df["commune_code"].fillna("").astype(str).str.strip()
    if (df["commune_code"] == "").any():
        raise ValueError("Code commune vide détecté dans le référentiel")

    duplicates = df.loc[df["commune_code"].duplicated(), "commune_code"].tolist()
    if duplicates:
        raise ValueError(f"Codes commune dupliqués détectés : {duplicates[:5]}")

    for col in ("start_lat", "start_lon"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
        invalid_mask = df[col].isna() | ~df[col].map(math.isfinite)
        if invalid_mask.any():
            bad = df.loc[invalid_mask, "commune_code"].tolist()
            raise ValueError(f"Coordonnées manquantes ou non finies ({col}) pour : {bad[:5]}")

    out_of_wgs84 = df[
        ~df["start_lat"].between(-90.0, 90.0) | ~df["start_lon"].between(-180.0, 180.0)
    ]
    if not out_of_wgs84.empty:
        bad = out_of_wgs84["commune_code"].tolist()
        raise ValueError(f"Coordonnées hors bornes WGS84 pour : {bad[:5]}")

    if validate_tta_bounds:
        out_of_tta = df[
            ~df["start_lat"].between(*TTA_LAT_BOUNDS)
            | ~df["start_lon"].between(*TTA_LON_BOUNDS)
        ]
        if not out_of_tta.empty:
            bad = out_of_tta["commune_code"].tolist()
            raise ValueError(f"Coordonnées hors emprise TTA pour : {bad[:5]}")

    return df[["commune_code", "start_lat", "start_lon"]].reset_index(drop=True)
