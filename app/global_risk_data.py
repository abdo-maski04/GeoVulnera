"""Chargement, intégrité et indicateurs analytiques pour la page « Carte des risques globaux ».

Règles métier & intégrité scientifique :
- Jointures exclusivement sur `commune_code` (chaîne), jamais sur `name_fr`.
- Formule respectée sans recalcul arbitraire : `score = danger_meteo * classe_trajet`,
  avec classes `< 15 min = 1`, `15–45 min = 2`, `> 45 min = 3`.
- Aucune donnée manquante (`NULL`/`NaN`) n'est convertie en `0` ni présentée comme
  risque nul (`vert`). Une commune sans score validé (`DATA_AVAILABLE`) reste
  explicitement marquée comme indisponible/insuffisante (`#94A3B8`).
- Les couches géographiques (146 communes, accessibilité v2, établissements, relief,
  hydrographie/ABHL) restent consultables même si `weather.risk_daily` est vide.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

# Point d'accès unique au score affiché (D-021) : colonne en base -> calcul à la
# lecture -> score historique. Import tolérant (app/ ou package app.*).
try:  # pragma: no cover - dépend du contexte d'exécution
    from score_provider import (
        echelle_affichee,
        format_score_affiche,
        niveau_affiche,
        score_affiche,
        score_calcule,
    )
except Exception:  # pragma: no cover
    try:
        from app.score_provider import (
            echelle_affichee,
            format_score_affiche,
            niveau_affiche,
            score_affiche,
            score_calcule,
        )
    except Exception:
        def score_calcule(row, config=None):  # type: ignore
            return None, None, {}

        def score_affiche(row, config=None):  # type: ignore
            return None

        def niveau_affiche(row, config=None):  # type: ignore
            return None

        def echelle_affichee(row, config=None):  # type: ignore
            return None

        def format_score_affiche(row, config=None):  # type: ignore
            return "—"
try:
    import streamlit as st
except ImportError:
    st = None

ROOT = Path(__file__).resolve().parents[1]
V2_TRAVEL_CSV = ROOT / "data" / "processed" / "v2" / "travel_time_TTA_2024.csv"
V1_TRAVEL_CSV = ROOT / "data" / "processed" / "travel_time_TTA_2024.csv"
TERRAIN_PNG = ROOT / "data" / "processed" / "terrain" / "tta_hillshade_display.png"
TERRAIN_META_JSON = ROOT / "data" / "processed" / "terrain" / "tta_terrain_metadata.json"
HYDRO_RIVERS_GEOJSON = ROOT / "data" / "processed" / "hydro" / "tta_hydrorivers.geojson"
FLOOD_HAZARDS_GEOJSON = ROOT / "data" / "processed" / "hazards" / "tta_territorial_constraints.geojson"

PALETTE_DATATHON = {
    "navy": "#1E3A52",
    "blue": "#2878B5",
    "turquoise": "#43A8A4",
    "green": "#27966F",
    "amber": "#E5A13A",
    "red": "#CE5252",
    "yellow": "#FACC15",
    "muted": "#94A3B8",
}

RISK_LEVEL_COLORS = {
    "vert": "#27966F",
    "jaune": "#FACC15",
    "orange": "#E5A13A",
    "rouge": "#CE5252",
}

ACCESS_CLASS_COLORS = {
    1: "#27966F",   # < 15 min
    2: "#E5A13A",   # 15 - 45 min
    3: "#CE5252",   # > 45 min
}


def _clean_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _clean_int(val: Any) -> int | None:
    f_val = _clean_float(val)
    return int(round(f_val)) if f_val is not None else None


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    txt = str(val).strip()
    if not txt or txt.lower() in {"none", "nan", "null", "<na>"}:
        return None
    return txt


def compute_access_class_from_minutes(temps_min: float | None) -> int | None:
    """Classe trajet officielle : < 15 min = 1, 15–45 min = 2, > 45 min = 3."""
    val = _clean_float(temps_min)
    if val is None or val < 0.0 or val > 600.0:
        return None
    if val < 15.0:
        return 1
    if val <= 45.0:
        return 2
    return 3


def _static_cache(fn):
    if st is not None and hasattr(st, "cache_data"):
        return st.cache_data(show_spinner=False)(fn)
    return fn


@_static_cache
def load_v2_travel_lookup() -> dict[str, dict[str, Any]]:
    """Charge la table v2 des temps de trajet & hôpitaux de référence par `commune_code`."""
    csv_path = V2_TRAVEL_CSV if V2_TRAVEL_CSV.is_file() else V1_TRAVEL_CSV
    if not csv_path.is_file():
        return {}
    df = pd.read_csv(csv_path, dtype={"commune_code": str})
    lookup: dict[str, dict[str, Any]] = {}
    for row in df.to_dict("records"):
        code = _clean_str(row.get("commune_code"))
        if not code:
            continue
        temps_min = _clean_float(row.get("temps_min"))
        cls = _clean_int(row.get("classe_trajet")) or compute_access_class_from_minutes(temps_min)
        lookup[code] = {
            "temps_min": temps_min,
            "distance_km": _clean_float(row.get("distance_km")),
            "classe_trajet": cls,
            "hospital_name": _clean_str(row.get("hospital_name")),
            "hospital_lat": _clean_float(row.get("hospital_lat")),
            "hospital_lon": _clean_float(row.get("hospital_lon")),
            "methode": _clean_str(row.get("methode")),
        }
    return lookup


@_static_cache
def load_static_gis_overlays() -> dict[str, Any]:
    """Charge relief MNT, hydrographie et zones d'aléas ABHL sans échec bloquant."""
    terrain_bounds = [-6.2923, 34.4560, -3.7540, 35.9730]
    if TERRAIN_META_JSON.is_file():
        try:
            meta = json.loads(TERRAIN_META_JSON.read_text(encoding="utf-8"))
            if isinstance(meta.get("bounds"), list) and len(meta["bounds"]) == 4:
                terrain_bounds = meta["bounds"]
        except (OSError, json.JSONDecodeError):
            pass

    terrain_png_b64 = None
    terrain_path = str(TERRAIN_PNG) if TERRAIN_PNG.is_file() else None
    if TERRAIN_PNG.is_file():
        try:
            try:
                from app.data_loader import get_clipped_hillshade_b64
            except ModuleNotFoundError:
                from data_loader import get_clipped_hillshade_b64

            terrain_png_b64 = get_clipped_hillshade_b64(TERRAIN_PNG, terrain_bounds) or None
        except Exception:
            import base64

            try:
                terrain_png_b64 = "data:image/png;base64," + base64.b64encode(TERRAIN_PNG.read_bytes()).decode("ascii")
            except OSError:
                terrain_png_b64 = None

    hydro_rivers = None
    if HYDRO_RIVERS_GEOJSON.is_file():
        try:
            hydro_rivers = json.loads(HYDRO_RIVERS_GEOJSON.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            hydro_rivers = None

    hazards = None
    if FLOOD_HAZARDS_GEOJSON.is_file():
        try:
            hazards = json.loads(FLOOD_HAZARDS_GEOJSON.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            hazards = None

    return {
        "terrain_png": terrain_path,
        "terrain_png_b64": terrain_png_b64,
        "terrain_bounds": terrain_bounds,
        "hydro_rivers": hydro_rivers,
        "hazards": hazards,
    }


def query_postgres_global_risk() -> dict[str, Any]:
    """Interroge les 4 tables PostgreSQL en lecture seule (`risk_daily`, `forecast_daily`, `thresholds`, `weather_daily`)."""
    summary: dict[str, Any] = {
        "pg_status": "DB_UNAVAILABLE",
        "error_detail": None,
        "risk_rows": [],
        "forecast_issued_on": None,
        "last_updated": None,
        "table_counts": {
            "risk_daily": 0,
            "forecast_daily": 0,
            "thresholds": 0,
            "weather_daily": 0,
        },
        "archive_period": None,
        "has_v3_columns": False,
        "has_weather_metrics_columns": False,
    }
    try:
        from src.tta_risk.db.database import get_connection
    except Exception as exc:
        summary["error_detail"] = str(exc)
        return summary

    try:
        with get_connection() as conn, conn.cursor() as cur:
            # 1. Statistiques de présence et période sur les 4 tables en une seule requête
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM weather.risk_daily),
                    (SELECT COUNT(*) FROM weather.forecast_daily),
                    (SELECT COUNT(*) FROM weather.thresholds),
                    (SELECT COUNT(*) FROM weather.weather_daily),
                    (SELECT MIN(date) FROM weather.weather_daily),
                    (SELECT MAX(date) FROM weather.weather_daily)
                """
            )
            c_risk, c_fc, c_thr, c_wd, min_d, max_d = cur.fetchone()
            summary["table_counts"] = {
                "risk_daily": int(c_risk),
                "forecast_daily": int(c_fc),
                "thresholds": int(c_thr),
                "weather_daily": int(c_wd),
            }
            if min_d is not None and max_d is not None:
                summary["archive_period"] = f"{min_d.isoformat()} → {max_d.isoformat()}"

            # 2. Lecture prioritaire de `weather.risk_daily` + `weather.thresholds`
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'weather' AND table_name = 'risk_daily'
                """
            )
            risk_cols = {str(r[0]) for r in cur.fetchall()}
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'weather' AND table_name = 'thresholds'
                """
            )
            thr_cols = {str(r[0]) for r in cur.fetchall()}
            has_v3_cols = {"score_global", "niveau_global"}.issubset(risk_cols)
            has_weather_cols = {"rain_danger_score", "heat_danger_score", "rain_status", "heat_status"}.issubset(risk_cols)
            has_ext_thr_cols = {
                "rain_3d_p65", "rain_3d_p80", "rain_3d_p90",
                "ann_heat_p80", "ann_heat_p90", "ann_heat_p95",
            }.issubset(thr_cols)
            summary["has_v3_columns"] = has_v3_cols
            summary["has_weather_metrics_columns"] = has_weather_cols

            thr_ext_select = (
                "t.rain_3d_p65, t.rain_3d_p80, t.rain_3d_p90, "
                "t.ann_heat_p80, t.ann_heat_p90, t.ann_heat_p95"
                if has_ext_thr_cols
                else "NULL::double precision AS rain_3d_p65, NULL::double precision AS rain_3d_p80, "
                "NULL::double precision AS rain_3d_p90, NULL::double precision AS ann_heat_p80, "
                "NULL::double precision AS ann_heat_p90, NULL::double precision AS ann_heat_p95"
            )

            cur.execute("SELECT MAX(forecast_issued_on), MAX(computed_at) FROM weather.risk_daily")
            latest_risk_issued, max_computed_at = cur.fetchone()

            if latest_risk_issued is not None:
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
                cur.execute(
                    f"""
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
                           r.data_status,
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
                    """,
                    (latest_risk_issued,),
                )
                cols = [c.name for c in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                if rows:
                    summary["pg_status"] = "CONNECTED"
                    summary["risk_rows"] = rows
                    summary["forecast_issued_on"] = latest_risk_issued.isoformat()
                    if max_computed_at is not None:
                        summary["last_updated"] = max_computed_at.isoformat()
                    return summary

            # 3. Fallback si `risk_daily` est vide mais `forecast_daily` contient des prévisions
            cur.execute("SELECT MAX(forecast_issued_on), MAX(ingested_at) FROM weather.forecast_daily")
            latest_fc_issued, max_ingested = cur.fetchone()
            if latest_fc_issued is not None:
                cur.execute(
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
                    (latest_fc_issued,),
                )
                cols = [c.name for c in cur.description]
                rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                summary["pg_status"] = "RISK_EMPTY_FORECAST_ONLY"
                summary["risk_rows"] = rows
                summary["forecast_issued_on"] = latest_fc_issued.isoformat()
                if max_ingested is not None:
                    summary["last_updated"] = max_ingested.isoformat()
                return summary

            summary["pg_status"] = "EMPTY"
            return summary
    except Exception as exc:
        summary["pg_status"] = "DB_UNAVAILABLE"
        summary["error_detail"] = str(exc)
        return summary


def _normalize_row(raw: dict[str, Any]) -> dict[str, Any]:
    td = raw.get("target_date")
    td_str = td.isoformat() if isinstance(td, date) else (_clean_str(td) or "")
    fi = raw.get("forecast_issued_on")
    fi_str = fi.isoformat() if isinstance(fi, date) else _clean_str(fi)
    ca = raw.get("computed_at")
    ca_str = ca.isoformat() if isinstance(ca, (datetime, date)) else _clean_str(ca)
    return {
        "commune_code": _clean_str(raw.get("commune_code")) or "",
        "forecast_issued_on": fi_str,
        "target_date": td_str,
        "precip_mm": _clean_float(raw.get("precip_mm")),
        "tmax_c": _clean_float(raw.get("tmax_c")),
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
        "computed_at": ca_str,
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


def build_global_risk_dataset(
    *,
    communes: list[dict[str, Any]] | None = None,
    commune_geojson: dict[str, Any] | None = None,
    facilities: list[dict[str, Any]] | None = None,
    travel_lookup: dict[str, dict[str, Any]] | None = None,
    gis_overlays: dict[str, Any] | None = None,
    pg_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble le jeu de données complet de la page Carte des risques globaux."""
    from data_loader import load_communes, load_communes_geojson, load_facilities

    base_communes = communes if communes is not None else load_communes()
    base_geojson = commune_geojson if commune_geojson is not None else load_communes_geojson()
    base_facilities = facilities if facilities is not None else load_facilities()
    tt_lookup = travel_lookup if travel_lookup is not None else load_v2_travel_lookup()
    overlays = gis_overlays if gis_overlays is not None else load_static_gis_overlays()
    pg = pg_payload if pg_payload is not None else query_postgres_global_risk()

    normalized_rows = [_normalize_row(r) for r in (pg.get("risk_rows") or [])]
    dates = sorted({r["target_date"] for r in normalized_rows if r.get("target_date")})
    records_by_date: dict[str, dict[str, dict[str, Any]]] = {d: {} for d in dates}
    for row in normalized_rows:
        if row["target_date"] in records_by_date and row["commune_code"]:
            records_by_date[row["target_date"]][row["commune_code"]] = row

    return {
        "pg_status": pg.get("pg_status", "DB_UNAVAILABLE"),
        "error_detail": pg.get("error_detail"),
        "has_v3_columns": bool(pg.get("has_v3_columns")),
        "has_weather_metrics_columns": bool(pg.get("has_weather_metrics_columns")),
        "table_counts": pg.get("table_counts") or {},
        "archive_period": pg.get("archive_period"),
        "forecast_issued_on": pg.get("forecast_issued_on"),
        "last_updated": pg.get("last_updated"),
        "dates": dates,
        "communes": base_communes,
        "geojson": base_geojson,
        "facilities": base_facilities,
        "travel_lookup": tt_lookup,
        "overlays": overlays,
        "records": normalized_rows,
        "records_by_date": records_by_date,
    }


