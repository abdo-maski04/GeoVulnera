"""Calculs analytiques, contrôles qualité et graphiques pour Weather & Vulnerability (GeoVulnera TTA).

Règles d'intégrité strictes :
- Jointures exclusives sur `commune_code` (jamais sur `name_fr`).
- Aucune donnée manquante (`NULL`/`NaN`) n'est convertie en `0`.
- Aucun score global, niveau ou danger n'est recalculé dans l'interface : seules les
  valeurs validées et stockées dans PostgreSQL (`weather.risk_daily`) sont restituées.
- Les prévisions Open-Meteo sont explicitement identifiées comme telles (jamais
  présentées comme des observations historiques).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from shapely.geometry import shape
from weather_data_loader import (
    HEAT_DISCRETE_COLORS,
    RAIN_CONTINUOUS_PALETTE,
    RAIN_RISK_PALETTE,
    RISK_SCORE_COLORS,
    TEMP_WIND_PALETTE,
    UNAVAILABLE_COLOR,
)
from wellnest_theme import WELLNEST_FONT_STACK, WELLNEST_PALETTE

ANALYSIS_MODES: tuple[tuple[str, str], ...] = (
    ("operational", "Vue Opérationnelle"),
    ("analytical", "Vue Analytique"),
    ("detailed", "Vue Détaillée"),
)
ANALYSIS_MODE_KEYS = {label: key for key, label in ANALYSIS_MODES}
ANALYSIS_MODE_LABELS = {key: label for key, label in ANALYSIS_MODES}

def _libelle_score_row(row) -> str:
    """Libellé du score affiché (D-021) ; repli explicite sur 0-9 uniquement si V3 indisponible."""
    try:
        from score_provider import libelle_score

        return libelle_score(row)
    except Exception:  # pragma: no cover
        try:
            from app.score_provider import libelle_score

            return libelle_score(row)
        except Exception:
            sc = row.get("score")
            return f"{sc}/9" if sc is not None and pd.notna(sc) else "Indisponible"


def _calculer_v3_row(row: dict[str, Any]) -> tuple[float | None, str | None]:
    """Calcule `(score_global, niveau_global)` via `score_provider` sans mélanger avec 0-9."""
    try:
        from score_provider import niveau_affiche, score_calcule
    except Exception:  # pragma: no cover
        try:
            from app.score_provider import niveau_affiche, score_calcule
        except Exception:
            return None, None
    sc_base = _clean_float(row.get("score_global"))
    if sc_base is not None:
        return sc_base, _clean_str(row.get("niveau_global")) or niveau_affiche(row)
    sc_calc, niv_calc, _ = score_calcule(row)
    return sc_calc, niv_calc


VALID_RISK_SCORES: tuple[int, ...] = (0, 1, 2, 3, 4, 6, 9)
RISK_LEVEL_ORDER: tuple[str, ...] = ("rouge", "orange", "jaune", "vert")
RISK_LEVEL_LABELS_V3: dict[str, str] = {
    "rouge": "Rouge — Critique (S ≥ 85)",
    "orange": "Orange — Élevé (50 ≤ S < 85)",
    "jaune": "Jaune — Vigilance (25 ≤ S < 50)",
    "vert": "Vert — Faible (S < 25)",
}
RISK_LEVEL_LABELS_LEGACY: dict[str, str] = {
    "rouge": "Rouge — Critique (6–9)",
    "orange": "Orange — Élevé (3–4)",
    "jaune": "Jaune — Modéré (1–2)",
    "vert": "Vert — Faible (0)",
}
RISK_LEVEL_LABELS: dict[str, str] = RISK_LEVEL_LABELS_V3
RISK_LEVEL_COLORS: dict[str, str] = {
    "rouge": "#DC2626",
    "orange": "#F97316",
    "jaune": "#F59E0B",
    "vert": "#10B981",
}

RAIN_CLASS_ORDER: tuple[str, ...] = (
    "Sec (0 mm)",
    "Faible (>0–5 mm)",
    "Modérée (5–15 mm)",
    "Forte (15–30 mm)",
    "Extrême (>30 mm)",
    "Indisponible",
)
TEMP_CLASS_ORDER: tuple[str, ...] = (
    "Frais (<15 °C)",
    "Doux (15–25 °C)",
    "Chaud (25–32 °C)",
    "Très chaud (32–38 °C)",
    "Caniculaire (>38 °C)",
    "Indisponible",
)


def _clean_str(val: Any) -> str | None:
    if val is None or isinstance(val, bool):
        return None
    text = str(val).strip()
    if not text or text.lower() in {"none", "nan", "nat"}:
        return None
    return text


def _clean_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return out


def _clean_int(val: Any) -> int | None:
    f_val = _clean_float(val)
    return int(round(f_val)) if f_val is not None else None


def _exceedance_tier(
    value: float | None,
    p65: float | None,
    p80: float | None,
    p90: float | None,
) -> tuple[str | None, float | None]:
    """Retourne `(palier_depasse, valeur_seuil)` sans extrapoler si un seuil manque."""
    if value is None:
        return None, None
    if p90 is not None and value >= p90:
        return "P90", p90
    if p80 is not None and value >= p80:
        return "P80", p80
    if p65 is not None and value >= p65:
        return "P65", p65
    if p65 is not None or p80 is not None or p90 is not None:
        return "Sous P65", p65
    return None, None


def _classify_rain_intensity(precip_mm: float | None) -> str:
    if precip_mm is None:
        return "Indisponible"
    if precip_mm <= 0.0:
        return "Sec (0 mm)"
    if precip_mm <= 5.0:
        return "Faible (>0–5 mm)"
    if precip_mm <= 15.0:
        return "Modérée (5–15 mm)"
    if precip_mm <= 30.0:
        return "Forte (15–30 mm)"
    return "Extrême (>30 mm)"


def _classify_tmax(tmax_c: float | None) -> str:
    if tmax_c is None:
        return "Indisponible"
    if tmax_c < 15.0:
        return "Frais (<15 °C)"
    if tmax_c < 25.0:
        return "Doux (15–25 °C)"
    if tmax_c < 32.0:
        return "Chaud (25–32 °C)"
    if tmax_c <= 38.0:
        return "Très chaud (32–38 °C)"
    return "Caniculaire (>38 °C)"


def compute_spatial_exposure_lookup(
    commune_geojson: dict[str, Any] | None,
    aux_layers: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """Calcule les intersections géométriques réelles par `commune_code` (ABHL & hydro)."""
    if not commune_geojson or not aux_layers:
        return {}

    flood_shapes: list[tuple[str, Any]] = []
    for feat in (aux_layers.get("flood_geojson") or {}).get("features", []):
        geom = feat.get("geometry")
        if not geom:
            continue
        try:
            shp = shape(geom)
            if not shp.is_empty:
                props = feat.get("properties") or {}
                name = str(props.get("nom") or props.get("categorie") or "Zone inondable ABHL")
                flood_shapes.append((name, shp))
        except Exception:
            continue

    hydro_shapes: list[tuple[str, Any]] = []
    for feat in (aux_layers.get("hydro_rivers_geojson") or {}).get("features", []):
        geom = feat.get("geometry")
        if not geom:
            continue
        try:
            shp = shape(geom)
            if not shp.is_empty:
                props = feat.get("properties") or {}
                name = str(props.get("nom") or props.get("name") or "Cours d'eau principal")
                hydro_shapes.append((name, shp))
        except Exception:
            continue

    result: dict[str, dict[str, Any]] = {}
    for feat in commune_geojson.get("features", []):
        props = feat.get("properties") or {}
        code = str(props.get("commune_code") or "").strip()
        geom = feat.get("geometry")
        if not code or not geom:
            continue
        try:
            c_shp = shape(geom)
            if c_shp.is_empty:
                continue
        except Exception:
            continue

        f_names = [name for name, f_shp in flood_shapes if c_shp.intersects(f_shp)]
        h_names = [name for name, h_shp in hydro_shapes if c_shp.intersects(h_shp)]
        result[code] = {
            "flood_zone_overlap": bool(f_names),
            "flood_zone_names": f_names,
            "hydro_river_overlap": bool(h_names),
            "hydro_river_names": h_names,
        }
    return result


def build_date_commune_dataframe(
    dataset: dict[str, Any],
    selected_date: str | None,
    spatial_lookup: dict[str, dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """Construit le tableau analytique complet des 146 communes pour `selected_date`."""
    communes = dataset.get("communes") or []
    travel_lookup = dataset.get("travel_lookup") or {}
    date_records = (dataset.get("records_by_date") or {}).get(selected_date or "", {})
    if spatial_lookup is None:
        spatial_lookup = compute_spatial_exposure_lookup(
            dataset.get("geojson"),
            dataset.get("aux_layers"),
        )

    rows: list[dict[str, Any]] = []
    for commune in communes:
        code = str(commune.get("commune_code") or "").strip()
        rec = date_records.get(code)
        tt = travel_lookup.get(code) or {}
        sp = spatial_lookup.get(code) or {}

        precip_mm = _clean_float(rec.get("precip_mm")) if rec else None
        tmax_c = _clean_float(rec.get("tmax_c")) if rec else None
        delta_24h = _clean_float(rec.get("delta_tmax_24h")) if rec else None

        r_p65 = _clean_float(rec.get("rain_p65")) if rec else None
        r_p80 = _clean_float(rec.get("rain_p80")) if rec else None
        r_p90 = _clean_float(rec.get("rain_p90")) if rec else None
        r3_p65 = _clean_float(rec.get("rain_3d_p65")) if rec else None
        r3_p80 = _clean_float(rec.get("rain_3d_p80")) if rec else None
        r3_p90 = _clean_float(rec.get("rain_3d_p90")) if rec else None
        h_p65 = _clean_float(rec.get("heat_p65")) if rec else None
        h_p80 = _clean_float(rec.get("heat_p80")) if rec else None
        h_p90 = _clean_float(rec.get("heat_p90")) if rec else None
        a_h80 = _clean_float(rec.get("ann_heat_p80")) if rec else None
        a_h90 = _clean_float(rec.get("ann_heat_p90")) if rec else None
        a_h95 = _clean_float(rec.get("ann_heat_p95")) if rec else None
        eff_h65 = max(h_p65, a_h80) if (h_p65 is not None and a_h80 is not None) else h_p65
        eff_h80 = max(h_p80, a_h90) if (h_p80 is not None and a_h90 is not None) else h_p80
        eff_h90 = max(h_p90, a_h95) if (h_p90 is not None and a_h95 is not None) else h_p90

        rain_level = _clean_int(rec.get("rain_level")) if rec else None
        heat_level = _clean_int(rec.get("heat_level")) if rec else None
        rain_danger_score = _clean_int(rec.get("rain_danger_score")) if rec else None
        heat_danger_score = _clean_int(rec.get("heat_danger_score")) if rec else None
        rain_status = _clean_str(rec.get("rain_status")) if rec else None
        heat_status = _clean_str(rec.get("heat_status")) if rec else None
        danger = _clean_int(rec.get("danger")) if rec else None
        score = _clean_int(rec.get("score")) if rec else None
        niveau = rec.get("niveau") if rec else None
        data_status = (rec.get("data_status") if rec else None) or "DATA_UNAVAILABLE"

        temps_min_val = _clean_float(tt.get("temps_min"))
        classe_trajet = _clean_int(rec.get("classe_trajet") if rec else None)
        if classe_trajet is None:
            classe_trajet = _clean_int(tt.get("classe_trajet"))

        score_global_val, niveau_global_val = _calculer_v3_row(
            {
                "data_status": data_status,
                "score_global": rec.get("score_global") if rec else None,
                "niveau_global": rec.get("niveau_global") if rec else None,
                "rain_danger_score": rain_danger_score,
                "heat_danger_score": heat_danger_score,
                "rain_status": rain_status,
                "heat_status": heat_status,
                "rain_level": rain_level,
                "heat_level": heat_level,
                "temps_min": temps_min_val,
            }
        )
        pop_val = _clean_int(commune.get("population_2024"))
        pop_exposee_val = (
            int(round(float(pop_val) * float(score_global_val) / 100.0))
            if (pop_val is not None and score_global_val is not None)
            else None
        )

        rain_tier, rain_thr_val = _exceedance_tier(precip_mm, r_p65, r_p80, r_p90)
        heat_tier, heat_thr_val = _exceedance_tier(tmax_c, eff_h65, eff_h80, eff_h90)

        flood_overlap = bool(sp.get("flood_zone_overlap"))
        hydro_overlap = bool(sp.get("hydro_river_overlap"))

        is_available = data_status == "DATA_AVAILABLE" and score is not None
        has_persisted_v3 = rec is not None and _clean_float(rec.get("score_global")) is not None
        has_separated_wx = rain_status is not None or heat_status is not None
        if has_persisted_v3 or has_separated_wx:
            is_alerted = bool(score_global_val is not None and niveau_global_val in {"jaune", "orange", "rouge"})
        else:
            is_alerted = bool(is_available and score >= 3)
        if rain_status is not None:
            rain_exceeded = bool(rain_status == "DATA_AVAILABLE" and rain_danger_score is not None and rain_danger_score >= 1)
        else:
            rain_exceeded = rain_tier in ("P65", "P80", "P90")
        if heat_status is not None:
            heat_exceeded = bool(heat_status == "DATA_AVAILABLE" and heat_danger_score is not None and heat_danger_score >= 1)
        else:
            heat_exceeded = heat_tier in ("P65", "P80", "P90")

        is_hotspot = bool(
            (is_available and score >= 4)
            or (is_available and danger is not None and danger >= 2 and flood_overlap)
            or (rain_tier in ("P80", "P90") and flood_overlap)
            or (heat_tier == "P90" and (classe_trajet or 0) >= 2)
        )

        pop_val = _clean_int(commune.get("population_2024"))
        rows.append(
            {
                "commune_code": code,
                "name_fr": commune.get("name_fr") or code,
                "province": commune.get("province") or "Non renseignée",
                "milieu": commune.get("milieu") or "Non renseigné",
                "population_2024": pop_val,
                "target_date": (rec.get("target_date") if rec else None) or selected_date,
                "forecast_issued_on": rec.get("forecast_issued_on") if rec else dataset.get("forecast_issued_on"),
                "computed_at": rec.get("computed_at") if rec else None,
                "has_record": rec is not None,
                "precip_mm": precip_mm,
                "tmax_c": tmax_c,
                "delta_tmax_24h": delta_24h,
                "rain_p65": r_p65,
                "rain_p80": r_p80,
                "rain_p90": r_p90,
                "rain_3d_p65": r3_p65,
                "rain_3d_p80": r3_p80,
                "rain_3d_p90": r3_p90,
                "heat_p65": h_p65,
                "heat_p80": h_p80,
                "heat_p90": h_p90,
                "ann_heat_p80": a_h80,
                "ann_heat_p90": a_h90,
                "ann_heat_p95": a_h95,
                "eff_heat_p65": eff_h65,
                "eff_heat_p80": eff_h80,
                "eff_heat_p90": eff_h90,
                "rain_level": rain_level,
                "heat_level": heat_level,
                "rain_danger_score": rain_danger_score,
                "heat_danger_score": heat_danger_score,
                "rain_status": rain_status,
                "heat_status": heat_status,
                "danger": danger,
                "dominant": rec.get("dominant") if rec else None,
                "temps_min": temps_min_val,
                "distance_km": _clean_float(tt.get("distance_km")),
                "hospital_name": tt.get("hospital_name"),
                "classe_trajet": classe_trajet,
                "score": score,
                "niveau": niveau,
                "score_global": score_global_val,
                "niveau_global": niveau_global_val,
                "population_exposee": pop_exposee_val,
                "raison": rec.get("raison") if rec else None,
                "data_status": data_status,
                "rain_exceedance_tier": rain_tier,
                "rain_exceedance_threshold": rain_thr_val,
                "heat_exceedance_tier": heat_tier,
                "heat_exceedance_threshold": heat_thr_val,
                "rain_exceeded": rain_exceeded,
                "heat_exceeded": heat_exceeded,
                "rain_class": _classify_rain_intensity(precip_mm),
                "temp_class": _classify_tmax(tmax_c),
                "flood_zone_overlap": flood_overlap,
                "flood_zone_names": ", ".join(sp.get("flood_zone_names") or []),
                "hydro_river_overlap": hydro_overlap,
                "hydro_river_names": ", ".join(sp.get("hydro_river_names") or []),
                "is_alerted": is_alerted,
                "is_hotspot": is_hotspot,
            }
        )

    return pd.DataFrame(rows)


def compute_weather_kpis(
    dataset: dict[str, Any],
    df_date: pd.DataFrame,
    selected_date: str | None,
) -> dict[str, Any]:
    """Calcule les KPI dynamiques pour `selected_date` sans jamais convertir NULL en 0."""
    total_communes = len(df_date) if not df_date.empty else len(dataset.get("communes") or [])
    if df_date.empty:
        return {
            "total_communes": total_communes,
            "covered_communes": 0,
            "available_communes": 0,
            "insufficient_communes": 0,
            "unavailable_communes": total_communes,
            "coverage_pct": 0.0 if total_communes else None,
            "avg_precip_mm": None,
            "precip_valid_count": 0,
            "avg_tmax_c": None,
            "tmax_valid_count": 0,
            "alerted_communes": 0 if dataset.get("source_status") == "CONNECTED" else None,
            "p65_exceedances": 0,
            "p80_exceedances": 0,
            "p90_exceedances": 0,
            "rain_p65_exceedances": 0,
            "rain_p80_exceedances": 0,
            "rain_p90_exceedances": 0,
            "heat_p65_exceedances": 0,
            "heat_p80_exceedances": 0,
            "heat_p90_exceedances": 0,
            "exposed_population_rouge": None,
            "alerted_population": None,
            "selected_date": selected_date,
        }

    precip_series = df_date["precip_mm"].dropna()
    tmax_series = df_date["tmax_c"].dropna()

    covered = int(df_date["has_record"].sum())
    avail_mask = df_date["data_status"] == "DATA_AVAILABLE"
    insuff_mask = df_date["data_status"] == "DATA_INSUFFICIENT"
    unavail_mask = df_date["data_status"] == "DATA_UNAVAILABLE"

    avail_count = int(avail_mask.sum())
    insuff_count = int(insuff_mask.sum())
    unavail_count = int(unavail_mask.sum())

    rain_p65 = int(
        ((df_date["precip_mm"].notna()) & (df_date["rain_p65"].notna()) & (df_date["precip_mm"] >= df_date["rain_p65"])).sum()
    )
    rain_p80 = int(
        ((df_date["precip_mm"].notna()) & (df_date["rain_p80"].notna()) & (df_date["precip_mm"] >= df_date["rain_p80"])).sum()
    )
    rain_p90 = int(
        ((df_date["precip_mm"].notna()) & (df_date["rain_p90"].notna()) & (df_date["precip_mm"] >= df_date["rain_p90"])).sum()
    )

    h65_col = "eff_heat_p65" if "eff_heat_p65" in df_date.columns and df_date["eff_heat_p65"].notna().any() else "heat_p65"
    h80_col = "eff_heat_p80" if "eff_heat_p80" in df_date.columns and df_date["eff_heat_p80"].notna().any() else "heat_p80"
    h90_col = "eff_heat_p90" if "eff_heat_p90" in df_date.columns and df_date["eff_heat_p90"].notna().any() else "heat_p90"

    heat_p65 = int(
        ((df_date["tmax_c"].notna()) & (df_date[h65_col].notna()) & (df_date["tmax_c"] >= df_date[h65_col])).sum()
    )
    heat_p80 = int(
        ((df_date["tmax_c"].notna()) & (df_date[h80_col].notna()) & (df_date["tmax_c"] >= df_date[h80_col])).sum()
    )
    heat_p90 = int(
        ((df_date["tmax_c"].notna()) & (df_date[h90_col].notna()) & (df_date["tmax_c"] >= df_date[h90_col])).sum()
    )

    any_p65 = int(
        (
            ((df_date["precip_mm"].notna()) & (df_date["rain_p65"].notna()) & (df_date["precip_mm"] >= df_date["rain_p65"]))
            | ((df_date["tmax_c"].notna()) & (df_date[h65_col].notna()) & (df_date["tmax_c"] >= df_date[h65_col]))
        ).sum()
    )
    any_p80 = int(
        (
            ((df_date["precip_mm"].notna()) & (df_date["rain_p80"].notna()) & (df_date["precip_mm"] >= df_date["rain_p80"]))
            | ((df_date["tmax_c"].notna()) & (df_date[h80_col].notna()) & (df_date["tmax_c"] >= df_date[h80_col]))
        ).sum()
    )
    any_p90 = int(
        (
            ((df_date["precip_mm"].notna()) & (df_date["rain_p90"].notna()) & (df_date["precip_mm"] >= df_date["rain_p90"]))
            | ((df_date["tmax_c"].notna()) & (df_date[h90_col].notna()) & (df_date["tmax_c"] >= df_date[h90_col]))
        ).sum()
    )

    alerted_count = int(df_date["is_alerted"].sum()) if avail_count > 0 else (0 if covered > 0 else None)

    has_sep_wx = (
        ("rain_status" in df_date.columns and df_date["rain_status"].notna().any())
        or ("heat_status" in df_date.columns and df_date["heat_status"].notna().any())
    )
    if has_sep_wx and "niveau_global" in df_date.columns and df_date["score_global"].notna().any():
        rouge_pop_series = df_date.loc[df_date["niveau_global"] == "rouge", "population_2024"].dropna()
    else:
        rouge_pop_series = df_date.loc[avail_mask & (df_date["niveau"] == "rouge"), "population_2024"].dropna()
    alert_pop_series = df_date.loc[df_date["is_alerted"], "population_2024"].dropna()
    exposed_pop_rouge = int(rouge_pop_series.sum()) if avail_count > 0 else None
    alerted_pop = int(alert_pop_series.sum()) if avail_count > 0 else None

    return {
        "total_communes": total_communes,
        "covered_communes": covered,
        "available_communes": avail_count,
        "insufficient_communes": insuff_count,
        "unavailable_communes": unavail_count,
        "coverage_pct": round(100.0 * avail_count / total_communes, 1) if total_communes else None,
        "avg_precip_mm": round(float(precip_series.mean()), 2) if len(precip_series) > 0 else None,
        "precip_valid_count": int(len(precip_series)),
        "avg_tmax_c": round(float(tmax_series.mean()), 2) if len(tmax_series) > 0 else None,
        "tmax_valid_count": int(len(tmax_series)),
        "alerted_communes": alerted_count,
        "p65_exceedances": any_p65,
        "p80_exceedances": any_p80,
        "p90_exceedances": any_p90,
        "rain_p65_exceedances": rain_p65,
        "rain_p80_exceedances": rain_p80,
        "rain_p90_exceedances": rain_p90,
        "heat_p65_exceedances": heat_p65,
        "heat_p80_exceedances": heat_p80,
        "heat_p90_exceedances": heat_p90,
        "exposed_population_rouge": exposed_pop_rouge,
        "alerted_population": alerted_pop,
        "selected_date": selected_date,
    }


def compute_distributions_and_top10(df_date: pd.DataFrame) -> dict[str, Any]:
    """Calcule les distributions (pluie, Tmax, seuils, scores 0–9, niveaux) et le Top 10."""
    if df_date.empty:
        return {
            "rain_distribution": [],
            "temp_distribution": [],
            "threshold_comparison": [],
            "score_distribution": [],
            "risk_level_summary": [],
            "insufficient_communes": pd.DataFrame(),
            "top10_exposed": pd.DataFrame(),
        }

    rain_counts = df_date["rain_class"].value_counts().to_dict()
    rain_dist = [
        {"classe": label, "communes": int(rain_counts.get(label, 0))}
        for label in RAIN_CLASS_ORDER
        if rain_counts.get(label, 0) > 0
    ]

    temp_counts = df_date["temp_class"].value_counts().to_dict()
    temp_dist = [
        {"classe": label, "communes": int(temp_counts.get(label, 0))}
        for label in TEMP_CLASS_ORDER
        if temp_counts.get(label, 0) > 0
    ]

    h65_c = "eff_heat_p65" if "eff_heat_p65" in df_date.columns and df_date["eff_heat_p65"].notna().any() else "heat_p65"
    h80_c = "eff_heat_p80" if "eff_heat_p80" in df_date.columns and df_date["eff_heat_p80"].notna().any() else "heat_p80"
    h90_c = "eff_heat_p90" if "eff_heat_p90" in df_date.columns and df_date["eff_heat_p90"].notna().any() else "heat_p90"
    threshold_rows = []
    for hazard, val_col, p65_col, p80_col, p90_col in (
        ("Pluie (mm)", "precip_mm", "rain_p65", "rain_p80", "rain_p90"),
        ("Chaleur (°C)", "tmax_c", h65_c, h80_c, h90_c),
    ):
        sub = df_date.dropna(subset=[val_col, p65_col, p80_col, p90_col])
        threshold_rows.append(
            {
                "aléa": hazard,
                "communes_évaluées": int(len(sub)),
                "moyenne_prévue": round(float(sub[val_col].mean()), 2) if len(sub) else None,
                "moyenne_P65": round(float(sub[p65_col].mean()), 2) if len(sub) else None,
                "moyenne_P80": round(float(sub[p80_col].mean()), 2) if len(sub) else None,
                "moyenne_P90": round(float(sub[p90_col].mean()), 2) if len(sub) else None,
                "dépassements_P65": int((sub[val_col] >= sub[p65_col]).sum()) if len(sub) else 0,
                "dépassements_P80": int((sub[val_col] >= sub[p80_col]).sum()) if len(sub) else 0,
                "dépassements_P90": int((sub[val_col] >= sub[p90_col]).sum()) if len(sub) else 0,
            }
        )

    avail_df = df_date[df_date["data_status"] == "DATA_AVAILABLE"]
    v3_active = "score_global" in df_date.columns and bool(df_date["score_global"].notna().any())
    if v3_active:
        v3_avail = df_date[df_date["score_global"].notna()]
        v3_buckets = (
            ("Vert (< 25)", "vert", RISK_LEVEL_COLORS["vert"]),
            ("Jaune (25–50)", "jaune", RISK_LEVEL_COLORS["jaune"]),
            ("Orange (50–85)", "orange", RISK_LEVEL_COLORS["orange"]),
            ("Rouge (≥ 85)", "rouge", RISK_LEVEL_COLORS["rouge"]),
        )
        score_dist = [
            {
                "score": lbl,
                "communes": int((v3_avail["niveau_global"] == lvl).sum()),
                "color": col,
            }
            for lbl, lvl, col in v3_buckets
        ]
        non_avail_count = int(df_date["score_global"].isna().sum())
        if non_avail_count > 0:
            score_dist.append(
                {"score": "Insuffisant / Indisp.", "communes": non_avail_count, "color": UNAVAILABLE_COLOR}
            )
        level_df = v3_avail
        level_col = "niveau_global"
        level_labels = RISK_LEVEL_LABELS_V3
        score_scale = "0-100"
    else:
        score_counts = avail_df["score"].dropna().astype(int).value_counts().to_dict()
        score_dist = [
            {
                "score": str(sc),
                "communes": int(score_counts.get(sc, 0)),
                "color": RISK_SCORE_COLORS.get(sc, UNAVAILABLE_COLOR),
            }
            for sc in VALID_RISK_SCORES
        ]
        non_avail_count = int((df_date["data_status"] != "DATA_AVAILABLE").sum())
        if non_avail_count > 0:
            score_dist.append(
                {"score": "Insuffisant / Indisp.", "communes": non_avail_count, "color": UNAVAILABLE_COLOR}
            )
        level_df = avail_df
        level_col = "niveau"
        level_labels = RISK_LEVEL_LABELS_LEGACY
        score_scale = "0-9"

    risk_level_summary = []
    for lvl in RISK_LEVEL_ORDER:
        sub = level_df[level_df[level_col] == lvl]
        pop_sum = int(sub["population_2024"].dropna().sum()) if len(sub) else 0
        risk_level_summary.append(
            {
                "niveau": lvl,
                "label": level_labels[lvl],
                "communes": int(len(sub)),
                "population_2024": pop_sum,
                "color": RISK_LEVEL_COLORS[lvl],
            }
        )
    insuff_df = df_date[df_date["data_status"] == "DATA_INSUFFICIENT"].copy()
    unavail_df = df_date[df_date["data_status"] == "DATA_UNAVAILABLE"].copy()
    risk_level_summary.append(
        {
            "niveau": "DATA_INSUFFICIENT",
            "label": "Données insuffisantes",
            "communes": int(len(insuff_df)),
            "population_2024": int(insuff_df["population_2024"].dropna().sum()) if len(insuff_df) else 0,
            "color": UNAVAILABLE_COLOR,
        }
    )
    risk_level_summary.append(
        {
            "niveau": "DATA_UNAVAILABLE",
            "label": "Données indisponibles",
            "communes": int(len(unavail_df)),
            "population_2024": int(unavail_df["population_2024"].dropna().sum()) if len(unavail_df) else 0,
            "color": "#CBD5E1",
        }
    )

    # Top 10 des communes les plus exposées : cohérent avec l'échelle active
    rank_candidates = df_date[
        (df_date["score_global"].notna() if v3_active else pd.Series(False, index=df_date.index))
        | df_date["score"].notna()
        | df_date["precip_mm"].notna()
        | df_date["tmax_c"].notna()
    ].copy()
    if not rank_candidates.empty:
        rank_candidates["_sort_avail"] = (
            rank_candidates["score_global"].notna() if v3_active else (rank_candidates["data_status"] == "DATA_AVAILABLE")
        ).astype(int)
        rank_candidates["_sort_score"] = (
            rank_candidates["score_global"] if v3_active else rank_candidates["score"]
        ).fillna(-1.0)
        rank_candidates["_sort_danger"] = rank_candidates["danger"].fillna(-1.0)
        rank_candidates["_sort_precip"] = rank_candidates["precip_mm"].fillna(-1.0)
        rank_candidates["_sort_tmax"] = rank_candidates["tmax_c"].fillna(-99.0)
        top10_exposed = rank_candidates.sort_values(
            by=["_sort_avail", "_sort_score", "_sort_danger", "_sort_precip", "_sort_tmax"],
            ascending=[False, False, False, False, False],
        ).drop(columns=["_sort_avail", "_sort_score", "_sort_danger", "_sort_precip", "_sort_tmax"]).head(10)
    else:
        top10_exposed = rank_candidates

    return {
        "rain_distribution": rain_dist,
        "temp_distribution": temp_dist,
        "threshold_comparison": threshold_rows,
        "score_distribution": score_dist,
        "score_scale": score_scale,
        "risk_level_summary": risk_level_summary,
        "insufficient_communes": insuff_df[
            ["commune_code", "name_fr", "province", "milieu", "population_2024", "raison", "data_status"]
        ],
        "top10_exposed": top10_exposed,
    }


def compute_spatial_hotspots_and_territorial_summary(df_date: pd.DataFrame) -> dict[str, Any]:
    """Synthétise les comparaisons territoriales (province, milieu), hotspots et zones ABHL."""
    if df_date.empty:
        return {
            "by_province": pd.DataFrame(),
            "by_milieu": pd.DataFrame(),
            "hotspots": pd.DataFrame(),
            "flood_overlap_count": 0,
            "hydro_overlap_count": 0,
            "flood_rain_alert_count": 0,
        }

    def _agg_group(col: str) -> pd.DataFrame:
        grouped_rows: list[dict[str, Any]] = []
        for group_val, sub in df_date.groupby(col, dropna=False):
            p_vals = sub["precip_mm"].dropna()
            t_vals = sub["tmax_c"].dropna()
            avail = sub[sub["data_status"] == "DATA_AVAILABLE"]
            rouge_pop = avail.loc[avail["niveau"] == "rouge", "population_2024"].dropna()
            grouped_rows.append(
                {
                    col: group_val,
                    "communes": int(len(sub)),
                    "couverture_valide": int(len(avail)),
                    "pluie_moy_mm": round(float(p_vals.mean()), 2) if len(p_vals) else None,
                    "tmax_moy_c": round(float(t_vals.mean()), 2) if len(t_vals) else None,
                    "communes_alerte": int(sub["is_alerted"].sum()) if len(avail) else None,
                    "pop_rouge": int(rouge_pop.sum()) if len(avail) else None,
                    "zones_inondables_abhl": int(sub["flood_zone_overlap"].sum()),
                    "cours_eau_hydro": int(sub["hydro_river_overlap"].sum()),
                }
            )
        out_df = pd.DataFrame(grouped_rows)
        if not out_df.empty and "communes_alerte" in out_df:
            out_df = out_df.sort_values(
                by=["communes_alerte", "zones_inondables_abhl", "communes"],
                ascending=[False, False, False],
                na_position="last",
            )
        return out_df

    by_province = _agg_group("province")
    by_milieu = _agg_group("milieu")

    hotspots = df_date[df_date["is_hotspot"]].copy()
    if not hotspots.empty:
        hotspots["_s"] = hotspots["score"].fillna(-1)
        hotspots["_f"] = hotspots["flood_zone_overlap"].astype(int)
        hotspots["_p"] = hotspots["precip_mm"].fillna(-1)
        hotspots = hotspots.sort_values(
            by=["_f", "_s", "_p"],
            ascending=[False, False, False],
        ).drop(columns=["_s", "_f", "_p"])

    flood_rain_alerts = df_date[
        df_date["flood_zone_overlap"] & (df_date["rain_exceeded"] | df_date["is_alerted"])
    ]

    return {
        "by_province": by_province,
        "by_milieu": by_milieu,
        "hotspots": hotspots,
        "flood_overlap_count": int(df_date["flood_zone_overlap"].sum()),
        "hydro_overlap_count": int(df_date["hydro_river_overlap"].sum()),
        "flood_rain_alert_count": int(len(flood_rain_alerts)),
    }


def build_commune_comparison_table(
    df_date: pd.DataFrame,
    commune_codes: list[str],
) -> pd.DataFrame:
    """Construit la comparaison côte à côte pour 2 à 5 communes sélectionnées."""
    if df_date.empty or not commune_codes:
        return pd.DataFrame()
    clean_codes = [str(c).strip() for c in commune_codes if str(c).strip()][:5]
    sub = df_date[df_date["commune_code"].isin(clean_codes)].copy()
    if sub.empty:
        return pd.DataFrame()
    order_map = {code: idx for idx, code in enumerate(clean_codes)}
    sub["_ord"] = sub["commune_code"].map(order_map)
    sub = sub.sort_values("_ord").drop(columns=["_ord"])

    columns = [
        "commune_code",
        "name_fr",
        "province",
        "milieu",
        "population_2024",
        "precip_mm",
        "rain_p65",
        "rain_p80",
        "rain_p90",
        "rain_level",
        "rain_danger_score",
        "rain_status",
        "tmax_c",
        "delta_tmax_24h",
        "heat_p65",
        "heat_p80",
        "heat_p90",
        "heat_level",
        "heat_danger_score",
        "heat_status",
        "danger",
        "temps_min",
        "classe_trajet",
        "score",
        "niveau",
        "score_global",
        "niveau_global",
        "population_exposee",
        "raison",
        "data_status",
        "flood_zone_overlap",
        "hydro_river_overlap",
    ]
    existing_cols = [c for c in columns if c in sub.columns]
    return sub[existing_cols].reset_index(drop=True)


def build_alert_center_rows(
    df_date: pd.DataFrame,
    selected_date: str | None,
) -> pd.DataFrame:
    """Liste les alertes actives (dépassements P65/P80/P90 ou score >= 3)."""
    if df_date.empty:
        return pd.DataFrame()

    alerts: list[dict[str, Any]] = []
    tier_rank = {"P90": 3, "P80": 2, "P65": 1}
    tier_label = {
        "P90": "Alerte maximale (≥ P90)",
        "P80": "Alerte renforcée (≥ P80)",
        "P65": "Vigilance (≥ P65)",
    }

    for _, row in df_date.iterrows():
        target = row.get("target_date") or selected_date
        if row.get("rain_exceeded") and row.get("rain_exceedance_tier") in tier_rank:
            tier = str(row["rain_exceedance_tier"])
            alerts.append(
                {
                    "commune_code": row["commune_code"],
                    "commune": row["name_fr"],
                    "province": row["province"],
                    "phénomène": "Pluie",
                    "valeur_prévue": f"{row['precip_mm']:.1f} mm" if pd.notna(row.get("precip_mm")) else "—",
                    "seuil_référence": f"{tier} ({row['rain_exceedance_threshold']:.1f} mm)"
                    if pd.notna(row.get("rain_exceedance_threshold"))
                    else "Seuil pluie",
                    "date_cible": target,
                    "niveau_alerte": tier_label[tier],
                    "niveau_risque": row.get("niveau_global") or row.get("niveau") or row.get("data_status"),
                    "score": row.get("score_global") if pd.notna(row.get("score_global")) else row.get("score"),
                    "_priority": 10 + tier_rank[tier],
                }
            )
        if row.get("heat_exceeded") and row.get("heat_exceedance_tier") in tier_rank:
            tier = str(row["heat_exceedance_tier"])
            alerts.append(
                {
                    "commune_code": row["commune_code"],
                    "commune": row["name_fr"],
                    "province": row["province"],
                    "phénomène": "Chaleur",
                    "valeur_prévue": f"{row['tmax_c']:.1f} °C" if pd.notna(row.get("tmax_c")) else "—",
                    "seuil_référence": f"{tier} ({row['heat_exceedance_threshold']:.1f} °C)"
                    if pd.notna(row.get("heat_exceedance_threshold"))
                    else "Seuil chaleur",
                    "date_cible": target,
                    "niveau_alerte": tier_label[tier],
                    "niveau_risque": row.get("niveau_global") or row.get("niveau") or row.get("data_status"),
                    "score": row.get("score_global") if pd.notna(row.get("score_global")) else row.get("score"),
                    "_priority": 10 + tier_rank[tier],
                }
            )
        if row.get("is_alerted") and not row.get("rain_exceeded") and not row.get("heat_exceeded"):
            sc = row.get("score_global") if pd.notna(row.get("score_global")) else row.get("score")
            niv_eff = row.get("niveau_global") or row.get("niveau")
            alerts.append(
                {
                    "commune_code": row["commune_code"],
                    "commune": row["name_fr"],
                    "province": row["province"],
                    "phénomène": "Risque combiné",
                    "valeur_prévue": f"Score {_libelle_score_row(row)}",
                    "seuil_référence": "Score ≥ 25/100" if pd.notna(row.get("score_global")) else "Score ≥ 3",
                    "date_cible": target,
                    "niveau_alerte": str(niv_eff or "alerte").upper(),
                    "niveau_risque": niv_eff,
                    "score": sc,
                    "_priority": int(round(float(sc or 0))),
                }
            )

    if not alerts:
        return pd.DataFrame()
    out = pd.DataFrame(alerts).sort_values(
        by=["_priority", "score", "commune"],
        ascending=[False, False, True],
        na_position="last",
    )
    return out.drop(columns=["_priority"]).reset_index(drop=True)


def compute_data_quality_summary(
    dataset: dict[str, Any],
    df_date: pd.DataFrame,
    selected_date: str | None,
) -> dict[str, Any]:
    """Audit temps réel de la qualité, complétude et fraîcheur des données pour `selected_date`."""
    source_status = dataset.get("source_status") or "EMPTY"
    total_communes = len(df_date) if not df_date.empty else len(dataset.get("communes") or [])
    issued_on = dataset.get("forecast_issued_on")

    computed_vals = sorted(
        {
            str(v)
            for v in (df_date["computed_at"].dropna().tolist() if not df_date.empty else [])
            if str(v).strip()
        }
    )
    last_computed_at = computed_vals[-1] if computed_vals else None

    freshness_label = "Aucune donnée calculée"
    if last_computed_at:
        try:
            dt = datetime.fromisoformat(last_computed_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            age_hours = max(0.0, (datetime.now(UTC) - dt).total_seconds() / 3600.0)
            freshness_label = f"Calculé il y a {age_hours:.1f} h"
        except ValueError:
            freshness_label = f"Horodatage : {last_computed_at}"
    elif issued_on:
        freshness_label = f"Prévision émise le {issued_on}"

    if df_date.empty:
        return {
            "source_status": source_status,
            "error_detail": dataset.get("error_detail"),
            "selected_date": selected_date,
            "forecast_issued_on": issued_on,
            "last_computed_at": last_computed_at,
            "freshness_label": freshness_label,
            "total_communes": total_communes,
            "covered_communes": 0,
            "data_available": 0,
            "data_insufficient": 0,
            "data_unavailable": total_communes,
            "null_precip_count": total_communes,
            "null_tmax_count": total_communes,
            "missing_rain_thresholds": total_communes,
            "missing_heat_thresholds": total_communes,
            "null_score_count": total_communes,
        }

    return {
        "source_status": source_status,
        "error_detail": dataset.get("error_detail"),
        "selected_date": selected_date,
        "forecast_issued_on": issued_on,
        "last_computed_at": last_computed_at,
        "freshness_label": freshness_label,
        "total_communes": total_communes,
        "covered_communes": int(df_date["has_record"].sum()),
        "data_available": int((df_date["data_status"] == "DATA_AVAILABLE").sum()),
        "data_insufficient": int((df_date["data_status"] == "DATA_INSUFFICIENT").sum()),
        "data_unavailable": int((df_date["data_status"] == "DATA_UNAVAILABLE").sum()),
        "null_precip_count": int(df_date["precip_mm"].isna().sum()),
        "null_tmax_count": int(df_date["tmax_c"].isna().sum()),
        "missing_rain_thresholds": int(
            (df_date["rain_p65"].isna() | df_date["rain_p80"].isna() | df_date["rain_p90"].isna()).sum()
        ),
        "missing_heat_thresholds": int(
            (df_date["heat_p65"].isna() | df_date["heat_p80"].isna() | df_date["heat_p90"].isna()).sum()
        ),
        "null_score_count": int(df_date["score"].isna().sum()),
    }


def _styled_plotly_fig(title: str, *, height: int = 270) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        title={"text": title, "x": 0.01, "xanchor": "left", "font": {"size": 13, "color": WELLNEST_PALETTE["text"]}},
        height=height,
        paper_bgcolor=WELLNEST_PALETTE["surface"],
        plot_bgcolor=WELLNEST_PALETTE["surface"],
        font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
        margin={"l": 42, "r": 18, "t": 44, "b": 40},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    fig.update_xaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
    fig.update_yaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
    return fig


def build_weather_timeseries_figure(dataset: dict[str, Any]) -> go.Figure | None:
    """Série temporelle double axe (pluie moyenne mm et Tmax moyenne °C) sur les dates chargées."""
    dates = dataset.get("dates") or []
    by_date = dataset.get("records_by_date") or {}
    if not dates:
        return None

    avg_rain: list[float | None] = []
    avg_tmax: list[float | None] = []
    for d in dates:
        recs = list((by_date.get(d) or {}).values())
        p_vals = [_clean_float(r.get("precip_mm")) for r in recs]
        p_clean = [v for v in p_vals if v is not None]
        t_vals = [_clean_float(r.get("tmax_c")) for r in recs]
        t_clean = [v for v in t_vals if v is not None]
        avg_rain.append(round(sum(p_clean) / len(p_clean), 2) if p_clean else None)
        avg_tmax.append(round(sum(t_clean) / len(t_clean), 2) if t_clean else None)

    if all(v is None for v in avg_rain) and all(v is None for v in avg_tmax):
        return None

    fig = _styled_plotly_fig("Évolution temporelle prévue — Pluie moyenne (mm) & Tmax moyenne (°C)")
    if any(v is not None for v in avg_rain):
        fig.add_trace(
            go.Bar(
                x=dates,
                y=avg_rain,
                name="Pluie moyenne (mm)",
                marker_color=RAIN_CONTINUOUS_PALETTE[2],
                opacity=0.85,
            )
        )
    if any(v is not None for v in avg_tmax):
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=avg_tmax,
                name="Tmax moyenne (°C)",
                mode="lines+markers",
                line={"color": TEMP_WIND_PALETTE[2], "width": 2.5},
                marker={"size": 7, "color": TEMP_WIND_PALETTE[2]},
                yaxis="y2",
            )
        )
    fig.update_layout(
        yaxis={"title": "Pluie (mm)"},
        yaxis2={
            "title": "Tmax (°C)",
            "overlaying": "y",
            "side": "right",
            "showgrid": False,
        },
    )
    return fig


def build_rain_and_temp_distribution_figures(
    distributions: dict[str, Any],
) -> tuple[go.Figure | None, go.Figure | None]:
    """Graphiques de distribution des communes par intensité de pluie et classes de Tmax."""
    rain_dist = distributions.get("rain_distribution") or []
    temp_dist = distributions.get("temp_distribution") or []

    fig_rain = None
    if rain_dist:
        rain_colors = {
            "Sec (0 mm)": RAIN_CONTINUOUS_PALETTE[0],
            "Faible (>0–5 mm)": RAIN_CONTINUOUS_PALETTE[1],
            "Modérée (5–15 mm)": RAIN_CONTINUOUS_PALETTE[2],
            "Forte (15–30 mm)": RAIN_CONTINUOUS_PALETTE[3],
            "Extrême (>30 mm)": "#172554",
            "Indisponible": UNAVAILABLE_COLOR,
        }
        fig_rain = _styled_plotly_fig("Distribution des communes par classe de pluie", height=255)
        fig_rain.add_trace(
            go.Bar(
                x=[row["classe"] for row in rain_dist],
                y=[row["communes"] for row in rain_dist],
                marker_color=[rain_colors.get(row["classe"], UNAVAILABLE_COLOR) for row in rain_dist],
                text=[row["communes"] for row in rain_dist],
                textposition="outside",
                showlegend=False,
            )
        )
        fig_rain.update_yaxes(title="Communes")

    fig_temp = None
    if temp_dist:
        temp_colors = {
            "Frais (<15 °C)": TEMP_WIND_PALETTE[0],
            "Doux (15–25 °C)": "#FDE68A",
            "Chaud (25–32 °C)": HEAT_DISCRETE_COLORS[1],
            "Très chaud (32–38 °C)": HEAT_DISCRETE_COLORS[2],
            "Caniculaire (>38 °C)": HEAT_DISCRETE_COLORS[3],
            "Indisponible": UNAVAILABLE_COLOR,
        }
        fig_temp = _styled_plotly_fig("Distribution des communes par classe de Tmax", height=255)
        fig_temp.add_trace(
            go.Bar(
                x=[row["classe"] for row in temp_dist],
                y=[row["communes"] for row in temp_dist],
                marker_color=[temp_colors.get(row["classe"], UNAVAILABLE_COLOR) for row in temp_dist],
                text=[row["communes"] for row in temp_dist],
                textposition="outside",
                showlegend=False,
            )
        )
        fig_temp.update_yaxes(title="Communes")

    return fig_rain, fig_temp


def build_threshold_comparison_figure(distributions: dict[str, Any]) -> go.Figure | None:
    """Compare les valeurs prévues moyennes aux seuils historiques moyens P65 / P80 / P90."""
    rows = [r for r in (distributions.get("threshold_comparison") or []) if r.get("communes_évaluées", 0) > 0]
    if not rows:
        return None

    fig = _styled_plotly_fig("Comparaison prévision moyenne vs seuils historiques (P65 / P80 / P90)", height=265)
    labels = [r["aléa"] for r in rows]
    for label_series, field, color in (
        ("Prévision moyenne", "moyenne_prévue", "#0F172A"),
        ("Seuil P65", "moyenne_P65", RAIN_RISK_PALETTE[1]),
        ("Seuil P80", "moyenne_P80", RAIN_RISK_PALETTE[2]),
        ("Seuil P90", "moyenne_P90", RAIN_RISK_PALETTE[3]),
    ):
        fig.add_trace(
            go.Bar(
                name=label_series,
                x=labels,
                y=[r.get(field) for r in rows],
                marker_color=color,
            )
        )
    fig.update_layout(barmode="group")
    return fig


def build_top10_exposed_figure(top10_df: pd.DataFrame) -> go.Figure | None:
    """Graphique en barres horizontales du Top 10 des communes les plus exposées."""
    if top10_df is None or top10_df.empty:
        return None
    has_v3 = "score_global" in top10_df.columns and bool(top10_df["score_global"].notna().any())
    has_scores = (top10_df["data_status"] == "DATA_AVAILABLE").any() and top10_df["score"].notna().any()
    if has_v3:
        subset = top10_df[top10_df["score_global"].notna()]
    elif has_scores:
        subset = top10_df[(top10_df["data_status"] == "DATA_AVAILABLE") & top10_df["score"].notna()]
    else:
        subset = top10_df[top10_df["precip_mm"].notna()]
    if subset.empty:
        return None
    ordered = subset.iloc[::-1].copy()
    if has_v3:
        metric_col = "score_global"
        x_title = "Score global de vulnérabilité (0–100)"
        colors = [
            RISK_LEVEL_COLORS.get(str(niv), UNAVAILABLE_COLOR)
            for niv in ordered["niveau_global"]
        ]
        texts = [
            f"{float(s):.1f}/100 ({n})".replace(".", ",")
            if pd.notna(s)
            else "Indisp."
            for s, n in zip(ordered["score_global"], ordered["niveau_global"], strict=False)
        ]
    elif has_scores:
        metric_col = "score"
        x_title = "Score de risque global (0–9)"
        colors = [
            RISK_SCORE_COLORS.get(int(sc), UNAVAILABLE_COLOR) if pd.notna(sc) else UNAVAILABLE_COLOR
            for sc in ordered["score"]
        ]
        texts = [
            f"Score {int(s)} ({n})" if pd.notna(s) else "Indisp."
            for s, n in zip(ordered["score"], ordered["niveau"], strict=False)
        ]
    else:
        metric_col = "precip_mm"
        x_title = "Précipitations prévues (mm)"
        colors = [RAIN_RISK_PALETTE[2] for _ in range(len(ordered))]
        texts = [f"Pluie {p:.1f} mm" for p in ordered["precip_mm"]]

    fig = _styled_plotly_fig("Top 10 des communes les plus exposées (date sélectionnée)", height=290)
    fig.add_trace(
        go.Bar(
            y=ordered["name_fr"].tolist(),
            x=ordered[metric_col].tolist(),
            orientation="h",
            marker_color=colors,
            text=texts,
            textposition="auto",
            showlegend=False,
        )
    )
    fig.update_xaxes(title=x_title)
    return fig


def build_combined_score_distribution_figure(distributions: dict[str, Any]) -> go.Figure | None:
    """Distribution des scores combinés (0–100 ou 0–9) + statuts indisponibles/insuffisants."""
    score_dist = distributions.get("score_distribution") or []
    if not score_dist or all(r["communes"] == 0 for r in score_dist):
        return None

    is_v3 = distributions.get("score_scale") == "0-100"
    title = "Distribution du score global (0–100)" if is_v3 else "Distribution du score de risque combiné (0–9)"
    x_title = "Tranche de score global (0–100)" if is_v3 else "Score (Danger × Classe trajet)"
    fig = _styled_plotly_fig(title, height=265)
    fig.add_trace(
        go.Bar(
            x=[r["score"] for r in score_dist],
            y=[r["communes"] for r in score_dist],
            marker_color=[r["color"] for r in score_dist],
            text=[r["communes"] for r in score_dist],
            textposition="outside",
            showlegend=False,
        )
    )
    fig.update_xaxes(title=x_title)
    fig.update_yaxes(title="Communes")
    return fig


def filter_and_sort_communes_df(
    df_date: pd.DataFrame,
    *,
    search_text: str = "",
    province: str = "Toutes",
    milieu: str = "Tous",
    data_status: str = "Tous",
    risk_level: str = "Tous",
    abhl_only: bool = False,
    sort_by: str = "score_desc",
) -> pd.DataFrame:
    """Filtre et trie le tableau analytique des 146 communes."""
    if df_date is None or df_date.empty:
        return pd.DataFrame()

    out = df_date.copy()
    query = search_text.strip().casefold()
    if query:
        mask = (
            out["name_fr"].astype(str).str.casefold().str.contains(query, regex=False)
            | out["commune_code"].astype(str).str.casefold().str.contains(query, regex=False)
            | out["province"].astype(str).str.casefold().str.contains(query, regex=False)
        )
        out = out[mask]

    if province != "Toutes":
        out = out[out["province"] == province]
    if milieu != "Tous":
        out = out[out["milieu"] == milieu]
    if data_status != "Tous":
        out = out[out["data_status"] == data_status]
    v3_active = "score_global" in out.columns and bool(out["score_global"].notna().any())
    if risk_level != "Tous":
        lvl_col = "niveau_global" if v3_active else "niveau"
        out = out[out[lvl_col] == risk_level]
    if abhl_only:
        out = out[out["flood_zone_overlap"]]

    sc_col = "score_global" if v3_active else "score"
    sort_specs: dict[str, tuple[list[str], list[bool]]] = {
        "score_desc": ([sc_col, "danger", "precip_mm", "name_fr"], [False, False, False, True]),
        "precip_desc": (["precip_mm", sc_col, "name_fr"], [False, False, True]),
        "tmax_desc": (["tmax_c", sc_col, "name_fr"], [False, False, True]),
        "temps_desc": (["temps_min", sc_col, "name_fr"], [False, False, True]),
        "name_asc": (["name_fr"], [True]),
    }
    cols, asc = sort_specs.get(sort_by, sort_specs["score_desc"])
    return out.sort_values(by=cols, ascending=asc, na_position="last").reset_index(drop=True)


def commune_dataframe_to_csv_bytes(df_filtered: pd.DataFrame) -> bytes:
    """Exporte le tableau filtré en CSV UTF-8 avec BOM (NULL conservés vides, jamais 0)."""
    export_cols = [
        "commune_code",
        "name_fr",
        "province",
        "milieu",
        "population_2024",
        "target_date",
        "forecast_issued_on",
        "precip_mm",
        "rain_p65",
        "rain_p80",
        "rain_p90",
        "rain_level",
        "rain_danger_score",
        "rain_status",
        "tmax_c",
        "delta_tmax_24h",
        "heat_p65",
        "heat_p80",
        "heat_p90",
        "heat_level",
        "heat_danger_score",
        "heat_status",
        "danger",
        "temps_min",
        "classe_trajet",
        "score",
        "niveau",
        "score_global",
        "niveau_global",
        "population_exposee",
        "raison",
        "data_status",
        "flood_zone_overlap",
        "flood_zone_names",
        "hydro_river_overlap",
        "hydro_river_names",
    ]
    if df_filtered is None or df_filtered.empty:
        return (";".join(export_cols) + "\n").encode("utf-8-sig")
    cols = [c for c in export_cols if c in df_filtered.columns]
    csv_text = df_filtered[cols].to_csv(index=False, na_rep="")
    return csv_text.encode("utf-8-sig")


def build_commune_comparison_figure(comp_df: pd.DataFrame) -> go.Figure | None:
    """Graphique groupé comparant pluie, Tmax et score de risque entre 2 et 5 communes."""
    if comp_df is None or len(comp_df) < 2:
        return None
    has_any = comp_df["precip_mm"].notna().any() or comp_df["tmax_c"].notna().any() or comp_df["score"].notna().any()
    if not has_any:
        return None

    fig = _styled_plotly_fig("Comparaison visuelle des communes sélectionnées", height=255)
    names = comp_df["name_fr"].tolist()
    if comp_df["precip_mm"].notna().any():
        fig.add_trace(
            go.Bar(
                name="Pluie (mm)",
                x=names,
                y=comp_df["precip_mm"].tolist(),
                marker_color=RAIN_CONTINUOUS_PALETTE[2],
            )
        )
    if comp_df["tmax_c"].notna().any():
        fig.add_trace(
            go.Bar(
                name="Tmax (°C)",
                x=names,
                y=comp_df["tmax_c"].tolist(),
                marker_color=TEMP_WIND_PALETTE[2],
            )
        )
    if comp_df["score"].notna().any():
        fig.add_trace(
            go.Bar(
                name="Score (0–9)",
                x=names,
                y=[v if st_v == "DATA_AVAILABLE" else None for v, st_v in zip(comp_df["score"], comp_df["data_status"], strict=False)],
                marker_color="#0B2235",
            )
        )
    fig.update_layout(barmode="group")
    return fig

