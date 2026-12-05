"""Calcul du danger météorologique (indicateurs séparés pluie 24h/3j et chaleur + compatibilité Hakima)."""

from __future__ import annotations

import numpy as np
import pandas as pd

RAIN_MIN_MM = 1.0      # en dessous, ce n'est pas un jour pluvieux (24h)
RAIN_3D_MIN_MM = 3.0   # cumul minimal sur 3 jours pour un épisode pluvieux
MIN_PRECIP_MM = 0.0
MIN_TEMP_C = -50.0
MAX_TEMP_C = 60.0

DATA_AVAILABLE = "DATA_AVAILABLE"
DATA_INSUFFICIENT = "DATA_INSUFFICIENT"
DATA_UNAVAILABLE = "DATA_UNAVAILABLE"

QUALITY_COMPLETE = "COMPLETE"
QUALITY_PARTIAL = "PARTIAL"
QUALITY_UNAVAILABLE = "UNAVAILABLE"

PATTERN_PIC_24H = "pic_intense_24h"
PATTERN_ACCUM_3D = "accumulation_previsionnelle_3j"
PATTERN_AUCUN = "aucun_danger"
PATTERN_INSUFFISANT = "donnees_insuffisantes"

THRESHOLD_COLS = [
    "rain_p65",
    "rain_p80",
    "rain_p90",
    "heat_p65",
    "heat_p80",
    "heat_p90",
]
RAIN_3D_THRESHOLD_COLS = [
    "rain_3d_p65",
    "rain_3d_p80",
    "rain_3d_p90",
]
ANNUAL_HEAT_THRESHOLD_COLS = [
    "ann_heat_p80",
    "ann_heat_p90",
    "ann_heat_p95",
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


def compute_rain_24h(df: pd.DataFrame) -> pd.DataFrame:
    """Évalue indépendamment la fenêtre pluie sur 24 heures (`precip_24h`, `rain_level_24h`)."""
    out = pd.DataFrame(index=df.index)
    precip = (
        pd.to_numeric(df["precip_mm"], errors="coerce")
        if "precip_mm" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    r65 = (
        pd.to_numeric(df["rain_p65"], errors="coerce")
        if "rain_p65" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    r80 = (
        pd.to_numeric(df["rain_p80"], errors="coerce")
        if "rain_p80" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    r90 = (
        pd.to_numeric(df["rain_p90"], errors="coerce")
        if "rain_p90" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )

    valid_precip = precip.notna() & np.isfinite(precip) & (precip >= MIN_PRECIP_MM)
    valid_thr = _valid_thresholds(r65, r80, r90)

    levels, status = _classify_component(
        precip,
        r65,
        r80,
        r90,
        valid_values=valid_precip,
        valid_thresholds=valid_thr,
        below_min_rain=(precip < RAIN_MIN_MM),
    )
    out["precip_24h"] = precip.where(valid_precip, np.nan).astype(float)
    out["rain_level_24h"] = levels
    out["rain_status_24h"] = status
    return out


def compute_forecast_3d_rain(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule le cumul prévisionnel 3 jours (`J + J+1 + J+2`) et `rain_level_forecast_3d`.

    Conditions strictes :
    - Nécessite les trois dates exactes `d`, `d + 1j`, `d + 2j` pour la même commune
      (et le même `forecast_issued_on` si la colonne est fournie).
    - Aucune date ne doit être dupliquée.
    - Les trois valeurs de précipitation doivent être valides (`>= 0`, finies, non NULL).
    - Si une date ou valeur manque ou est dupliquée -> `precip_forecast_3d = NaN` et `DATA_UNAVAILABLE`.
    """
    out = pd.DataFrame(index=df.index)
    precip_fc_3d = pd.Series(np.nan, index=df.index, dtype=float)

    if "target_date" in df.columns and not df.empty:
        precip = (
            pd.to_numeric(df["precip_mm"], errors="coerce")
            if "precip_mm" in df.columns
            else pd.Series(np.nan, index=df.index, dtype=float)
        )
        valid_precip = precip.notna() & np.isfinite(precip) & (precip >= MIN_PRECIP_MM)
        td = pd.to_datetime(df["target_date"], errors="coerce").dt.normalize()

        group_parts: list[pd.Series] = []
        if "commune_code" in df.columns:
            group_parts.append(df["commune_code"].fillna("").astype(str).str.strip())
        if "forecast_issued_on" in df.columns:
            group_parts.append(
                pd.to_datetime(df["forecast_issued_on"], errors="coerce").dt.normalize().astype(str)
            )

        if group_parts:
            grp_key = group_parts[0]
            for extra in group_parts[1:]:
                grp_key = grp_key + "|" + extra
        else:
            grp_key = pd.Series("_SINGLE_", index=df.index, dtype="object")

        valid_date = td.notna()
        key_df = pd.DataFrame({"grp": grp_key, "td": td}, index=df.index)
        dup_mask = valid_date & key_df.duplicated(subset=["grp", "td"], keep=False)

        # Référentiel sans ambiguïté : uniquement les (groupe, date) uniques
        unique_ok = valid_date & ~dup_mask
        dup_pairs: set[tuple[str, pd.Timestamp]] = set(
            zip(key_df.loc[dup_mask, "grp"], key_df.loc[dup_mask, "td"])
        )

        lookup: dict[tuple[str, pd.Timestamp], float | None] = {}
        for gk, dt_val, val, ok_v in zip(
            key_df.loc[unique_ok, "grp"],
            key_df.loc[unique_ok, "td"],
            precip.loc[unique_ok],
            valid_precip.loc[unique_ok],
        ):
            lookup[(gk, dt_val)] = float(val) if bool(ok_v) else None

        one_day = pd.Timedelta(days=1)
        two_days = pd.Timedelta(days=2)
        computed_3d = []
        for idx in df.index:
            if not bool(valid_date.loc[idx]):
                computed_3d.append(np.nan)
                continue
            gk = key_df.loc[idx, "grp"]
            d0 = key_df.loc[idx, "td"]
            d1 = d0 + one_day
            d2 = d0 + two_days
            if any((gk, dt_i) in dup_pairs for dt_i in (d0, d1, d2)):
                computed_3d.append(np.nan)
                continue
            v0 = lookup.get((gk, d0))
            v1 = lookup.get((gk, d1))
            v2 = lookup.get((gk, d2))
            if v0 is None or v1 is None or v2 is None:
                computed_3d.append(np.nan)
            else:
                computed_3d.append(round(v0 + v1 + v2, 6))
        precip_fc_3d = pd.Series(computed_3d, index=df.index, dtype=float)

    t3_65 = (
        pd.to_numeric(df["rain_3d_p65"], errors="coerce")
        if "rain_3d_p65" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    t3_80 = (
        pd.to_numeric(df["rain_3d_p80"], errors="coerce")
        if "rain_3d_p80" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    t3_90 = (
        pd.to_numeric(df["rain_3d_p90"], errors="coerce")
        if "rain_3d_p90" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )

    valid_3d_val = precip_fc_3d.notna() & np.isfinite(precip_fc_3d) & (precip_fc_3d >= MIN_PRECIP_MM)
    valid_3d_thr = _valid_thresholds(t3_65, t3_80, t3_90)

    levels_3d, status_3d = _classify_component(
        precip_fc_3d,
        t3_65,
        t3_80,
        t3_90,
        valid_values=valid_3d_val,
        valid_thresholds=valid_3d_thr,
        below_min_rain=(precip_fc_3d < RAIN_3D_MIN_MM),
    )

    out["precip_forecast_3d"] = precip_fc_3d
    out["rain_level_forecast_3d"] = levels_3d
    out["rain_status_forecast_3d"] = status_3d
    return out


def compute_rain_danger(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule `rain_danger_score` indépendamment de la chaleur via les fenêtres 24h et 3j."""
    r24 = compute_rain_24h(df)
    r3d = compute_forecast_3d_rain(df)

    out = pd.concat([r24, r3d], axis=1)
    l24 = out["rain_level_24h"]
    l3d = out["rain_level_forecast_3d"]
    st24 = out["rain_status_24h"]
    st3d = out["rain_status_forecast_3d"]

    ok24 = st24 == DATA_AVAILABLE
    ok3d = st3d == DATA_AVAILABLE
    any_ok = ok24 | ok3d
    both_ok = ok24 & ok3d

    rain_score = pd.Series(pd.NA, index=df.index, dtype="Int64")
    if any_ok.any():
        v24 = l24.fillna(-1).astype(int)
        v3d = l3d.fillna(-1).astype(int)
        rain_score.loc[any_ok] = np.maximum(v24.loc[any_ok], v3d.loc[any_ok])

    rain_quality = pd.Series(QUALITY_UNAVAILABLE, index=df.index, dtype="object")
    rain_quality = rain_quality.mask(any_ok & ~both_ok, QUALITY_PARTIAL)
    rain_quality = rain_quality.mask(both_ok, QUALITY_COMPLETE)

    has_insufficient_thr = (st24 == DATA_INSUFFICIENT) | (st3d == DATA_INSUFFICIENT)
    rain_status = pd.Series(DATA_UNAVAILABLE, index=df.index, dtype="object")
    rain_status = rain_status.mask(~any_ok & has_insufficient_thr, DATA_INSUFFICIENT)
    rain_status = rain_status.mask(any_ok, DATA_AVAILABLE)

    # Motif descriptif sans double comptage
    pattern = pd.Series(PATTERN_INSUFFISANT, index=df.index, dtype="object")
    is_zero = any_ok & (rain_score == 0)
    is_3d_dom = any_ok & (rain_score > 0) & ok3d & (l3d.fillna(-1) == rain_score.fillna(-2)) & (~ok24 | (l3d.fillna(-1) > l24.fillna(-1)))
    is_24_dom = any_ok & (rain_score > 0) & ~is_3d_dom
    pattern = pattern.mask(is_24_dom, PATTERN_PIC_24H)
    pattern = pattern.mask(is_3d_dom, PATTERN_ACCUM_3D)
    pattern = pattern.mask(is_zero, PATTERN_AUCUN)

    out["rain_danger_score"] = rain_score
    out["rain_status"] = rain_status
    out["rain_quality"] = rain_quality
    out["rain_pattern"] = pattern
    return out


def compute_heat_danger(
    df: pd.DataFrame,
    *,
    use_annual_floor: bool | None = None,
) -> pd.DataFrame:
    """Calcule `heat_danger_score` indépendamment de la pluie (seuils mensuels + plancher annuel).

    Si les colonnes annuelles (`ann_heat_p80`, `ann_heat_p90`, `ann_heat_p95`) sont présentes
    (ou `use_annual_floor=True`), le seuil effectif vaut `max(mensuel, annuel)` pour éliminer
    les fausses alertes hivernales ; si un seuil nécessaire manque, renvoie `pd.NA` (`DATA_INSUFFICIENT`).
    """
    out = pd.DataFrame(index=df.index)
    tmax = (
        pd.to_numeric(df["tmax_c"], errors="coerce")
        if "tmax_c" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    h65 = (
        pd.to_numeric(df["heat_p65"], errors="coerce")
        if "heat_p65" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    h80 = (
        pd.to_numeric(df["heat_p80"], errors="coerce")
        if "heat_p80" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )
    h90 = (
        pd.to_numeric(df["heat_p90"], errors="coerce")
        if "heat_p90" in df.columns
        else pd.Series(np.nan, index=df.index, dtype=float)
    )

    valid_tmax = tmax.notna() & np.isfinite(tmax) & tmax.between(MIN_TEMP_C, MAX_TEMP_C)
    valid_monthly_thr = _valid_thresholds(h65, h80, h90)

    has_annual_cols = all(col in df.columns for col in ANNUAL_HEAT_THRESHOLD_COLS)
    apply_annual = has_annual_cols if use_annual_floor is None else use_annual_floor

    if apply_annual:
        a80 = (
            pd.to_numeric(df["ann_heat_p80"], errors="coerce")
            if "ann_heat_p80" in df.columns
            else pd.Series(np.nan, index=df.index, dtype=float)
        )
        a90 = (
            pd.to_numeric(df["ann_heat_p90"], errors="coerce")
            if "ann_heat_p90" in df.columns
            else pd.Series(np.nan, index=df.index, dtype=float)
        )
        a95 = (
            pd.to_numeric(df["ann_heat_p95"], errors="coerce")
            if "ann_heat_p95" in df.columns
            else pd.Series(np.nan, index=df.index, dtype=float)
        )
        valid_annual_thr = _valid_thresholds(a80, a90, a95)
        valid_thr = valid_monthly_thr & valid_annual_thr
        eff_p65 = np.maximum(h65, a80)
        eff_p80 = np.maximum(h80, a90)
        eff_p90 = np.maximum(h90, a95)
    else:
        valid_thr = valid_monthly_thr
        eff_p65 = h65
        eff_p80 = h80
        eff_p90 = h90

    levels, status = _classify_component(
        tmax,
        eff_p65,
        eff_p80,
        eff_p90,
        valid_values=valid_tmax,
        valid_thresholds=valid_thr,
    )
    out["heat_danger_score"] = levels
    out["heat_status"] = status
    out["eff_heat_p65"] = eff_p65.where(valid_thr, np.nan).astype(float)
    out["eff_heat_p80"] = eff_p80.where(valid_thr, np.nan).astype(float)
    out["eff_heat_p90"] = eff_p90.where(valid_thr, np.nan).astype(float)
    return out


def _valid_discrete_danger(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Convertit un score discret (0..3) en float64 et retourne son masque de validite."""
    vals = pd.to_numeric(series, errors="coerce").astype(float)
    valid = vals.notna() & np.isfinite(vals) & (vals >= 0.0) & (vals <= 3.0) & (vals == np.floor(vals))
    return vals, valid


def compute_combined_weather_danger(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule le danger meteo normalise et combine `M = 1 - (1 - R) * (1 - H)`.

    - Reutilise `rain_danger_score` et `heat_danger_score` existants s'ils sont presents
      (sinon appelle `compute_rain_danger` / `compute_heat_danger` sans modifier leurs regles).
    - Respecte strictement les `NULL` : aucune imputation par `0`. Si `rain_danger_score` ou
      `heat_danger_score` manque (ou n'est pas `DATA_AVAILABLE`), `M` reste `NaN`.
    """
    out = pd.DataFrame(index=df.index)

    if "rain_danger_score" in df.columns:
        rain_raw = df["rain_danger_score"]
        rain_st = df["rain_status"] if "rain_status" in df.columns else None
    else:
        rain_df = compute_rain_danger(df)
        rain_raw = rain_df["rain_danger_score"]
        rain_st = rain_df["rain_status"]

    if "heat_danger_score" in df.columns:
        heat_raw = df["heat_danger_score"]
        heat_st = df["heat_status"] if "heat_status" in df.columns else None
    else:
        heat_df = compute_heat_danger(df)
        heat_raw = heat_df["heat_danger_score"]
        heat_st = heat_df["heat_status"]

    rain_vals, rain_valid = _valid_discrete_danger(rain_raw)
    heat_vals, heat_valid = _valid_discrete_danger(heat_raw)

    if rain_st is not None:
        rain_valid = rain_valid & (rain_st == DATA_AVAILABLE)
    if heat_st is not None:
        heat_valid = heat_valid & (heat_st == DATA_AVAILABLE)

    rain_norm = (rain_vals / 3.0).where(rain_valid, np.nan).astype(float)
    heat_norm = (heat_vals / 3.0).where(heat_valid, np.nan).astype(float)

    both_ok = rain_valid & heat_valid
    combined_vals = 1.0 - (1.0 - rain_norm) * (1.0 - heat_norm)
    combined = combined_vals.clip(lower=0.0, upper=1.0).where(both_ok, np.nan).astype(float)

    # Statut explicite du danger combine sans jamais masquer une donnee manquante
    rain_eff_st = (
        rain_st.astype("object")
        if rain_st is not None
        else pd.Series(np.where(rain_valid, DATA_AVAILABLE, DATA_UNAVAILABLE), index=df.index, dtype="object")
    )
    heat_eff_st = (
        heat_st.astype("object")
        if heat_st is not None
        else pd.Series(np.where(heat_valid, DATA_AVAILABLE, DATA_UNAVAILABLE), index=df.index, dtype="object")
    )
    any_unavail = (rain_eff_st == DATA_UNAVAILABLE) | (heat_eff_st == DATA_UNAVAILABLE) | (~rain_valid & (rain_eff_st == DATA_AVAILABLE)) | (~heat_valid & (heat_eff_st == DATA_AVAILABLE))
    combined_status = pd.Series(DATA_AVAILABLE, index=df.index, dtype="object")
    combined_status = combined_status.where(both_ok, DATA_INSUFFICIENT)
    combined_status = combined_status.where(~any_unavail, DATA_UNAVAILABLE)

    out["rain_norm"] = rain_norm
    out["heat_norm"] = heat_norm
    out["weather_danger_combined"] = combined
    out["weather_combined_status"] = combined_status
    return out


def compute_danger(df: pd.DataFrame) -> pd.DataFrame:
    """Calcule les indicateurs séparés (`rain_danger_score`, `heat_danger_score`), le danger combiné et préserve le contrat historique.

    Règles de fiabilité et de compatibilité :
    - `rain_danger_score` (24h + prévisionnel 3j) et `heat_danger_score` (mensuel + plancher annuel)
      sont calculés de façon totalement indépendante : un aléa indisponible ne bloque jamais l'autre.
    - `rain_norm` (`R`), `heat_norm` (`H`) et `weather_danger_combined` (`M = 1 - (1-R)(1-H)`)
      réutilisent `rain_danger_score` et `heat_danger_score` en respectant strictement les `NULL`.
    - Les colonnes historiques (`rain_level`, `heat_level`, `danger`, `dominant`, `weather_status`)
      conservent leur contrat et leur sémantique exacte pour les consommateurs existants (score global
      d'Hakima : `score = danger * classe_trajet`).
    """
    out = df.copy()
    for col in REQUIRED_INPUT_COLS:
        if col not in out.columns:
            out[col] = np.nan
        out[col] = pd.to_numeric(out[col], errors="coerce")

    rain_res = compute_rain_danger(out)
    heat_res = compute_heat_danger(out)

    for col in rain_res.columns:
        out[col] = rain_res[col]
    for col in heat_res.columns:
        out[col] = heat_res[col]

    combined_res = compute_combined_weather_danger(out)
    for col in combined_res.columns:
        out[col] = combined_res[col]

    # Colonnes historiques pour compatibilité stricte du contrat global d'Hakima
    precip = out["precip_mm"]
    tmax = out["tmax_c"]
    valid_precip = precip.notna() & np.isfinite(precip) & (precip >= MIN_PRECIP_MM)
    valid_tmax = tmax.notna() & np.isfinite(tmax) & tmax.between(MIN_TEMP_C, MAX_TEMP_C)
    valid_rain_thr = _valid_thresholds(out["rain_p65"], out["rain_p80"], out["rain_p90"])
    valid_heat_thr = _valid_thresholds(out["heat_p65"], out["heat_p80"], out["heat_p90"])

    legacy_rain_levels = out["rain_level_24h"]
    legacy_rain_status = out["rain_status_24h"]
    legacy_heat_levels, legacy_heat_status = _classify_component(
        tmax,
        out["heat_p65"],
        out["heat_p80"],
        out["heat_p90"],
        valid_values=valid_tmax,
        valid_thresholds=valid_heat_thr,
    )

    # Note : si les seuils mensuels pluie manquent mais qu'aucune valeur pluie n'est valide,
    # legacy_rain_status est déjà DATA_UNAVAILABLE (ordre strict dans _classify_component).
    _ = valid_precip, valid_rain_thr  # variables vérifiées via compute_rain_24h

    out["rain_level"] = legacy_rain_levels
    out["heat_level"] = legacy_heat_levels

    both_available = (legacy_rain_status == DATA_AVAILABLE) & (legacy_heat_status == DATA_AVAILABLE)
    any_unavailable = (legacy_rain_status == DATA_UNAVAILABLE) | (legacy_heat_status == DATA_UNAVAILABLE)

    weather_status = pd.Series(DATA_AVAILABLE, index=out.index, dtype="object")
    weather_status = weather_status.where(both_available, DATA_INSUFFICIENT)
    weather_status = weather_status.where(~any_unavailable, DATA_UNAVAILABLE)
    out["weather_status"] = weather_status

    danger = pd.Series(pd.NA, index=out.index, dtype="Int64")
    dominant = pd.Series([None] * len(out), index=out.index, dtype="object")

    if both_available.any():
        r_ok = legacy_rain_levels.loc[both_available].astype(int)
        h_ok = legacy_heat_levels.loc[both_available].astype(int)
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