def _cache_loader(fn):
    if st is not None and hasattr(st, "cache_data"):
        return st.cache_data(ttl=120, show_spinner=False)(fn)
    return fn


@_cache_loader
def get_global_risk_dataset() -> dict[str, Any]:
    """Version mise en cache court (120 s) pour Streamlit, vidée sur Actualiser."""
    return build_global_risk_dataset()


def build_global_risk_table(dataset: dict[str, Any], selected_date: str | None) -> pd.DataFrame:
    """Construit la table complète des 146 communes jointes strictement par `commune_code`."""
    communes = dataset.get("communes") or []
    tt_lookup = dataset.get("travel_lookup") or {}
    date_records = (dataset.get("records_by_date") or {}).get(selected_date or "", {})

    rows: list[dict[str, Any]] = []
    for c in communes:
        code = _clean_str(c.get("commune_code")) or ""
        tt = tt_lookup.get(code) or {}
        rec = date_records.get(code)

        temps_min = _clean_float(tt.get("temps_min"))
        classe_trajet = _clean_int(rec.get("classe_trajet") if rec else None)
        if classe_trajet is None:
            classe_trajet = _clean_int(tt.get("classe_trajet")) or compute_access_class_from_minutes(temps_min)

        data_status = (rec.get("data_status") if rec else None) or "DATA_UNAVAILABLE"
        score = _clean_int(rec.get("score")) if rec else None
        niveau = _clean_str(rec.get("niveau")) if rec else None
        danger = _clean_int(rec.get("danger")) if rec else None
        rain_level = _clean_int(rec.get("rain_level")) if rec else None
        heat_level = _clean_int(rec.get("heat_level")) if rec else None
        raison = _clean_str(rec.get("raison")) if rec else None
        dominant = _clean_str(rec.get("dominant")) if rec else None

        # Respect strict : jamais de score/niveau simulé hors DATA_AVAILABLE
        if data_status != "DATA_AVAILABLE":
            score = None
            niveau = None
            danger = None
            raison = None

        rain_danger_score = _clean_int(rec.get("rain_danger_score")) if rec else None
        heat_danger_score = _clean_int(rec.get("heat_danger_score")) if rec else None
        rain_status = _clean_str(rec.get("rain_status")) if rec else None
        heat_status = _clean_str(rec.get("heat_status")) if rec else None
        rain_quality = _clean_str(rec.get("rain_quality")) if rec else None
        rain_pattern = _clean_str(rec.get("rain_pattern")) if rec else None
        precip_24h = _clean_float(rec.get("precip_24h")) if rec else None
        precip_forecast_3d = _clean_float(rec.get("precip_forecast_3d")) if rec else None

        # ---- Score affiché 0-100 (D-021) : base -> calcul (priorisant rain_danger_score/heat_danger_score)
        row_score = {
            "data_status": data_status,
            "score_global": _clean_float(rec.get("score_global")) if rec else None,
            "niveau_global": _clean_str(rec.get("niveau_global")) if rec else None,
            "rain_danger_score": rain_danger_score,
            "heat_danger_score": heat_danger_score,
            "rain_status": rain_status,
            "heat_status": heat_status,
            "rain_level": rain_level,
            "heat_level": heat_level,
            "temps_min": temps_min,
            "score": score,
            "niveau": niveau,
        }
        sep_ok = (
            rain_status == "DATA_AVAILABLE"
            and heat_status == "DATA_AVAILABLE"
            and rain_danger_score is not None
            and heat_danger_score is not None
        )
        score_valeur = None
        niveau_valeur = None
        score_source = None
        if data_status == "DATA_AVAILABLE" or sep_ok:
            if row_score["score_global"] is not None:
                score_valeur = row_score["score_global"]
                niveau_valeur = row_score["niveau_global"] or niveau_affiche(row_score)
                score_source = "BASE"
            else:
                score_calc, niveau_calc, _ = score_calcule(row_score)
                if score_calc is not None:
                    score_valeur, niveau_valeur, score_source = score_calc, niveau_calc, "CALCULE"
                elif score is not None:
                    # Jamais injecter un score 0-9 dans score_global (aucun mélange d'échelles)
                    score_source = "HISTORIQUE"

        # ---- Population exposée = population × S/100 (propriété dérivée, jamais un facteur)
        population_brute = _clean_int(c.get("population_2024"))
        population_exposee = None
        if population_brute is not None and score_valeur is not None:
            population_exposee = int(round(float(population_brute) * float(score_valeur) / 100.0))
        rows.append(
            {
                "commune_code": code,
                "name_fr": c.get("name_fr") or code,
                "province": c.get("province") or "Non renseignée",
                "milieu": c.get("milieu") or "Non renseigné",
                "population_2024": _clean_int(c.get("population_2024")),
                "centroid_lat": _clean_float(c.get("centroid_lat")),
                "centroid_lon": _clean_float(c.get("centroid_lon")),
                "target_date": (rec.get("target_date") if rec else None) or selected_date,
                "forecast_issued_on": (rec.get("forecast_issued_on") if rec else None)
                or dataset.get("forecast_issued_on"),
                "precip_mm": _clean_float(rec.get("precip_mm")) if rec else None,
                "tmax_c": _clean_float(rec.get("tmax_c")) if rec else None,
                "rain_p65": _clean_float(rec.get("rain_p65")) if rec else None,
                "rain_p80": _clean_float(rec.get("rain_p80")) if rec else None,
                "rain_p90": _clean_float(rec.get("rain_p90")) if rec else None,
                "rain_3d_p65": _clean_float(rec.get("rain_3d_p65")) if rec else None,
                "rain_3d_p80": _clean_float(rec.get("rain_3d_p80")) if rec else None,
                "rain_3d_p90": _clean_float(rec.get("rain_3d_p90")) if rec else None,
                "heat_p65": _clean_float(rec.get("heat_p65")) if rec else None,
                "heat_p80": _clean_float(rec.get("heat_p80")) if rec else None,
                "heat_p90": _clean_float(rec.get("heat_p90")) if rec else None,
                "ann_heat_p80": _clean_float(rec.get("ann_heat_p80")) if rec else None,
                "ann_heat_p90": _clean_float(rec.get("ann_heat_p90")) if rec else None,
                "ann_heat_p95": _clean_float(rec.get("ann_heat_p95")) if rec else None,
                "rain_level": rain_level,
                "heat_level": heat_level,
                "danger": danger,
                "dominant": dominant,
                "temps_min": temps_min,
                "distance_km": _clean_float(tt.get("distance_km")),
                "classe_trajet": classe_trajet,
                "hospital_name": tt.get("hospital_name"),
                "hospital_lat": _clean_float(tt.get("hospital_lat")),
                "hospital_lon": _clean_float(tt.get("hospital_lon")),
                "score": score,
                "niveau": niveau,
                "score_global": score_valeur,
                "niveau_global": niveau_valeur,
                "score_source": score_source,
                "population_exposee": population_exposee,
                "rain_danger_score": rain_danger_score,
                "heat_danger_score": heat_danger_score,
                "rain_status": rain_status,
                "heat_status": heat_status,
                "rain_quality": rain_quality,
                "rain_pattern": rain_pattern,
                "precip_24h": precip_24h,
                "precip_forecast_3d": precip_forecast_3d,
                "raison": raison,
                "data_status": data_status,
            }
        )
    return pd.DataFrame(rows)


