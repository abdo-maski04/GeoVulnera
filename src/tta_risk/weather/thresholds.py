"""Calcul des seuils climatiques (mensuels, cumuls 3 jours et annuels) sur l'historique 10 ans."""

from __future__ import annotations

import pandas as pd

QUANTILES = [0.65, 0.80, 0.90]
ANNUAL_HEAT_QUANTILES = [0.80, 0.90, 0.95]
RAIN_MIN_MM = 1.0      # un "jour pluvieux" = au moins 1 mm (filtre le bruit numérique ERA5)
RAIN_3D_MIN_MM = 3.0   # cumul minimal sur 3 jours pour estimer les seuils de cumul 3j
MIN_RAIN_DAYS = 20     # minimum sur 10 ans par (commune, mois) pour fiabiliser les quantiles de pluie
MIN_HEAT_DAYS = 20     # garde-fou minimal de jours valides pour éviter les seuils sur mois tronqué

REQUIRED_COLS = ("commune_code", "date", "precipitation_sum", "temperature_2m_max")
LEGACY_OUTPUT_COLS = [
    "commune_code",
    "month",
    "rain_p65",
    "rain_p80",
    "rain_p90",
    "heat_p65",
    "heat_p80",
    "heat_p90",
]
EXTENDED_THRESHOLD_COLS = [
    "rain_3d_p65",
    "rain_3d_p80",
    "rain_3d_p90",
    "ann_heat_p80",
    "ann_heat_p90",
    "ann_heat_p95",
]
OUTPUT_COLS = [*LEGACY_OUTPUT_COLS, *EXTENDED_THRESHOLD_COLS]


def _prepare_weather_df(df: pd.DataFrame) -> pd.DataFrame:
    missing = [col for col in REQUIRED_COLS if col not in df.columns]
    if missing:
        raise ValueError(f"Colonnes manquantes dans l'historique météo : {missing}")

    clean = df.copy()
    clean["commune_code"] = clean["commune_code"].fillna("").astype(str).str.strip()
    clean = clean[clean["commune_code"] != ""]
    clean["date_norm"] = pd.to_datetime(clean["date"]).dt.normalize()
    clean["month"] = clean["date_norm"].dt.month.astype(int)

    clean["precipitation_sum"] = pd.to_numeric(clean["precipitation_sum"], errors="coerce")
    clean.loc[clean["precipitation_sum"] < 0, "precipitation_sum"] = float("nan")

    clean["temperature_2m_max"] = pd.to_numeric(clean["temperature_2m_max"], errors="coerce")
    clean.loc[
        (clean["temperature_2m_max"] < -50.0) | (clean["temperature_2m_max"] > 60.0),
        "temperature_2m_max",
    ] = float("nan")
    return clean


def _compute_rain_3d_thresholds(
    clean: pd.DataFrame,
    *,
    min_rain_days: int = MIN_RAIN_DAYS,
) -> pd.DataFrame:
    """Calcule les quantiles P65/P80/P90 des cumuls continus de 3 jours (>= 3.0 mm) par commune."""
    cols = ["rain_3d_p65", "rain_3d_p80", "rain_3d_p90"]
    communes = clean["commune_code"].drop_duplicates()
    empty_res = pd.DataFrame(index=pd.Index(communes, name="commune_code"), columns=cols, dtype=float)

    dedup = (
        clean[["commune_code", "date_norm", "precipitation_sum"]]
        .drop_duplicates(subset=["commune_code", "date_norm"], keep="last")
        .sort_values(["commune_code", "date_norm"])
    )
    if dedup.empty:
        return empty_res

    grp = dedup.groupby("commune_code", sort=False)
    d0 = dedup["date_norm"]
    d1 = grp["date_norm"].shift(-1)
    d2 = grp["date_norm"].shift(-2)
    p0 = dedup["precipitation_sum"]
    p1 = grp["precipitation_sum"].shift(-1)
    p2 = grp["precipitation_sum"].shift(-2)

    one_day = pd.Timedelta(days=1)
    contiguous = (d1 - d0 == one_day) & (d2 - d1 == one_day)
    valid_vals = p0.notna() & p1.notna() & p2.notna()

    p3d = (p0 + p1 + p2).where(contiguous & valid_vals)
    wet_3d = dedup.assign(p3d=p3d).dropna(subset=["p3d"])
    wet_3d = wet_3d[wet_3d["p3d"] >= RAIN_3D_MIN_MM]
    if wet_3d.empty:
        return empty_res

    wet_grouped = wet_3d.groupby("commune_code")["p3d"]
    q3d = wet_grouped.quantile(QUANTILES).unstack()
    q3d.columns = cols
    n_3d = wet_grouped.size()
    q3d.loc[n_3d.reindex(q3d.index, fill_value=0) < min_rain_days] = float("nan")
    return q3d.reindex(communes)


