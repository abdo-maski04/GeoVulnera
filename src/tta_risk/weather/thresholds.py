"""Calcul des seuils climatiques mensuels (P65, P80, P90) sur l'historique 10 ans."""

from __future__ import annotations

import pandas as pd

QUANTILES = [0.65, 0.80, 0.90]
RAIN_MIN_MM = 1.0      # un "jour pluvieux" = au moins 1 mm (filtre le bruit numérique ERA5)
MIN_RAIN_DAYS = 20     # minimum sur 10 ans par (commune, mois) pour fiabiliser les quantiles de pluie
MIN_HEAT_DAYS = 20     # garde-fou minimal de jours valides pour éviter les seuils sur mois tronqué

REQUIRED_COLS = ("commune_code", "date", "precipitation_sum", "temperature_2m_max")
OUTPUT_COLS = [
    "commune_code",
    "month",
    "rain_p65",
    "rain_p80",
    "rain_p90",
    "heat_p65",
    "heat_p80",
    "heat_p90",
]


def _prepare_weather_df(df: pd.DataFrame) -> pd.DataFrame:
    missing = [col for col in REQUIRED_COLS if col not in df.columns]
    if missing:
        raise ValueError(f"Colonnes manquantes dans l'historique météo : {missing}")

    clean = df.copy()
    clean["commune_code"] = clean["commune_code"].fillna("").astype(str).str.strip()
    clean = clean[clean["commune_code"] != ""]
    clean["month"] = pd.to_datetime(clean["date"]).dt.month.astype(int)

    clean["precipitation_sum"] = pd.to_numeric(clean["precipitation_sum"], errors="coerce")
    clean.loc[clean["precipitation_sum"] < 0, "precipitation_sum"] = float("nan")

    clean["temperature_2m_max"] = pd.to_numeric(clean["temperature_2m_max"], errors="coerce")
    clean.loc[
        (clean["temperature_2m_max"] < -50.0) | (clean["temperature_2m_max"] > 60.0),
        "temperature_2m_max",
    ] = float("nan")
    return clean


def compute_thresholds(
    df: pd.DataFrame,
    *,
    min_rain_days: int = MIN_RAIN_DAYS,
    min_heat_days: int = MIN_HEAT_DAYS,
) -> pd.DataFrame:
    """Calcule les seuils mensuels P65/P80/P90 par commune.

    Règles statistiques appliquées :
    - Chaleur (`tmax`) : calculée sur tous les jours valides du mois ; si le nombre
      d'observations valides est inférieur à `min_heat_days`, les seuils passent à `NaN`.
    - Pluie (`precip`) : calculée uniquement sur les jours pluvieux (`>= 1.0 mm`) ;
      si le mois compte moins de `min_rain_days` (20 jours sur 10 ans par défaut),
      les seuils sont mis à `NaN` (`NULL` en base) plutôt que d'être estimés sur un
      échantillon insuffisant.
    """
    if df.empty:
        return pd.DataFrame(columns=OUTPUT_COLS)

    clean = _prepare_weather_df(df)
    if clean.empty:
        return pd.DataFrame(columns=OUTPUT_COLS)

    base_index = (
        clean[["commune_code", "month"]]
        .drop_duplicates()
        .set_index(["commune_code", "month"])
        .index
    )

    # Chaleur : jours avec tmax valide uniquement, sous garde-fou d'effectif
    valid_heat = clean.dropna(subset=["temperature_2m_max"])
    if valid_heat.empty:
        heat = pd.DataFrame(index=base_index, columns=["heat_p65", "heat_p80", "heat_p90"], dtype=float)
    else:
        heat_grouped = valid_heat.groupby(["commune_code", "month"])["temperature_2m_max"]
        heat = heat_grouped.quantile(QUANTILES).unstack()
        heat.columns = ["heat_p65", "heat_p80", "heat_p90"]
        n_heat_days = heat_grouped.size()
        heat.loc[n_heat_days.reindex(heat.index, fill_value=0) < min_heat_days] = float("nan")
        heat = heat.reindex(base_index)

    # Pluie : jours pluvieux (>= 1.0 mm) uniquement, avec garde-fou MIN_RAIN_DAYS
    wet = clean[clean["precipitation_sum"] >= RAIN_MIN_MM]
    if wet.empty:
        rain = pd.DataFrame(index=base_index, columns=["rain_p65", "rain_p80", "rain_p90"], dtype=float)
    else:
        rain_grouped = wet.groupby(["commune_code", "month"])["precipitation_sum"]
        rain = rain_grouped.quantile(QUANTILES).unstack()
        rain.columns = ["rain_p65", "rain_p80", "rain_p90"]
        n_rain_days = rain_grouped.size()
        rain.loc[n_rain_days.reindex(rain.index, fill_value=0) < min_rain_days] = float("nan")

    result = heat.join(rain, how="left").reset_index()
    return result[OUTPUT_COLS].sort_values(["commune_code", "month"]).reset_index(drop=True)


def summarize_thresholds_quality(
    df: pd.DataFrame,
    *,
    min_rain_days: int = MIN_RAIN_DAYS,
    min_heat_days: int = MIN_HEAT_DAYS,
) -> pd.DataFrame:
    """Produit le bilan d'effectifs et de fiabilité par `(commune_code, month)`."""
    if df.empty:
        return pd.DataFrame(
            columns=[
                "commune_code",
                "month",
                "n_total_days",
                "n_valid_rain_days",
                "n_rain_days",
                "n_valid_heat_days",
                "rain_sufficient",
                "heat_sufficient",
            ]
        )

    clean = _prepare_weather_df(df)
    summary = (
        clean.assign(is_wet=clean["precipitation_sum"] >= RAIN_MIN_MM)
        .groupby(["commune_code", "month"], as_index=False)
        .agg(
            n_total_days=("date", "count"),
            n_valid_rain_days=("precipitation_sum", "count"),
            n_rain_days=("is_wet", "sum"),
            n_valid_heat_days=("temperature_2m_max", "count"),
        )
    )
    summary["n_rain_days"] = summary["n_rain_days"].astype(int)
    summary["rain_sufficient"] = summary["n_rain_days"] >= min_rain_days
    summary["heat_sufficient"] = summary["n_valid_heat_days"] >= min_heat_days
    return summary.sort_values(["commune_code", "month"]).reset_index(drop=True)