def build_justified_alerts(df: pd.DataFrame, pg_status: str) -> pd.DataFrame:
    """Construit le centre d'alertes strictement à partir des données vérifiées."""
    if df is None or df.empty:
        return pd.DataFrame()

    alerts: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        code = row["commune_code"]
        name = row["name_fr"]
        prov = row["province"]
        status = row["data_status"]
        r_st = _clean_str(row.get("rain_status"))
        h_st = _clean_str(row.get("heat_status"))
        r_lvl = (
            _clean_int(row.get("rain_danger_score"))
            if r_st == "DATA_AVAILABLE"
            else (None if r_st is not None else (_clean_int(row.get("rain_danger_score")) if _clean_int(row.get("rain_danger_score")) is not None else row["rain_level"]))
        )
        h_lvl = (
            _clean_int(row.get("heat_danger_score"))
            if h_st == "DATA_AVAILABLE"
            else (None if h_st is not None else (_clean_int(row.get("heat_danger_score")) if _clean_int(row.get("heat_danger_score")) is not None else row["heat_level"]))
        )
        precip = row["precip_mm"]
        tmax = row["tmax_c"]
        temps = row["temps_min"]

        # Alertes pilotées par le score affiché (V3 si disponible, sinon repli explicite 0-9).
        echelle = echelle_affichee(row)
        niveau_row = niveau_affiche(row)
        score_row = score_affiche(row)
        if echelle == "0-100" and niveau_row in {"rouge", "orange", "jaune"} and score_row is not None:
            degrade = {"rouge": "Risque critique", "orange": "Risque élevé", "jaune": "Vigilance"}[niveau_row]
            eff_d = max(v for v in (r_lvl, h_lvl) if v is not None) if (r_lvl is not None or h_lvl is not None) else row.get("danger")
            d_txt = f"{int(eff_d)}/3" if pd.notna(eff_d) else "—"
            c_txt = f"cl. {int(row['classe_trajet'])}" if pd.notna(row.get("classe_trajet")) else "—"
            rsn_txt = row.get("raison") or "météo combinée"
            alerts.append(
                {
                    "commune_code": code,
                    "commune": name,
                    "province": prov,
                    "catégorie": degrade,
                    "priorité": {"rouge": 1, "orange": 2, "jaune": 3}[niveau_row],
                    "indicateur": f"Score {format_score_affiche(row)} ({niveau_row})",
                    "détail": f"Météo {d_txt} × Trajet {c_txt} · Facteur : {rsn_txt}",
                }
            )
        elif echelle == "0-9" and status == "DATA_AVAILABLE" and score_row is not None:
            sc_int = int(score_row)
            if sc_int >= 6:
                alerts.append(
                    {
                        "commune_code": code,
                        "commune": name,
                        "province": prov,
                        "catégorie": "Risque critique",
                        "priorité": 1,
                        "indicateur": f"Score {sc_int}/9 (rouge)",
                        "détail": f"Danger météo {int(row['danger'])} × Trajet cl. {int(row['classe_trajet'])} · Facteur : {row['raison']}",
                    }
                )
            elif sc_int >= 3:
                alerts.append(
                    {
                        "commune_code": code,
                        "commune": name,
                        "province": prov,
                        "catégorie": "Risque élevé",
                        "priorité": 2,
                        "indicateur": f"Score {sc_int}/9 (orange)",
                        "détail": f"Danger météo {int(row['danger'])} × Trajet cl. {int(row['classe_trajet'])} · Facteur : {row['raison']}",
                    }
                )

        if pg_status in {"CONNECTED", "RISK_EMPTY_FORECAST_ONLY"}:
            if pd.notna(r_lvl):
                if int(r_lvl) >= 2:
                    alerts.append(
                        {
                            "commune_code": code,
                            "commune": name,
                            "province": prov,
                            "catégorie": "Pluie",
                            "priorité": 2 if int(r_lvl) == 3 else 3,
                            "indicateur": f"Pluie niveau {int(r_lvl)}/3"
                            + (f" ({precip:.1f} mm)" if pd.notna(precip) else ""),
                            "détail": (
                                f"Seuil P80={row['rain_p80']:.1f} mm / P90={row['rain_p90']:.1f} mm"
                                if pd.notna(row["rain_p80"]) and pd.notna(row["rain_p90"])
                                else "Dépassement seuil pluie"
                            ),
                        }
                    )
            elif r_st is None and pd.notna(precip) and pd.notna(row["rain_p80"]) and float(precip) >= float(row["rain_p80"]):
                alerts.append(
                    {
                        "commune_code": code,
                        "commune": name,
                        "province": prov,
                        "catégorie": "Pluie",
                        "priorité": 3,
                        "indicateur": f"{precip:.1f} mm (≥ P80)",
                        "détail": f"Seuil P80 = {row['rain_p80']:.1f} mm",
                    }
                )

            eff_h80 = (
                max(float(row["heat_p80"]), float(row["ann_heat_p90"]))
                if pd.notna(row.get("heat_p80")) and pd.notna(row.get("ann_heat_p90"))
                else (_clean_float(row.get("heat_p80")))
            )
            eff_h90 = (
                max(float(row["heat_p90"]), float(row["ann_heat_p95"]))
                if pd.notna(row.get("heat_p90")) and pd.notna(row.get("ann_heat_p95"))
                else (_clean_float(row.get("heat_p90")))
            )
            if pd.notna(h_lvl):
                if int(h_lvl) >= 2:
                    alerts.append(
                        {
                            "commune_code": code,
                            "commune": name,
                            "province": prov,
                            "catégorie": "Chaleur",
                            "priorité": 2 if int(h_lvl) == 3 else 3,
                            "indicateur": f"Chaleur niveau {int(h_lvl)}/3"
                            + (f" ({tmax:.1f} °C)" if pd.notna(tmax) else ""),
                            "détail": (
                                f"Seuil P80={eff_h80:.1f} °C / P90={eff_h90:.1f} °C"
                                if eff_h80 is not None and eff_h90 is not None
                                else "Dépassement seuil chaleur"
                            ),
                        }
                    )
            elif h_st is None and pd.notna(tmax) and eff_h80 is not None and float(tmax) >= eff_h80:
                alerts.append(
                    {
                        "commune_code": code,
                        "commune": name,
                        "province": prov,
                        "catégorie": "Chaleur",
                        "priorité": 3,
                        "indicateur": f"{tmax:.1f} °C (≥ P80)",
                        "détail": f"Seuil P80 = {eff_h80:.1f} °C",
                    }
                )

        if pd.notna(temps) and float(temps) > 45.0:
            alerts.append(
                {
                    "commune_code": code,
                    "commune": name,
                    "province": prov,
                    "catégorie": "Accessibilité > 45 min",
                    "priorité": 4,
                    "indicateur": f"{float(temps):.1f} min (Classe 3)",
                    "détail": f"Hôpital : {row['hospital_name'] or 'Non renseigné'}",
                }
            )

    if not alerts:
        return pd.DataFrame()
    out = pd.DataFrame(alerts).sort_values(
        by=["priorité", "catégorie", "commune"],
        ascending=[True, True, True],
    )
    return out.drop(columns=["priorité"]).reset_index(drop=True)


