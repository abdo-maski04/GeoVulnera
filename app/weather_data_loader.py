"""Chargement, validation et stylisation des données réelles pour la Carte Météo & Vulnérabilité.

Règles d'intégrité scientifique respectées :
- Source dynamique prioritaire : PostgreSQL (`weather.risk_daily`, `weather.forecast_daily`,
  `weather.thresholds`), jamais remplacée silencieusement par des données factices ou de démo.
- Jointure stricte sur `commune_code` (chaîne), jamais sur `name_fr`.
- Aucune imputation de `NULL`/`NaN`/seuils absents par `0` : toute donnée manquante
  ou insuffisante reste explicitement `None` et s'affiche en gris neutre (`#94A3B8`).
"""

from __future__ import annotations

import csv
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import streamlit as st
except ImportError:
    st = None

try:
    from data_loader import COMMUNES_GEOJSON, load_communes, load_communes_geojson
except ImportError:
    from app.data_loader import COMMUNES_GEOJSON, load_communes, load_communes_geojson

TRAVEL_TIME_V2_CSV = ROOT / "data" / "processed" / "travel_time_TTA_2024.csv"
FLOOD_HAZARDS_GEOJSON = ROOT / "data" / "processed" / "hazards" / "tta_territorial_constraints.geojson"
HYDRO_RIVERS_GEOJSON = ROOT / "data" / "processed" / "hydro" / "tta_hydrorivers.geojson"

UNAVAILABLE_COLOR = "#94A3B8"
DISABLED_LAYER_TOOLTIP = "Données Open-Meteo non encore intégrées"

RAIN_CONTINUOUS_PALETTE = ("#E0F2FE", "#38BDF8", "#0284C7", "#1E3A8A")
RAIN_RISK_PALETTE = ("#10B981", "#F59E0B", "#F97316", "#DC2626")
TEMP_WIND_PALETTE = ("#FEF3C7", "#F59E0B", "#EA580C", "#B91C1C")

RAIN_DISCRETE_COLORS = {
    0: "#10B981",
    1: "#F59E0B",
    2: "#F97316",
    3: "#DC2626",
}

def _couleur_score(record) -> str | None:
    """Couleur du score affiché 0-100 (repli : None -> palette historique)."""
    try:
        from score_provider import couleur_affichee

        return couleur_affichee(record)
    except Exception:  # pragma: no cover
        try:
            from app.score_provider import couleur_affichee

            return couleur_affichee(record)
        except Exception:
            return None


def _libelle_score(record) -> str | None:
    """Libellé « 61,6/100 (orange) » (repli : None -> « 3/9 (orange) »)."""
    try:
        from score_provider import libelle_score

        return libelle_score(record)
    except Exception:  # pragma: no cover
        try:
            from app.score_provider import libelle_score

            return libelle_score(record)
        except Exception:
            return None


def _niveau_score(record) -> str | None:
    """Niveau correspondant au score réellement affiché (`vert`/`jaune`/`orange`/`rouge`)."""
    try:
        from score_provider import niveau_affiche

        return niveau_affiche(record)
    except Exception:  # pragma: no cover
        try:
            from app.score_provider import niveau_affiche

            return niveau_affiche(record)
        except Exception:
            return None


def _echelle_score(record) -> str | None:
    try:
        from score_provider import echelle_affichee

        return echelle_affichee(record)
    except Exception:  # pragma: no cover
        try:
            from app.score_provider import echelle_affichee

            return echelle_affichee(record)
        except Exception:
            return None
RISK_SCORE_COLORS = {
    0: "#10B981",
    1: "#F59E0B",
    2: "#F59E0B",
    3: "#F97316",
    4: "#F97316",
    6: "#DC2626",
    9: "#DC2626",
}

HEAT_DISCRETE_COLORS = {
    0: "#FEF3C7",
    1: "#F59E0B",
    2: "#EA580C",
    3: "#B91C1C",
}


@dataclass(frozen=True)
class WeatherLayerSpec:
    layer_id: str
    label: str
    category: str
    view_id: str
    palette_kind: str  # "rain_risk" | "temp_wind"
    mode: str          # "continuous" | "discrete" | "overlay"
    unit: str
    description: str


