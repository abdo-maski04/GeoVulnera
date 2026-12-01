"""Calcul du danger météorologique quotidien (pluie + chaleur) avec statut explicite."""

from __future__ import annotations

import numpy as np
import pandas as pd

RAIN_MIN_MM = 1.0  # en dessous, ce n'est pas un jour pluvieux
MIN_PRECIP_MM = 0.0
MIN_TEMP_C = -50.0
MAX_TEMP_C = 60.0

DATA_AVAILABLE = "DATA_AVAILABLE"
DATA_INSUFFICIENT = "DATA_INSUFFICIENT"
DATA_UNAVAILABLE = "DATA_UNAVAILABLE"

THRESHOLD_COLS = [
    "rain_p65",
    "rain_p80",
    "rain_p90",
    "heat_p65",
    "heat_p80",
    "heat_p90",
]
REQUIRED_INPUT_COLS = ("precip_mm", "tmax_c", *THRESHOLD_COLS)


def _valid_thresholds(p65: pd.Series, p80: pd.Series, p90: pd.Series) -> pd.Series:
    """True uniquement si les trois seuils sont finis et monotones (p65 <= p80 <= p90)."""
    finite = (
        p65.notna()
        & p80.notna()
        & p90.notna()
        & np.isfinite(p65)
        & np.isfinite(p80)
        & np.isfinite(p90)
    )
    ordered = (p65 <= p80) & (p80 <= p90)
    return finite & ordered


def _classify_component(
    values: pd.Series,
    p65: pd.Series,
    p80: pd.Series,
    p90: pd.Series,
    *,
    valid_values: pd.Series,
    valid_thresholds: pd.Series,
    below_min_rain: pd.Series | None = None,
) -> tuple[pd.Series, pd.Series]:
    """Classe une variable météo en 0..3 ou pd.NA, avec son statut explicite."""
    status = pd.Series(DATA_AVAILABLE, index=values.index, dtype="object")
    status = status.where(valid_thresholds, DATA_INSUFFICIENT)
    status = status.where(valid_values, DATA_UNAVAILABLE)

    raw_levels = np.select(
        [values >= p90, values >= p80, values >= p65],
        [3, 2, 1],
        default=0,
    )
    if below_min_rain is not None:
        raw_levels = np.where(below_min_rain, 0, raw_levels)

    ready = valid_values & valid_thresholds
    levels = pd.Series(pd.NA, index=values.index, dtype="Int64")
    levels.loc[ready] = raw_levels[ready]
    return levels, status


def compute_danger(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule `rain_level`, `heat_level`, `danger`, `dominant` et les statuts explicites.

    Règles de fiabilité :
    - Aucune donnée météo manquante/invalide ni aucun seuil absent/non mesurable
      n'est converti en `danger = 0`.
    - `danger` vaut `0..3` uniquement lorsque pluie ET chaleur ont des prévisions
      valides et des seuils complets (`weather_status == DATA_AVAILABLE`).
    - Si une prévision manque ou est physiquement invalide -> `DATA_UNAVAILABLE`,
      `danger = pd.NA`, `dominant = None`.
    - Si les prévisions sont présentes mais qu'au moins un seuil manque ou est
      incohérent -> `DATA_INSUFFICIENT`, `danger = pd.NA`, `dominant = None`.
    - Les composantes valides conservent leur niveau individuel (`rain_level` ou
      `heat_level`) pour la traçabilité.
    """
    out = df.copy()
    for col in REQUIRED_INPUT_COLS:
        if col not in out.columns:
            out[col] = np.nan
        out[col] = pd.to_numeric(out[col], errors="coerce")

    precip = out["precip_mm"]
    tmax = out["tmax_c"]

    valid_precip = precip.notna() & np.isfinite(precip) & (precip >= MIN_PRECIP_MM)
    valid_tmax = tmax.notna() & np.isfinite(tmax) & tmax.between(MIN_TEMP_C, MAX_TEMP_C)

    valid_rain_thr = _valid_thresholds(out["rain_p65"], out["rain_p80"], out["rain_p90"])
    valid_heat_thr = _valid_thresholds(out["heat_p65"], out["heat_p80"], out["heat_p90"])

    rain_levels, rain_status = _classify_component(
        precip,
        out["rain_p65"],
        out["rain_p80"],
        out["rain_p90"],
        valid_values=valid_precip,
        valid_thresholds=valid_rain_thr,
        below_min_rain=(precip < RAIN_MIN_MM),
    )
    heat_levels, heat_status = _classify_component(
        tmax,
        out["heat_p65"],
        out["heat_p80"],
        out["heat_p90"],
        valid_values=valid_tmax,
        valid_thresholds=valid_heat_thr,
    )

    out["rain_level"] = rain_levels
    out["heat_level"] = heat_levels
    out["rain_status"] = rain_status
    out["heat_status"] = heat_status

    both_available = (rain_status == DATA_AVAILABLE) & (heat_status == DATA_AVAILABLE)
    any_unavailable = (rain_status == DATA_UNAVAILABLE) | (heat_status == DATA_UNAVAILABLE)

    weather_status = pd.Series(DATA_AVAILABLE, index=out.index, dtype="object")
    weather_status = weather_status.where(both_available, DATA_INSUFFICIENT)
    weather_status = weather_status.where(~any_unavailable, DATA_UNAVAILABLE)
    out["weather_status"] = weather_status

    danger = pd.Series(pd.NA, index=out.index, dtype="Int64")
    dominant = pd.Series([None] * len(out), index=out.index, dtype="object")

    if both_available.any():
        r_ok = rain_levels.loc[both_available].astype(int)
        h_ok = heat_levels.loc[both_available].astype(int)
        d_ok = np.maximum(r_ok, h_ok)
        danger.loc[both_available] = d_ok

        # L'ordre compte : danger == 0 d'abord, sinon 0 et 0 donnerait "both"
        dom_ok = np.select(
            [d_ok == 0, r_ok > h_ok, h_ok > r_ok],
            ["none", "rain", "heat"],
            default="both",
        )
        dominant.loc[both_available] = dom_ok

    out["danger"] = danger
    out["dominant"] = dominant
    return out