def compute_global_kpis(
    df: pd.DataFrame,
    alerts_df: pd.DataFrame,
    pg_status: str,
) -> dict[str, Any]:
    """Calcule les 6 KPIs réglementaires de la Carte des risques globaux."""
    total_communes = int(len(df))
    temps_valid = df["temps_min"].dropna() if not df.empty else pd.Series(dtype=float)
    avg_access_min = round(float(temps_valid.mean()), 1) if len(temps_valid) else None
    over_45_count = int((temps_valid > 45.0).sum()) if len(temps_valid) else None

    avail_mask = (df["data_status"] == "DATA_AVAILABLE") & df["score"].notna() if not df.empty else pd.Series(dtype=bool)
    avail_count = int(avail_mask.sum()) if not df.empty else 0
    insuff_count = int((df["data_status"] == "DATA_INSUFFICIENT").sum()) if not df.empty else 0
    unavail_count = int((df["data_status"] == "DATA_UNAVAILABLE").sum()) if not df.empty else total_communes

    v3_avail_mask = df["score_global"].notna() if (not df.empty and "score_global" in df.columns) else pd.Series(dtype=bool)
    v3_active = pg_status == "CONNECTED" and bool(v3_avail_mask.any())
    has_risk_scores = pg_status == "CONNECTED" and (avail_count > 0 or v3_active)
    if has_risk_scores:
        high_crit_mask = avail_mask & (df["score"] >= 3)
        high_crit_count: int | None = int(high_crit_mask.sum()) if avail_count > 0 else 0
        rouge_mask = avail_mask & (df["niveau"] == "rouge")
        exposed_pop_rouge: int | None = int(df.loc[rouge_mask, "population_2024"].dropna().sum()) if avail_count > 0 else 0
        exposed_pop_high_crit: int | None = int(df.loc[high_crit_mask, "population_2024"].dropna().sum()) if avail_count > 0 else 0
        # --- indicateurs V3 (D-021) : jamais mélangés avec l'échelle 0-9
        if v3_active:
            v3_high_mask = v3_avail_mask & (df["score_global"] >= 50.0)
            v3_rouge_mask = v3_avail_mask & (df["niveau_global"] == "rouge")
            v3_high_critical_count: int | None = int(v3_high_mask.sum())
            v3_exposed_population_rouge: int | None = int(df.loc[v3_rouge_mask, "population_2024"].dropna().sum())
            v3_exposed_population_high_critical: int | None = int(df.loc[v3_high_mask, "population_2024"].dropna().sum())
            exposed_population: int | None = (
                int(df.loc[v3_avail_mask, "population_exposee"].dropna().sum())
                if "population_exposee" in df.columns
                else None
            )
            rouge_score: int | None = int(v3_rouge_mask.sum())
            score_scale: str | None = "0-100"
        else:
            v3_high_critical_count = None
            v3_exposed_population_rouge = None
            v3_exposed_population_high_critical = None
            exposed_population = None
            rouge_score = None
            score_scale = "0-9"
    else:
        high_crit_count = None
        exposed_pop_rouge = None
        exposed_pop_high_crit = None
        v3_high_critical_count = None
        v3_exposed_population_rouge = None
        v3_exposed_population_high_critical = None
        exposed_population = None
        rouge_score = None
        score_scale = None

    return {
        "total_communes": total_communes,
        "high_critical_count": high_crit_count,
        "exposed_population_rouge": exposed_pop_rouge,
        "exposed_population_high_critical": exposed_pop_high_crit,
        "v3_high_critical_count": v3_high_critical_count,
        "v3_exposed_population_rouge": v3_exposed_population_rouge,
        "v3_exposed_population_high_critical": v3_exposed_population_high_critical,
        "exposed_population": exposed_population,
        "rouge_score_count": rouge_score,
        "score_scale": score_scale,
        "avg_access_min": avg_access_min,
        "over_45_count": over_45_count,
        "alerts_count": int(len(alerts_df)) if alerts_df is not None else 0,
        "available_count": avail_count,
        "v3_available_count": int(v3_avail_mask.sum()) if not df.empty and "score_global" in df.columns else 0,
        "insufficient_count": insuff_count,
        "unavailable_count": unavail_count,
        "has_risk_scores": has_risk_scores,
    }