LAYER_SPECS: tuple[WeatherLayerSpec, ...] = (
    # Précipitations & Pluie (3)
    WeatherLayerSpec(
        layer_id="rain_precip",
        label="Cumul de pluie prévu (mm)",
        category="Précipitations & Pluie",
        view_id="rain",
        palette_kind="rain_risk",
        mode="continuous",
        unit="mm",
        description="Précipitations quotidiennes prévues par Open-Meteo (maille 11–25 km).",
    ),
    WeatherLayerSpec(
        layer_id="rain_flood",
        label="Risque d'inondation / ruissellement",
        category="Précipitations & Pluie",
        view_id="rain",
        palette_kind="rain_risk",
        mode="overlay",
        unit="zones ABHL",
        description="Zones inondables documentées (ABHL / Ministère) et réseau hydrographique TTA.",
    ),
    WeatherLayerSpec(
        layer_id="rain_threshold",
        label="Seuil pluie critique dépassé",
        category="Précipitations & Pluie",
        view_id="rain",
        palette_kind="rain_risk",
        mode="discrete",
        unit="niveau 0–3",
        description="Comparaison aux seuils historiques mensuels P65/P80/P90 (MIN_RAIN_DAYS = 20).",
    ),
    # Température & Chaleur (3)
    WeatherLayerSpec(
        layer_id="temp_max",
        label="Température maximale (°C)",
        category="Température & Chaleur",
        view_id="temperature",
        palette_kind="temp_wind",
        mode="continuous",
        unit="°C",
        description="Température maximale journalière prévue par Open-Meteo.",
    ),
    WeatherLayerSpec(
        layer_id="temp_heat",
        label="Indice de chaleur / Canicule",
        category="Température & Chaleur",
        view_id="temperature",
        palette_kind="temp_wind",
        mode="discrete",
        unit="niveau 0–3",
        description="Niveau de danger thermique vis-à-vis des seuils mensuels P65/P80/P90.",
    ),
    WeatherLayerSpec(
        layer_id="temp_delta_24h",
        label="Variation thermique 24h",
        category="Température & Chaleur",
        view_id="temperature",
        palette_kind="temp_wind",
        mode="continuous",
        unit="°C / 24h",
        description="Écart de température maximale par rapport au jour prévu précédent (J vs J-1).",
    ),
    # Vent & Conditions (2)
    WeatherLayerSpec(
        layer_id="wind_speed",
        label="Vitesse du vent (km/h)",
        category="Vent & Conditions",
        view_id="temperature",
        palette_kind="temp_wind",
        mode="continuous",
        unit="km/h",
        description="Vitesse du vent prévue à 10 m (non encore collectée dans PostgreSQL).",
    ),
    WeatherLayerSpec(
        layer_id="wind_gusts",
        label="Rafales max (km/h)",
        category="Vent & Conditions",
        view_id="temperature",
        palette_kind="temp_wind",
        mode="continuous",
        unit="km/h",
        description="Rafales maximales prévues à 10 m (non encore collectées dans PostgreSQL).",
    ),
    # Vulnérabilité Combinée TTA (2)
    WeatherLayerSpec(
        layer_id="combined_risk",
        label="Score de risque accès aux soins (Météo + Trajet)",
        category="Vulnérabilité Combinée TTA",
        view_id="combined",
        palette_kind="rain_risk",
        mode="discrete",
        unit="score 0–9",
        description="Score officiel GeoVulnera = Danger météo (0–3) × Classe trajet ORS v2 (1–3).",
    ),
    WeatherLayerSpec(
        layer_id="operational_alert",
        label="Communes en alerte opérationnelle",
        category="Vulnérabilité Combinée TTA",
        view_id="combined",
        palette_kind="rain_risk",
        mode="discrete",
        unit="alerte",
        description="Communes classées en risque élevé (orange, 3–4) ou critique (rouge, 6–9).",
    ),
)

LAYER_SPEC_BY_ID: dict[str, WeatherLayerSpec] = {spec.layer_id: spec for spec in LAYER_SPECS}