def _compute_annual_heat_thresholds(
    clean: pd.DataFrame,
    *,
    min_heat_days: int = MIN_HEAT_DAYS,
) -> pd.DataFrame:
    """Calcule les quantiles annuels P80/P90/P95 de `tmax` par commune (plancher anti-faux positifs hiver)."""
    cols = ["ann_heat_p80", "ann_heat_p90", "ann_heat_p95"]
    communes = clean["commune_code"].drop_duplicates()
    valid_heat = clean.dropna(subset=["temperature_2m_max"])
    if valid_heat.empty:
        return pd.DataFrame(index=pd.Index(communes, name="commune_code"), columns=cols, dtype=float)

    heat_grouped = valid_heat.groupby("commune_code")["temperature_2m_max"]
    q_ann = heat_grouped.quantile(ANNUAL_HEAT_QUANTILES).unstack()
    q_ann.columns = cols
    n_days = heat_grouped.size()
    q_ann.loc[n_days.reindex(q_ann.index, fill_value=0) < min_heat_days] = float("nan")
    return q_ann.reindex(communes)


def compute_thresholds(
    df: pd.DataFrame,
    *,
    min_rain_days: int = MIN_RAIN_DAYS,
    min_heat_days: int = MIN_HEAT_DAYS,
) -> pd.DataFrame:
    """Calcule les seuils mensuels P65/P80/P90, 3 jours P65/P80/P90 et annuels P80/P90/P95 par commune.

    Règles statistiques appliquées :
    - Chaleur mensuelle (`tmax`) : calculée sur tous les jours valides du mois (`>= min_heat_days`).
    - Chaleur annuelle (`ann_heat_p80/90/95`) : calculée par commune sur tous les jours valides (`>= min_heat_days`).
    - Pluie mensuelle 24h (`precip`) : calculée uniquement sur les jours pluvieux (`>= 1.0 mm`, `>= min_rain_days`).
    - Pluie cumulée 3 jours (`rain_3d_p65/80/90`) : calculée par commune sur les fenêtres continues de
      3 jours avec cumul `>= 3.0 mm` (`>= min_rain_days`).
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

    # Chaleur mensuelle : jours avec tmax valide uniquement, sous garde-fou d'effectif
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

    # Pluie mensuelle 24h : jours pluvieux (>= 1.0 mm) uniquement, avec garde-fou MIN_RAIN_DAYS
    wet = clean[clean["precipitation_sum"] >= RAIN_MIN_MM]
    if wet.empty:
        rain = pd.DataFrame(index=base_index, columns=["rain_p65", "rain_p80", "rain_p90"], dtype=float)
    else:
        rain_grouped = wet.groupby(["commune_code", "month"])["precipitation_sum"]
        rain = rain_grouped.quantile(QUANTILES).unstack()
        rain.columns = ["rain_p65", "rain_p80", "rain_p90"]
        n_rain_days = rain_grouped.size()
        rain.loc[n_rain_days.reindex(rain.index, fill_value=0) < min_rain_days] = float("nan")

    # Seuils cumulés 3 jours & plancher thermique annuel par commune
    rain_3d = _compute_rain_3d_thresholds(clean, min_rain_days=min_rain_days)
    ann_heat = _compute_annual_heat_thresholds(clean, min_heat_days=min_heat_days)

    result = heat.join(rain, how="left").reset_index()
    result = result.merge(rain_3d.reset_index(), on="commune_code", how="left")
    result = result.merge(ann_heat.reset_index(), on="commune_code", how="left")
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