def compute_global_analytics(df: pd.DataFrame) -> dict[str, Any]:
    """Calcule la répartition des risques, le top 10 exposé, la population et les facteurs dominants."""
    if df is None or df.empty:
        return {
            "risk_distribution": [],
            "top10": pd.DataFrame(),
            "dominant_factors": [],
            "score_scale": None,
        }

    v3_active = "score_global" in df.columns and bool(df["score_global"].notna().any())
    if v3_active:
        avail = df[df["score_global"].notna()]
        level_col = "niveau_global"
        score_scale = "0-100"
        level_specs = (
            ("rouge", "Critique — Rouge (≥ 85)", RISK_LEVEL_COLORS["rouge"]),
            ("orange", "Élevé — Orange (50–85)", RISK_LEVEL_COLORS["orange"]),
            ("jaune", "Vigilance — Jaune (25–50)", RISK_LEVEL_COLORS["jaune"]),
            ("vert", "Faible — Vert (< 25)", RISK_LEVEL_COLORS["vert"]),
        )
    else:
        avail = df[(df["data_status"] == "DATA_AVAILABLE") & df["score"].notna()]
        level_col = "niveau"
        score_scale = "0-9" if len(avail) > 0 else None
        level_specs = (
            ("rouge", "Critique — Rouge (6–9)", RISK_LEVEL_COLORS["rouge"]),
            ("orange", "Élevé — Orange (3–4)", RISK_LEVEL_COLORS["orange"]),
            ("jaune", "Modéré — Jaune (1–2)", RISK_LEVEL_COLORS["jaune"]),
            ("vert", "Faible — Vert (0)", RISK_LEVEL_COLORS["vert"]),
        )

    dist_rows = []
    for key, label, color in level_specs:
        sub = avail[avail[level_col] == key]
        dist_rows.append(
            {
                "niveau": key,
                "label": label,
                "communes": int(len(sub)),
                "population_2024": int(sub["population_2024"].dropna().sum()) if len(sub) else 0,
                "color": color,
            }
        )
    insuff = df[df["data_status"] == "DATA_INSUFFICIENT"] if not v3_active else df[(df["data_status"] == "DATA_INSUFFICIENT") & df["score_global"].isna()]
    unavail = df[df["data_status"] == "DATA_UNAVAILABLE"] if not v3_active else df[(df["data_status"] == "DATA_UNAVAILABLE") & df["score_global"].isna()]
    if len(insuff) > 0:
        dist_rows.append(
            {
                "niveau": "DATA_INSUFFICIENT",
                "label": "Données insuffisantes",
                "communes": int(len(insuff)),
                "population_2024": int(insuff["population_2024"].dropna().sum()),
                "color": "#64748B",
            }
        )
    if len(unavail) > 0:
        dist_rows.append(
            {
                "niveau": "DATA_UNAVAILABLE",
                "label": "Données indisponibles",
                "communes": int(len(unavail)),
                "population_2024": int(unavail["population_2024"].dropna().sum()),
                "color": PALETTE_DATATHON["muted"],
            }
        )

    # Top 10 communes exposées : réutilise le tri unifié de priorité (`_sort_priority_rows`)
    if len(avail) > 0:
        top10 = _sort_priority_rows(avail).head(10).reset_index(drop=True)
    else:
        top10 = pd.DataFrame()

    dominant_rows = []
    if len(avail) > 0:
        reason_labels = {
            "pluie": ("Pluie", PALETTE_DATATHON["blue"]),
            "chaleur": ("Chaleur", PALETTE_DATATHON["red"]),
            "eloignement": ("Éloignement", PALETTE_DATATHON["amber"]),
        }
        counts = avail["raison"].value_counts().to_dict()
        for r_key, (r_lbl, r_col) in reason_labels.items():
            dominant_rows.append(
                {
                    "raison": r_lbl,
                    "communes": int(counts.get(r_key, 0)),
                    "color": r_col,
                }
            )

    return {
        "risk_distribution": dist_rows,
        "top10": top10,
        "dominant_factors": dominant_rows,
        "score_scale": score_scale,
    }