def _clean_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _clean_int(value: Any) -> int | None:
    num = _clean_float(value)
    return int(round(num)) if num is not None else None


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"none", "nan", "null", "<na>"}:
        return None
    return text


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def interpolate_palette(value: float | None, vmin: float, vmax: float, palette: tuple[str, ...]) -> str:
    """Interpole linéairement une couleur le long d'une palette multi-arrêts."""
    clean_val = _clean_float(value)
    if clean_val is None:
        return UNAVAILABLE_COLOR
    if len(palette) == 1:
        return palette[0]
    if not math.isfinite(vmin) or not math.isfinite(vmax) or vmax <= vmin:
        return palette[len(palette) // 2]

    ratio = max(0.0, min(1.0, (clean_val - vmin) / (vmax - vmin)))
    scaled = ratio * (len(palette) - 1)
    idx = min(int(math.floor(scaled)), len(palette) - 2)
    frac = scaled - idx

    r1, g1, b1 = _hex_to_rgb(palette[idx])
    r2, g2, b2 = _hex_to_rgb(palette[idx + 1])
    r = round(r1 + (r2 - r1) * frac)
    g = round(g1 + (g2 - g1) * frac)
    b = round(b1 + (b2 - b1) * frac)
    return f"#{r:02X}{g:02X}{b:02X}"


def _static_cache(func):
    if st is not None and hasattr(st, "cache_data"):
        return st.cache_data(show_spinner=False)(func)
    return func


@_static_cache
def load_travel_time_lookup(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """Charge la table v2 des temps de trajet indexée strictement sur `commune_code`."""
    csv_path = Path(path) if path is not None else TRAVEL_TIME_V2_CSV
    if not csv_path.is_file():
        return {}
    lookup: dict[str, dict[str, Any]] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            code = _clean_str(row.get("commune_code"))
            if not code:
                continue
            lookup[code] = {
                "temps_min": _clean_float(row.get("temps_min")),
                "distance_km": _clean_float(row.get("distance_km")),
                "classe_trajet": _clean_int(row.get("classe_trajet")),
                "hospital_name": _clean_str(row.get("hospital_name")),
                "methode": _clean_str(row.get("methode")),
            }
    return lookup


@_static_cache
def load_flood_and_hydro_layers() -> dict[str, Any]:
    """Charge les couches réelles d'aléa inondation ABHL et le réseau hydrographique."""
    flood_features: list[dict[str, Any]] = []
    if FLOOD_HAZARDS_GEOJSON.is_file():
        try:
            gj = json.loads(FLOOD_HAZARDS_GEOJSON.read_text(encoding="utf-8"))
            for feat in gj.get("features", []):
                props = feat.get("properties") or {}
                alea = str(props.get("type_alea", "")).lower()
                cat = str(props.get("categorie", "")).lower()
                if "inond" in cat or "inond" in alea or "crue" in alea or "submersion" in alea:
                    flood_features.append(feat)
        except (OSError, json.JSONDecodeError):
            flood_features = []

    hydro_rivers: dict[str, Any] | None = None
    if HYDRO_RIVERS_GEOJSON.is_file():
        try:
            hydro_rivers = json.loads(HYDRO_RIVERS_GEOJSON.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            hydro_rivers = None

    return {
        "flood_geojson": {"type": "FeatureCollection", "features": flood_features},
        "hydro_rivers_geojson": hydro_rivers,
        "has_flood_data": bool(flood_features) or bool(hydro_rivers and hydro_rivers.get("features")),
    }


def _query_postgres_weather_rows() -> tuple[str, list[dict[str, Any]], str | None]:
    """Interroge PostgreSQL en lecture seule (`weather.risk_daily` / `forecast_daily` + `thresholds`).

    Retourne `(source_status, rows, error_detail)` où `source_status` vaut :
    - `"CONNECTED"` si au moins une ligne météo/risque existe ;
    - `"EMPTY"` si PostgreSQL est joignable mais ne contient encore aucune prévision ;
    - `"DB_UNAVAILABLE"` si PostgreSQL est inaccessible ou non configuré.
    """
    try:
        from src.tta_risk.db.database import get_connection
    except Exception as exc:
        return "DB_UNAVAILABLE", [], str(exc)

    try:
        with get_connection() as conn, conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'weather' AND table_name = 'risk_daily'
                """
            )
            risk_cols = {row[0] for row in cursor.fetchall()}
            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'weather' AND table_name = 'thresholds'
                """
            )
            thr_cols = {row[0] for row in cursor.fetchall()}
            has_ext_thr_cols = {
                "rain_3d_p65", "rain_3d_p80", "rain_3d_p90",
                "ann_heat_p80", "ann_heat_p90", "ann_heat_p95",
            }.issubset(thr_cols)
            thr_ext_select = (
                "t.rain_3d_p65, t.rain_3d_p80, t.rain_3d_p90, "
                "t.ann_heat_p80, t.ann_heat_p90, t.ann_heat_p95"
                if has_ext_thr_cols
                else "NULL::double precision AS rain_3d_p65, NULL::double precision AS rain_3d_p80, "
                "NULL::double precision AS rain_3d_p90, NULL::double precision AS ann_heat_p80, "
                "NULL::double precision AS ann_heat_p90, NULL::double precision AS ann_heat_p95"
            )

            if risk_cols:
                cursor.execute("SELECT max(forecast_issued_on) FROM weather.risk_daily")
                latest_issued = cursor.fetchone()[0]
                if latest_issued is not None:
                    has_status_col = "data_status" in risk_cols
                    has_v3_cols = {"score_global", "niveau_global"}.issubset(risk_cols)
                    has_weather_cols = {
                        "rain_danger_score",
                        "heat_danger_score",
                        "rain_status",
                        "heat_status",
                    }.issubset(risk_cols)
                    status_expr = (
                        "r.data_status"
                        if has_status_col
                        else "CASE WHEN r.danger IS NOT NULL AND r.score IS NOT NULL "
                        "THEN 'DATA_AVAILABLE' ELSE 'DATA_UNAVAILABLE' END"
                    )
                    v3_select = (
                        "r.score_global, r.niveau_global"
                        if has_v3_cols
                        else "NULL::numeric(5,2) AS score_global, NULL::text AS niveau_global"
                    )
                    weather_select = (
                        "r.rain_danger_score, r.heat_danger_score, r.rain_status, r.heat_status, "
                        "r.rain_quality, r.rain_pattern, r.precip_24h, r.precip_forecast_3d"
                        if has_weather_cols
                        else "NULL::smallint AS rain_danger_score, NULL::smallint AS heat_danger_score, "
                        "NULL::text AS rain_status, NULL::text AS heat_status, "
                        "NULL::text AS rain_quality, NULL::text AS rain_pattern, "
                        "NULL::real AS precip_24h, NULL::real AS precip_forecast_3d"
                    )
                    query = f"""
                        SELECT r.commune_code,
                               r.forecast_issued_on,
                               r.target_date,
                               r.precip_mm,
                               r.tmax_c,
                               r.rain_level,
                               r.heat_level,
                               r.danger,
                               r.dominant,
                               r.classe_trajet,
                               r.score,
                               r.niveau,
                               {v3_select},
                               {weather_select},
                               r.raison,
                               {status_expr} AS data_status,
                               r.computed_at,
                               t.rain_p65, t.rain_p80, t.rain_p90,
                               t.heat_p65, t.heat_p80, t.heat_p90,
                               {thr_ext_select}
                        FROM weather.risk_daily r
                        LEFT JOIN weather.thresholds t
                               ON t.commune_code = r.commune_code
                              AND t.month = EXTRACT(MONTH FROM r.target_date)::smallint
                        WHERE r.forecast_issued_on = %s
                        ORDER BY r.target_date, r.commune_code
                    """
                    cursor.execute(query, (latest_issued,))
                    cols = [col.name for col in cursor.description]
                    records = [dict(zip(cols, row)) for row in cursor.fetchall()]
                    if records:
                        return "CONNECTED", records, None

            # Fallback lecture seule sur forecast_daily + thresholds si risk_daily est encore vide
            cursor.execute("SELECT max(forecast_issued_on) FROM weather.forecast_daily")
            latest_fc = cursor.fetchone()[0]
            if latest_fc is None:
                return "EMPTY", [], None

            cursor.execute(
                """
                SELECT f.commune_code,
                       f.forecast_issued_on,
                       f.target_date,
                       f.precip_mm,
                       f.tmax_c,
                       NULL::smallint AS rain_level,
                       NULL::smallint AS heat_level,
                       NULL::smallint AS danger,
                       NULL::text AS dominant,
                       NULL::smallint AS classe_trajet,
                       NULL::smallint AS score,
                       NULL::text AS niveau,
                       NULL::numeric(5,2) AS score_global,
                       NULL::text AS niveau_global,
                       NULL::smallint AS rain_danger_score,
                       NULL::smallint AS heat_danger_score,
                       NULL::text AS rain_status,
                       NULL::text AS heat_status,
                       NULL::text AS rain_quality,
                       NULL::text AS rain_pattern,
                       NULL::real AS precip_24h,
                       NULL::real AS precip_forecast_3d,
                       NULL::text AS raison,
                       'DATA_UNAVAILABLE'::text AS data_status,
                       f.ingested_at AS computed_at,
                       t.rain_p65, t.rain_p80, t.rain_p90,
                       t.heat_p65, t.heat_p80, t.heat_p90
                FROM weather.forecast_daily f
                LEFT JOIN weather.thresholds t
                       ON t.commune_code = f.commune_code
                      AND t.month = EXTRACT(MONTH FROM f.target_date)::smallint
                WHERE f.forecast_issued_on = %s
                ORDER BY f.target_date, f.commune_code
                """,
                (latest_fc,),
            )
            cols = [col.name for col in cursor.description]
            records = [dict(zip(cols, row)) for row in cursor.fetchall()]
            return ("CONNECTED", records, None) if records else ("EMPTY", [], None)
    except Exception as exc:
        return "DB_UNAVAILABLE", [], str(exc)


def _normalize_weather_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalise une ligne brute sans jamais convertir NULL/NaN en 0."""
    target_d = raw.get("target_date")
    if isinstance(target_d, date):
        target_str = target_d.isoformat()
    else:
        target_str = _clean_str(target_d) or ""

    issued_d = raw.get("forecast_issued_on")
    if isinstance(issued_d, date):
        issued_str = issued_d.isoformat()
    else:
        issued_str = _clean_str(issued_d)

    computed_at = raw.get("computed_at")
    computed_str = computed_at.isoformat() if hasattr(computed_at, "isoformat") else _clean_str(computed_at)

    return {
        "commune_code": _clean_str(raw.get("commune_code")) or "",
        "forecast_issued_on": issued_str,
        "target_date": target_str,
        "precip_mm": _clean_float(raw.get("precip_mm")),
        "tmax_c": _clean_float(raw.get("tmax_c")),
        "delta_tmax_24h": _clean_float(raw.get("delta_tmax_24h")),
        "wind_speed_10m_max": _clean_float(raw.get("wind_speed_10m_max")),
        "wind_gusts_10m_max": _clean_float(raw.get("wind_gusts_10m_max")),
        "rain_level": _clean_int(raw.get("rain_level")),
        "heat_level": _clean_int(raw.get("heat_level")),
        "danger": _clean_int(raw.get("danger")),
        "dominant": _clean_str(raw.get("dominant")),
        "classe_trajet": _clean_int(raw.get("classe_trajet")),
        "score": _clean_int(raw.get("score")),
        "niveau": _clean_str(raw.get("niveau")),
        "score_global": _clean_float(raw.get("score_global")),
        "niveau_global": _clean_str(raw.get("niveau_global")),
        "rain_danger_score": _clean_int(raw.get("rain_danger_score")),
        "heat_danger_score": _clean_int(raw.get("heat_danger_score")),
        "rain_status": _clean_str(raw.get("rain_status")),
        "heat_status": _clean_str(raw.get("heat_status")),
        "rain_quality": _clean_str(raw.get("rain_quality")),
        "rain_pattern": _clean_str(raw.get("rain_pattern")),
        "precip_24h": _clean_float(raw.get("precip_24h")),
        "precip_forecast_3d": _clean_float(raw.get("precip_forecast_3d")),
        "raison": _clean_str(raw.get("raison")),
        "data_status": _clean_str(raw.get("data_status")) or "DATA_UNAVAILABLE",
        "computed_at": computed_str,
        "rain_p65": _clean_float(raw.get("rain_p65")),
        "rain_p80": _clean_float(raw.get("rain_p80")),
        "rain_p90": _clean_float(raw.get("rain_p90")),
        "rain_3d_p65": _clean_float(raw.get("rain_3d_p65")),
        "rain_3d_p80": _clean_float(raw.get("rain_3d_p80")),
        "rain_3d_p90": _clean_float(raw.get("rain_3d_p90")),
        "heat_p65": _clean_float(raw.get("heat_p65")),
        "heat_p80": _clean_float(raw.get("heat_p80")),
        "heat_p90": _clean_float(raw.get("heat_p90")),
        "ann_heat_p80": _clean_float(raw.get("ann_heat_p80")),
        "ann_heat_p90": _clean_float(raw.get("ann_heat_p90")),
        "ann_heat_p95": _clean_float(raw.get("ann_heat_p95")),
    }


def _enrich_24h_temperature_variation(records: list[dict[str, Any]]) -> list[str]:
    """Calcule `delta_tmax_24h` uniquement entre jours consécutifs réellement disponibles."""
    dates = sorted({r["target_date"] for r in records if r.get("target_date")})
    if len(dates) < 2:
        return dates

    tmax_by_key = {
        (r["commune_code"], r["target_date"]): r["tmax_c"]
        for r in records
        if r.get("commune_code") and r.get("target_date")
    }
    for rec in records:
        cur_date = rec["target_date"]
        if cur_date not in dates:
            continue
        idx = dates.index(cur_date)
        if idx == 0:
            rec["delta_tmax_24h"] = None
            continue
        prev_date = dates[idx - 1]
        try:
            gap_days = (date.fromisoformat(cur_date) - date.fromisoformat(prev_date)).days
        except ValueError:
            gap_days = 0
        if gap_days != 1:
            rec["delta_tmax_24h"] = None
            continue
        cur_t = rec.get("tmax_c")
        prev_t = tmax_by_key.get((rec["commune_code"], prev_date))
        rec["delta_tmax_24h"] = round(cur_t - prev_t, 2) if (cur_t is not None and prev_t is not None) else None
    return dates


def compute_layer_availability(
    records: list[dict[str, Any]],
    dates: list[str],
    aux_layers: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Détermine la disponibilité réelle de chaque couche selon les données chargées."""
    has_precip = any(r.get("precip_mm") is not None for r in records)
    has_rain_thr = any(
        r.get("precip_mm") is not None
        and (
            (r.get("rain_status") == "DATA_AVAILABLE" and r.get("rain_danger_score") is not None)
            or (
                r.get("rain_p65") is not None
                and r.get("rain_p80") is not None
                and r.get("rain_p90") is not None
                and r.get("rain_level") is not None
            )
        )
        for r in records
    )
    has_tmax = any(r.get("tmax_c") is not None for r in records)
    has_heat_thr = any(
        r.get("tmax_c") is not None
        and (
            (r.get("heat_status") == "DATA_AVAILABLE" and r.get("heat_danger_score") is not None)
            or (
                r.get("heat_p65") is not None
                and r.get("heat_p80") is not None
                and r.get("heat_p90") is not None
                and r.get("heat_level") is not None
            )
        )
        for r in records
    )
    has_delta_24h = len(dates) >= 2 and any(r.get("delta_tmax_24h") is not None for r in records)
    has_wind = any(r.get("wind_speed_10m_max") is not None for r in records)
    has_gusts = any(r.get("wind_gusts_10m_max") is not None for r in records)
    has_combined = any(
        (r.get("data_status") == "DATA_AVAILABLE" and r.get("score") is not None)
        or r.get("score_global") is not None
        or (
            r.get("rain_status") == "DATA_AVAILABLE"
            and r.get("heat_status") == "DATA_AVAILABLE"
            and r.get("rain_danger_score") is not None
            and r.get("heat_danger_score") is not None
        )
        for r in records
    )

    availability_map = {
        "rain_precip": has_precip,
        "rain_flood": bool(aux_layers.get("has_flood_data")),
        "rain_threshold": has_rain_thr,
        "temp_max": has_tmax,
        "temp_heat": has_heat_thr,
        "temp_delta_24h": has_delta_24h,
        "wind_speed": has_wind,
        "wind_gusts": has_gusts,
        "combined_risk": has_combined,
        "operational_alert": has_combined,
    }
    return {
        layer_id: {
            "enabled": enabled,
            "reason": "" if enabled else DISABLED_LAYER_TOOLTIP,
        }
        for layer_id, enabled in availability_map.items()
    }


def build_weather_gis_dataset(
    raw_records: list[dict[str, Any]] | None = None,
    *,
    source_status: str | None = None,
    error_detail: str | None = None,
    communes: list[dict[str, Any]] | None = None,
    geojson: dict[str, Any] | None = None,
    travel_lookup: dict[str, dict[str, Any]] | None = None,
    aux_layers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construit le jeu complet prêt pour la carte SIG à partir d'enregistrements réels."""
    base_communes = communes if communes is not None else load_communes()
    base_geojson = geojson if geojson is not None else load_communes_geojson(COMMUNES_GEOJSON)
    tt_lookup = travel_lookup if travel_lookup is not None else load_travel_time_lookup()
    aux = aux_layers if aux_layers is not None else load_flood_and_hydro_layers()

    if raw_records is None:
        detected_status, queried_rows, err = _query_postgres_weather_rows()
        raw_rows = queried_rows
        effective_status = source_status or detected_status
        effective_error = error_detail if error_detail is not None else err
    else:
        raw_rows = raw_records
        effective_status = source_status or ("CONNECTED" if raw_rows else "EMPTY")
        effective_error = error_detail

    records = [_normalize_weather_record(r) for r in raw_rows if _clean_str(r.get("commune_code"))]
    dates = _enrich_24h_temperature_variation(records)
    issued_dates = sorted({r["forecast_issued_on"] for r in records if r.get("forecast_issued_on")})
    latest_issued = issued_dates[-1] if issued_dates else None

    records_by_date: dict[str, dict[str, dict[str, Any]]] = {d: {} for d in dates}
    for rec in records:
        if rec["target_date"] in records_by_date:
            records_by_date[rec["target_date"]][rec["commune_code"]] = rec

    availability = compute_layer_availability(records, dates, aux)

    return {
        "source_status": effective_status,
        "source_kind": "FORECAST" if records else "NONE",
        "error_detail": effective_error,
        "forecast_issued_on": latest_issued,
        "dates": dates,
        "communes": base_communes,
        "geojson": base_geojson,
        "travel_lookup": tt_lookup,
        "records": records,
        "records_by_date": records_by_date,
        "aux_layers": aux,
        "layer_availability": availability,
    }


def _cache_loader(func):
    if st is not None and hasattr(st, "cache_data"):
        return st.cache_data(ttl=120, show_spinner=False)(func)
    return func


@_cache_loader
def get_weather_gis_dataset() -> dict[str, Any]:
    """Charge et met en cache court (120 s) les données dynamiques PostgreSQL + GIS."""
    return build_weather_gis_dataset()


def get_commune_layer_style(
    record: dict[str, Any] | None,
    layer_id: str,
    vmin: float,
    vmax: float,
) -> tuple[str, str, str]:
    """Calcule `(hex_color, display_value, reliability_label)` pour une commune et une couche.

    Ne convertit jamais une valeur absente ou un statut insuffisant en couleur verte/risque nul.
    """
    spec = LAYER_SPEC_BY_ID.get(layer_id)
    if spec is None or record is None:
        return UNAVAILABLE_COLOR, "Indisponible", "DATA_UNAVAILABLE"

    status = record.get("data_status") or "DATA_UNAVAILABLE"

    if layer_id == "rain_precip":
        val = _clean_float(record.get("precip_mm"))
        if val is None:
            return UNAVAILABLE_COLOR, "Indisponible", status
        return interpolate_palette(val, vmin, vmax, RAIN_CONTINUOUS_PALETTE), f"{val:.1f} mm", status

    if layer_id == "rain_threshold":
        r_st = _clean_str(record.get("rain_status"))
        r_dng = _clean_int(record.get("rain_danger_score"))
        if r_st is not None:
            if r_st != "DATA_AVAILABLE" or r_dng is None:
                return UNAVAILABLE_COLOR, "Seuil pluie non mesurable", r_st
            return RAIN_DISCRETE_COLORS.get(r_dng, UNAVAILABLE_COLOR), f"Niveau {r_dng}/3", r_st
        r_lvl = r_dng if r_dng is not None else _clean_int(record.get("rain_level"))
        p65, p80, p90 = record.get("rain_p65"), record.get("rain_p80"), record.get("rain_p90")
        if r_lvl is None or p65 is None or p80 is None or p90 is None:
            return UNAVAILABLE_COLOR, "Seuil pluie non mesurable", "DATA_INSUFFICIENT"
        return RAIN_DISCRETE_COLORS.get(r_lvl, UNAVAILABLE_COLOR), f"Niveau {r_lvl}/3", status

    if layer_id == "temp_max":
        val = _clean_float(record.get("tmax_c"))
        if val is None:
            return UNAVAILABLE_COLOR, "Indisponible", status
        return interpolate_palette(val, vmin, vmax, TEMP_WIND_PALETTE), f"{val:.1f} °C", status

    if layer_id == "temp_heat":
        h_st = _clean_str(record.get("heat_status"))
        h_dng = _clean_int(record.get("heat_danger_score"))
        if h_st is not None:
            if h_st != "DATA_AVAILABLE" or h_dng is None:
                return UNAVAILABLE_COLOR, "Seuil chaleur indisponible", h_st
            return HEAT_DISCRETE_COLORS.get(h_dng, UNAVAILABLE_COLOR), f"Niveau {h_dng}/3", h_st
        h_lvl = h_dng if h_dng is not None else _clean_int(record.get("heat_level"))
        p65, p80, p90 = record.get("heat_p65"), record.get("heat_p80"), record.get("heat_p90")
        if h_lvl is None or p65 is None or p80 is None or p90 is None:
            return UNAVAILABLE_COLOR, "Seuil chaleur indisponible", "DATA_INSUFFICIENT"
        return HEAT_DISCRETE_COLORS.get(h_lvl, UNAVAILABLE_COLOR), f"Niveau {h_lvl}/3", status

    if layer_id == "temp_delta_24h":
        val = _clean_float(record.get("delta_tmax_24h"))
        if val is None:
            return UNAVAILABLE_COLOR, "Indisponible", status
        return interpolate_palette(val, vmin, vmax, TEMP_WIND_PALETTE), f"{val:+.1f} °C", status

    if layer_id == "combined_risk":
        sc = _clean_int(record.get("score"))
        sc_g = _clean_float(record.get("score_global"))
        echelle = _echelle_score(record)
        if echelle is None or (status != "DATA_AVAILABLE" and sc_g is None and echelle != "0-100"):
            return UNAVAILABLE_COLOR, "Indisponible", status
        niveau = _clean_str(record.get("niveau")) or ""
        # Score affiché 0-100 via le point d'accès unique (D-021) ; repli historique sinon.
        couleur_score = _couleur_score(record)
        libelle = _libelle_score(record)
        return (
            couleur_score or RISK_SCORE_COLORS.get(sc, UNAVAILABLE_COLOR),
            libelle or (f"{sc}/9 ({niveau})" if sc is not None else "Indisponible"),
            "DATA_AVAILABLE" if echelle == "0-100" else status,
        )

    if layer_id == "operational_alert":
        echelle = _echelle_score(record)
        if echelle == "0-100":
            niv_eff = _niveau_score(record)
            if not niv_eff:
                return UNAVAILABLE_COLOR, "Indisponible", status
            color = _couleur_score(record) or UNAVAILABLE_COLOR
            alert_lbl = "Alerte active" if niv_eff in {"jaune", "orange", "rouge"} else "Sous seuil d'alerte"
            return color, f"{alert_lbl} ({niv_eff})", "DATA_AVAILABLE"
        sc = _clean_int(record.get("score"))
        niveau = _clean_str(record.get("niveau"))
        if status != "DATA_AVAILABLE" or sc is None or niveau is None:
            return UNAVAILABLE_COLOR, "Indisponible", status
        color = RISK_SCORE_COLORS.get(sc, UNAVAILABLE_COLOR)
        alert_lbl = "Alerte active" if sc >= 3 else "Sous seuil d'alerte"
        return color, f"{alert_lbl} ({niveau})", status

    return UNAVAILABLE_COLOR, "Indisponible", "DATA_UNAVAILABLE"


def join_weather_to_geojson(
    dataset: dict[str, Any],
    selected_date: str | None,
    active_commune_layer: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Joint les données météo/risque sur `communes_TTA.geojson` via `commune_code` uniquement.

    Retourne `(enriched_geojson, legend_info)` sans jamais altérer les géométries source.
    """
    base_gj = dataset["geojson"]
    communes_by_code = {str(c["commune_code"]).strip(): c for c in dataset["communes"]}
    travel_by_code = dataset.get("travel_lookup", {})
    date_records = dataset.get("records_by_date", {}).get(selected_date or "", {})

    # Calcul des bornes réelles (min/max) pour les couches continues
    vmin, vmax = 0.0, 0.0
    if active_commune_layer in {"rain_precip", "temp_max", "temp_delta_24h"}:
        field_map = {
            "rain_precip": "precip_mm",
            "temp_max": "tmax_c",
            "temp_delta_24h": "delta_tmax_24h",
        }
        field = field_map[active_commune_layer]
        vals = [
            v
            for rec in date_records.values()
            if (v := _clean_float(rec.get(field))) is not None
        ]
        if vals:
            vmin = 0.0 if active_commune_layer == "rain_precip" else min(vals)
            vmax = max(vals)

    enriched_features: list[dict[str, Any]] = []
    counts = {"available": 0, "insufficient": 0, "unavailable": 0}

    for feature in base_gj.get("features", []):
        props = dict(feature.get("properties") or {})
        code = str(props.get("commune_code", "")).strip()
        com_info = communes_by_code.get(code, {})
        tt_info = travel_by_code.get(code, {})
        rec = date_records.get(code)

        rec_enriched = dict(rec) if rec else None
        if rec_enriched is not None and rec_enriched.get("temps_min") is None and tt_info.get("temps_min") is not None:
            rec_enriched["temps_min"] = tt_info.get("temps_min")

        if active_commune_layer:
            fill_color, display_val, rel_status = get_commune_layer_style(
                rec_enriched, active_commune_layer, vmin, vmax
            )
        else:
            fill_color, display_val, rel_status = UNAVAILABLE_COLOR, "Aucune couche active", (
                rec.get("data_status") if rec else "DATA_UNAVAILABLE"
            )

        if rel_status == "DATA_AVAILABLE" and rec is not None:
            counts["available"] += 1
        elif rel_status == "DATA_INSUFFICIENT":
            counts["insufficient"] += 1
        else:
            counts["unavailable"] += 1

        props.update(
            {
                "commune_code": code,
                "name_fr": com_info.get("name_fr", props.get("name_fr", code)),
                "province": com_info.get("province", props.get("province", "")),
                "milieu": com_info.get("milieu", ""),
                "population_2024": com_info.get("population_2024"),
                "temps_min": tt_info.get("temps_min"),
                "classe_trajet": (rec.get("classe_trajet") if rec else None) or tt_info.get("classe_trajet"),
                "hospital_name": tt_info.get("hospital_name"),
                "target_date": selected_date or "Non disponible",
                "forecast_issued_on": (rec.get("forecast_issued_on") if rec else None)
                or dataset.get("forecast_issued_on")
                or "Non disponible",
                "precip_mm": rec.get("precip_mm") if rec else None,
                "tmax_c": rec.get("tmax_c") if rec else None,
                "delta_tmax_24h": rec.get("delta_tmax_24h") if rec else None,
                "rain_p65": rec.get("rain_p65") if rec else None,
                "rain_p80": rec.get("rain_p80") if rec else None,
                "rain_p90": rec.get("rain_p90") if rec else None,
                "rain_3d_p65": rec.get("rain_3d_p65") if rec else None,
                "rain_3d_p80": rec.get("rain_3d_p80") if rec else None,
                "rain_3d_p90": rec.get("rain_3d_p90") if rec else None,
                "heat_p65": rec.get("heat_p65") if rec else None,
                "heat_p80": rec.get("heat_p80") if rec else None,
                "heat_p90": rec.get("heat_p90") if rec else None,
                "ann_heat_p80": rec.get("ann_heat_p80") if rec else None,
                "ann_heat_p90": rec.get("ann_heat_p90") if rec else None,
                "ann_heat_p95": rec.get("ann_heat_p95") if rec else None,
                "rain_level": rec.get("rain_level") if rec else None,
                "heat_level": rec.get("heat_level") if rec else None,
                "danger": rec.get("danger") if rec else None,
                "dominant": rec.get("dominant") if rec else None,
                "score": rec.get("score") if rec else None,
                "niveau": rec.get("niveau") if rec else None,
                "score_global": rec.get("score_global") if rec else None,
                "niveau_global": rec.get("niveau_global") if rec else None,
                "rain_danger_score": rec.get("rain_danger_score") if rec else None,
                "heat_danger_score": rec.get("heat_danger_score") if rec else None,
                "rain_status": rec.get("rain_status") if rec else None,
                "heat_status": rec.get("heat_status") if rec else None,
                "rain_quality": rec.get("rain_quality") if rec else None,
                "rain_pattern": rec.get("rain_pattern") if rec else None,
                "precip_24h": rec.get("precip_24h") if rec else None,
                "precip_forecast_3d": rec.get("precip_forecast_3d") if rec else None,
                "raison": rec.get("raison") if rec else None,
                "data_status": rec.get("data_status") if rec else "DATA_UNAVAILABLE",
                "_fill_color": fill_color,
                "_display_val": display_val,
                "_reliability": rel_status,
            }
        )
        enriched_features.append(
            {
                "type": "Feature",
                "geometry": feature["geometry"],
                "properties": props,
            }
        )

    spec = LAYER_SPEC_BY_ID.get(active_commune_layer or "")
    if active_commune_layer == "rain_precip":
        legend_palette = list(RAIN_CONTINUOUS_PALETTE)
    elif spec and spec.palette_kind == "temp_wind":
        legend_palette = list(TEMP_WIND_PALETTE)
    else:
        legend_palette = list(RAIN_RISK_PALETTE)
    score_scale = "0-100" if any(_echelle_score(r) == "0-100" for r in date_records.values()) else "0-9"
    legend_info = {
        "layer_id": active_commune_layer,
        "title": spec.label if spec else "Couverture des 146 communes (données en attente)",
        "unit": spec.unit if spec else "",
        "palette": legend_palette,
        "mode": spec.mode if spec else "none",
        "score_scale": score_scale,
        "vmin": vmin,
        "vmax": vmax,
        "counts": counts,
    }
    return {"type": "FeatureCollection", "features": enriched_features}, legend_info