def _resolve_row_danger_scores(row: dict[str, Any] | pd.Series) -> tuple[int | None, int | None]:
    """Résout `(rain_danger_score, heat_danger_score)` en priorisant les statuts séparés."""
    r_st = _clean_str(row.get("rain_status"))
    h_st = _clean_str(row.get("heat_status"))
    r_val = (
        _clean_int(row.get("rain_danger_score"))
        if r_st == "DATA_AVAILABLE"
        else (
            None
            if r_st is not None
            else (
                _clean_int(row.get("rain_danger_score"))
                if _clean_int(row.get("rain_danger_score")) is not None
                else _clean_int(row.get("rain_level"))
            )
        )
    )
    h_val = (
        _clean_int(row.get("heat_danger_score"))
        if h_st == "DATA_AVAILABLE"
        else (
            None
            if h_st is not None
            else (
                _clean_int(row.get("heat_danger_score"))
                if _clean_int(row.get("heat_danger_score")) is not None
                else _clean_int(row.get("heat_level"))
            )
        )
    )
    return r_val, h_val


def _sort_priority_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Trie les communes selon la règle de priorité existante (sans mélanger 0-100 et 0-9).

    Ordre :
    1. Communes ayant un score valide sur l'échelle active (`score_global` V3 prioritaire,
       sinon score historique `0–9`), avant les communes insuffisantes / indisponibles.
    2. Score décroissant.
    3. À score égal : `population_2024` décroissante, `temps_min` décroissant, `name_fr` croissant.
    """
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()

    work = df.copy()
    if "commune_code" in work.columns:
        work = work.drop_duplicates(subset=["commune_code"], keep="first").reset_index(drop=True)

    records = work.to_dict("records")
    v3_active = any(echelle_affichee(r) == "0-100" for r in records)

    prio_avail: list[int] = []
    prio_score: list[float | None] = []
    for rec in records:
        echelle = echelle_affichee(rec)
        sc = score_affiche(rec)
        if v3_active:
            ok = echelle == "0-100" and sc is not None
            prio_avail.append(1 if ok else 0)
            prio_score.append(float(sc) if ok else None)
        else:
            ok = echelle == "0-9" and sc is not None and rec.get("data_status") == "DATA_AVAILABLE"
            prio_avail.append(1 if ok else 0)
            prio_score.append(float(sc) if ok else None)

    work["_prio_avail"] = prio_avail
    work["_prio_score"] = pd.to_numeric(pd.Series(prio_score, index=work.index), errors="coerce")
    for col in ("population_2024", "temps_min"):
        if col not in work.columns:
            work[col] = None
    if "name_fr" not in work.columns:
        work["name_fr"] = work.get("commune_code", "")

    sorted_df = work.sort_values(
        by=["_prio_avail", "_prio_score", "population_2024", "temps_min", "name_fr"],
        ascending=[False, False, False, False, True],
        na_position="last",
    )
    return sorted_df.drop(columns=["_prio_avail", "_prio_score"]).reset_index(drop=True)


def build_priority_communes_table(df: pd.DataFrame) -> pd.DataFrame:
    """Construit la liste ordonnée des communes prioritaires en réutilisant `score_provider`."""
    if df is None or df.empty:
        return pd.DataFrame()

    sorted_df = _sort_priority_rows(df)
    rows: list[dict[str, Any]] = []
    for idx, rec in enumerate(sorted_df.to_dict("records"), start=1):
        echelle = echelle_affichee(rec)
        sc_val = score_affiche(rec)
        niv_val = niveau_affiche(rec)
        sc_txt = format_score_affiche(rec)
        status = _clean_str(rec.get("data_status")) or "DATA_UNAVAILABLE"
        if niv_val is not None:
            niveau_lbl = niv_val
            niveau_key = niv_val.lower()
        elif status == "DATA_INSUFFICIENT":
            niveau_lbl = "Données insuffisantes"
            niveau_key = "unavailable"
        else:
            niveau_lbl = "Indisponible"
            niveau_key = "unavailable"

        r_score, h_score = _resolve_row_danger_scores(rec)
        temps_val = _clean_float(rec.get("temps_min"))
        pop_val = _clean_int(rec.get("population_2024"))
        pop_exp = _clean_int(rec.get("population_exposee"))
        if pop_exp is None and pop_val is not None and echelle == "0-100" and sc_val is not None:
            pop_exp = int(round(float(pop_val) * float(sc_val) / 100.0))

        rows.append(
            {
                "Rang": idx,
                "commune_code": _clean_str(rec.get("commune_code")) or "",
                "Commune": str(rec.get("name_fr") or rec.get("commune_code") or ""),
                "Province": str(rec.get("province") or "Non renseignée"),
                "Score global": sc_txt,
                "score_val": sc_val,
                "echelle": echelle,
                "Niveau de risque": niveau_lbl,
                "niveau_key": niveau_key,
                "Score de danger pluie": r_score,
                "Score de danger chaleur": h_score,
                "Temps d'accès aux soins (minutes)": round(temps_val, 1) if temps_val is not None else None,
                "Population": pop_val,
                "Population exposée": pop_exp,
                "data_status": status,
            }
        )
    return pd.DataFrame(rows)


def priority_table_to_csv_bytes(priority_df: pd.DataFrame) -> bytes:
    """Exporte la liste de priorités en CSV UTF-8 BOM sans jamais remplacer NULL par 0."""
    export_cols = [
        ("Rang", "Rang"),
        ("commune_code", "Code commune"),
        ("Commune", "Commune"),
        ("Province", "Province"),
        ("score_val", "Score global"),
        ("echelle", "Échelle"),
        ("Niveau de risque", "Niveau de risque"),
        ("Score de danger pluie", "Score de danger pluie"),
        ("Score de danger chaleur", "Score de danger chaleur"),
        ("Temps d'accès aux soins (minutes)", "Temps d'accès aux soins (minutes)"),
        ("Population", "Population"),
        ("Population exposée", "Population exposée"),
        ("data_status", "Statut données"),
    ]
    if priority_df is None or priority_df.empty:
        return (",".join(lbl for _, lbl in export_cols) + "\n").encode("utf-8-sig")

    present = [(src, lbl) for src, lbl in export_cols if src in priority_df.columns]
    out_df = priority_df[[src for src, _ in present]].rename(columns=dict(present))
    return out_df.to_csv(index=False, na_rep="").encode("utf-8-sig")


def explain_commune_risk(row: dict[str, Any] | pd.Series, pg_status: str) -> str:
    """Produit une explication claire, factuelle et transparente du risque d'une commune."""
    status = row.get("data_status") or "DATA_UNAVAILABLE"
    score = _clean_int(row.get("score"))
    danger = _clean_int(row.get("danger"))
    classe = _clean_int(row.get("classe_trajet"))
    raison = row.get("raison")
    temps = row.get("temps_min")
    hospital = row.get("hospital_name") or "hôpital de référence non renseigné"

    temps_txt = f"{float(temps):.1f} min" if _clean_float(temps) is not None else "temps indisponible"

    if pg_status in {"DB_UNAVAILABLE", "EMPTY", "RISK_EMPTY_FORECAST_ONLY"} or (status != "DATA_AVAILABLE" and _clean_float(row.get("score_global")) is None):
        if status == "DATA_INSUFFICIENT":
            return (
                f"Score global non calculable (DATA_INSUFFICIENT) : au moins un seuil climatique "
                f"historique (pluie ou chaleur) manque pour ce mois. L'accessibilité hospitalière est "
                f"de {temps_txt} (classe {classe or '—'}) vers {hospital}."
            )
        return (
            f"Score global indisponible ({status}) : aucune valeur météo/risque validée en base pour "
            f"cette commune à cette date (jamais assimilé à un risque nul). Accessibilité mesurée : "
            f"{temps_txt} (classe {classe or '—'}) vers {hospital}."
        )

    reason_text = {
        "pluie": "les précipitations prévues (facteur dominant)",
        "chaleur": "la chaleur prévue (facteur dominant)",
        "eloignement": "l'éloignement routier vers l'hôpital (facteur dominant)",
    }.get(str(raison), "le croisement météo × trajet")

    score_base = _clean_float(row.get("score_global"))
    niveau_base = _clean_str(row.get("niveau_global"))
    score_calc, niveau_calc, detail = score_calcule(row)
    score_aff = score_base if score_base is not None else score_calc
    niveau_aff = (niveau_base or niveau_affiche(row)) if score_base is not None else niveau_calc

    r_val = _clean_int(row.get("rain_danger_score"))
    if r_val is None and _clean_str(row.get("rain_status")) is None:
        r_val = _clean_int(row.get("rain_level"))
    h_val = _clean_int(row.get("heat_danger_score"))
    if h_val is None and _clean_str(row.get("heat_status")) is None:
        h_val = _clean_int(row.get("heat_level"))
    r_txt = f"{r_val}/3" if r_val is not None else "—"
    h_txt = f"{h_val}/3" if h_val is not None else "—"

    if score_aff is not None and niveau_aff is not None:
        meteo = detail.get("M")
        acces = detail.get("A")
        meteo_txt = f"{float(meteo):.2f}".replace(".", ",") if meteo is not None else "—"
        acces_txt = f"{float(acces):.2f}".replace(".", ",") if acces is not None else "—"
        score_txt = f"{float(score_aff):.1f}".replace(".", ",")
        return (
            f"Score global {score_txt}/100 ({niveau_aff}) = météo M {meteo_txt} "
            f"(pluie {r_txt}, chaleur {h_txt}) "
            f"× accès (0,60 + 0,40 × {acces_txt}) pour {temps_txt} vers {hospital} "
            f"(classe {classe or '—'}). Explication D-018 : {reason_text}."
        )

    if score is not None and danger is not None and classe is not None:
        return (
            f"Score global {int(score)}/9 ({row.get('niveau')}) = danger météo {int(danger)}/3 × "
            f"classe d'accès {int(classe)}/3 ({temps_txt} vers {hospital}). "
            f"Explication D-018 : {reason_text}."
        )
    return (
        f"Score global indisponible ({status}) : accessibilité {temps_txt} vers {hospital}."
    )
