import os

import pandas as pd
import psycopg
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST"),
        port=int(os.getenv("POSTGRES_PORT")),
        dbname=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD"),
        connect_timeout=10,
    )


# ---------------------------------------------------------------------------
# Historique météo (weather.weather_daily)
# ---------------------------------------------------------------------------

upsert_query = """
INSERT INTO weather.weather_daily
    (commune_code, date, precipitation_sum, temperature_2m_max)
VALUES (%s, %s, %s, %s)
ON CONFLICT (commune_code, date) DO UPDATE
SET precipitation_sum  = EXCLUDED.precipitation_sum,
    temperature_2m_max = EXCLUDED.temperature_2m_max,
    ingested_at        = now(); """


def convert_df_to_rows(df):
    # NaN pandas -> None, sinon Postgres stocke 'NaN' au lieu de NULL
    clean = df.astype(object).where(df.notna(), None)
    rows = list(
        clean[
            [
                "commune_code",
                "date",
                "precipitation_sum",
                "temperature_2m_max",
            ]
        ].itertuples(index=False, name=None)
    )
    return rows


def load_weather_rows(rows):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(upsert_query, rows)
            conn.commit()
    return len(rows)


def read_weather_daily():
    query = """
        SELECT commune_code, date, precipitation_sum, temperature_2m_max
        FROM weather.weather_daily
    """
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            columns = [col.name for col in cursor.description]
            data = cursor.fetchall()
    return pd.DataFrame(data, columns=columns)


def _get_table_columns(cursor, schema: str, table: str) -> set[str]:
    """Retourne les noms de colonnes réelles d'une table PostgreSQL (vide si curseur mocké)."""
    try:
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            """,
            (schema, table),
        )
        rows = cursor.fetchall()
    except Exception:
        return set()
    if not isinstance(rows, list):
        return set()
    return {str(r[0]) for r in rows if isinstance(r, (tuple, list)) and len(r) >= 1}


# ---------------------------------------------------------------------------
# Seuils (weather.thresholds)
# ---------------------------------------------------------------------------

COLONNES_THRESHOLDS_LEGACY = (
    "commune_code",
    "month",
    "rain_p65",
    "rain_p80",
    "rain_p90",
    "heat_p65",
    "heat_p80",
    "heat_p90",
)

COLONNES_THRESHOLDS_EXTENDED_EXTRA = (
    "rain_3d_p65",
    "rain_3d_p80",
    "rain_3d_p90",
    "ann_heat_p80",
    "ann_heat_p90",
    "ann_heat_p95",
)

COLONNES_THRESHOLDS_EXTENDED = (
    *COLONNES_THRESHOLDS_LEGACY,
    *COLONNES_THRESHOLDS_EXTENDED_EXTRA,
)

replace_thresholds_query = """
INSERT INTO weather.thresholds
    (commune_code, month,
     rain_p65, rain_p80, rain_p90,
     heat_p65, heat_p80, heat_p90)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
"""

replace_thresholds_extended_query = """
INSERT INTO weather.thresholds
    (commune_code, month,
     rain_p65, rain_p80, rain_p90,
     heat_p65, heat_p80, heat_p90,
     rain_3d_p65, rain_3d_p80, rain_3d_p90,
     ann_heat_p80, ann_heat_p90, ann_heat_p95)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
"""


def replace_thresholds(df):
    """Remplace tout le contenu de `weather.thresholds` dans une seule transaction."""
    # Garde : un DataFrame vide viderait la table sans rien réinsérer
    if df is None or df.empty:
        raise ValueError(
            "replace_thresholds : DataFrame vide, weather.thresholds n'est pas modifiée."
        )

    # NaN pandas -> None (sinon Postgres stocke 'NaN' au lieu de NULL)
    clean = df.astype(object).where(df.notna(), None)
    has_ext_df = all(col in clean.columns for col in COLONNES_THRESHOLDS_EXTENDED)

    with get_connection() as conn:
        with conn.cursor() as cursor:
            db_cols = _get_table_columns(cursor, "weather", "thresholds")
            use_ext = has_ext_df and all(col in db_cols for col in COLONNES_THRESHOLDS_EXTENDED_EXTRA)
            cols = list(COLONNES_THRESHOLDS_EXTENDED if use_ext else COLONNES_THRESHOLDS_LEGACY)
            query = replace_thresholds_extended_query if use_ext else replace_thresholds_query
            rows = list(clean[cols].itertuples(index=False, name=None))
            cursor.execute("DELETE FROM weather.thresholds")
            cursor.executemany(query, rows)
        conn.commit()
    return len(rows)


# ---------------------------------------------------------------------------
# Prévisions (weather.forecast_daily)
# ---------------------------------------------------------------------------


upsert_forecast_query = """
INSERT INTO weather.forecast_daily
    (commune_code, forecast_issued_on, target_date, precip_mm, tmax_c)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (commune_code, forecast_issued_on, target_date) DO UPDATE
SET precip_mm   = EXCLUDED.precip_mm,
    tmax_c      = EXCLUDED.tmax_c,
    ingested_at = now();
"""



def convert_forecast_df_to_rows(df):
    # NaN pandas -> None, sinon Postgres stocke 'NaN' au lieu de NULL
    clean = df.astype(object).where(df.notna(), None)
    return list(
        clean[["commune_code", "forecast_issued_on", "target_date",
               "precip_mm", "tmax_c"]].itertuples(index=False, name=None)
    )



def load_forecast_rows(rows):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(upsert_forecast_query, rows)
        conn.commit()
    return len(rows)


def get_latest_forecast_date():
    """Dernière date d'émission des prévisions présente en base (ou None)."""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT max(forecast_issued_on) FROM weather.forecast_daily")
            return cursor.fetchone()[0]


read_forecast_with_thresholds_query = """
SELECT f.commune_code, f.forecast_issued_on, f.target_date,
       f.precip_mm, f.tmax_c,
       t.rain_p65, t.rain_p80, t.rain_p90,
       t.heat_p65, t.heat_p80, t.heat_p90
FROM weather.forecast_daily f
LEFT JOIN weather.thresholds t
       ON t.commune_code = f.commune_code
      AND t.month = EXTRACT(MONTH FROM f.target_date)::smallint
WHERE f.forecast_issued_on = %s
ORDER BY f.commune_code, f.target_date;
"""

read_forecast_with_extended_thresholds_query = """
SELECT f.commune_code, f.forecast_issued_on, f.target_date,
       f.precip_mm, f.tmax_c,
       t.rain_p65, t.rain_p80, t.rain_p90,
       t.heat_p65, t.heat_p80, t.heat_p90,
       t.rain_3d_p65, t.rain_3d_p80, t.rain_3d_p90,
       t.ann_heat_p80, t.ann_heat_p90, t.ann_heat_p95
FROM weather.forecast_daily f
LEFT JOIN weather.thresholds t
       ON t.commune_code = f.commune_code
      AND t.month = EXTRACT(MONTH FROM f.target_date)::smallint
WHERE f.forecast_issued_on = %s
ORDER BY f.commune_code, f.target_date;
"""


def read_forecast_with_thresholds(issued_on):
    """Prévisions d'une date d'émission, jointes aux seuils (mensuels + 3j/annuels si présents)."""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            db_cols = _get_table_columns(cursor, "weather", "thresholds")
            use_ext = all(col in db_cols for col in COLONNES_THRESHOLDS_EXTENDED_EXTRA)
            query = (
                read_forecast_with_extended_thresholds_query
                if use_ext
                else read_forecast_with_thresholds_query
            )
            cursor.execute(query, (issued_on,))
            columns = [col.name for col in cursor.description]
            data = cursor.fetchall()
    return pd.DataFrame(data, columns=columns)


# ---------------------------------------------------------------------------
# Danger quotidien (weather.risk_daily)
# ---------------------------------------------------------------------------

COLONNES_RISK = (
    "commune_code", "forecast_issued_on", "target_date", "precip_mm", "tmax_c",
    "rain_level", "heat_level", "danger", "dominant",
    "classe_trajet", "score", "niveau", "raison", "data_status",
)

COLONNES_RISK_METEO_EXTRA = (
    "precip_24h", "rain_level_24h",
    "precip_forecast_3d", "rain_level_forecast_3d",
    "rain_danger_score", "rain_status", "rain_quality", "rain_pattern",
    "heat_danger_score", "heat_status",
)

COLONNES_RISK_ETENDUES = (*COLONNES_RISK, *COLONNES_RISK_METEO_EXTRA)

upsert_risk_query = """
INSERT INTO weather.risk_daily
    (commune_code, forecast_issued_on, target_date, precip_mm, tmax_c,
     rain_level, heat_level, danger, dominant,
     classe_trajet, score, niveau, raison, data_status)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (commune_code, forecast_issued_on, target_date) DO UPDATE
SET precip_mm     = EXCLUDED.precip_mm,
    tmax_c        = EXCLUDED.tmax_c,
    rain_level    = EXCLUDED.rain_level,
    heat_level    = EXCLUDED.heat_level,
    danger        = EXCLUDED.danger,
    dominant      = EXCLUDED.dominant,
    classe_trajet = EXCLUDED.classe_trajet,
    score         = EXCLUDED.score,
    niveau        = EXCLUDED.niveau,
    raison        = EXCLUDED.raison,
    data_status   = EXCLUDED.data_status,
    computed_at   = now()
WHERE EXCLUDED.data_status = 'DATA_AVAILABLE'
   OR weather.risk_daily.data_status <> 'DATA_AVAILABLE';
"""

upsert_risk_extended_query = """
INSERT INTO weather.risk_daily
    (commune_code, forecast_issued_on, target_date, precip_mm, tmax_c,
     rain_level, heat_level, danger, dominant,
     classe_trajet, score, niveau, raison, data_status,
     precip_24h, rain_level_24h,
     precip_forecast_3d, rain_level_forecast_3d,
     rain_danger_score, rain_status, rain_quality, rain_pattern,
     heat_danger_score, heat_status)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (commune_code, forecast_issued_on, target_date) DO UPDATE
SET precip_mm              = EXCLUDED.precip_mm,
    tmax_c                 = EXCLUDED.tmax_c,
    rain_level             = EXCLUDED.rain_level,
    heat_level             = EXCLUDED.heat_level,
    danger                 = EXCLUDED.danger,
    dominant               = EXCLUDED.dominant,
    classe_trajet          = EXCLUDED.classe_trajet,
    score                  = EXCLUDED.score,
    niveau                 = EXCLUDED.niveau,
    raison                 = EXCLUDED.raison,
    data_status            = EXCLUDED.data_status,
    precip_24h             = EXCLUDED.precip_24h,
    rain_level_24h         = EXCLUDED.rain_level_24h,
    precip_forecast_3d     = EXCLUDED.precip_forecast_3d,
    rain_level_forecast_3d = EXCLUDED.rain_level_forecast_3d,
    rain_danger_score      = EXCLUDED.rain_danger_score,
    rain_status            = EXCLUDED.rain_status,
    rain_quality           = EXCLUDED.rain_quality,
    rain_pattern           = EXCLUDED.rain_pattern,
    heat_danger_score      = EXCLUDED.heat_danger_score,
    heat_status            = EXCLUDED.heat_status,
    computed_at            = now()
WHERE EXCLUDED.data_status = 'DATA_AVAILABLE'
   OR weather.risk_daily.data_status <> 'DATA_AVAILABLE';
"""

upsert_risk_reset_global_query = upsert_risk_query.replace(
    "    computed_at   = now()",
    "    score_global  = NULL,\n    niveau_global = NULL,\n    computed_at   = now()",
)

upsert_risk_extended_reset_global_query = upsert_risk_extended_query.replace(
    "    computed_at            = now()",
    "    score_global           = NULL,\n    niveau_global          = NULL,\n    computed_at            = now()",
)


def _infer_legacy_status(df: pd.DataFrame) -> pd.Series:
    has_danger = df["danger"].notna() if "danger" in df.columns else pd.Series(False, index=df.index)
    return has_danger.map(lambda ok: "DATA_AVAILABLE" if bool(ok) else "DATA_UNAVAILABLE")


def convert_risk_df_to_rows(df):
    # NaN / pd.NA -> None, et types numpy -> types Python (psycopg)
    # Les colonnes absentes du DataFrame (anciens tests) sont remplies proprement
    # tout en inferant `data_status` si absent.
    complet = df.copy()
    if "data_status" not in complet.columns:
        complet["data_status"] = _infer_legacy_status(complet)
    for colonne in COLONNES_RISK:
        if colonne not in complet.columns:
            complet[colonne] = None
    clean = complet.astype(object).where(complet.notna(), None)
    return list(clean[list(COLONNES_RISK)].itertuples(index=False, name=None))


def convert_risk_df_to_extended_rows(df):
    """Prépare les tuples 24 colonnes (14 historiques Hakima + 10 météo séparées)."""
    complet = df.copy()
    if "data_status" not in complet.columns:
        complet["data_status"] = _infer_legacy_status(complet)
    for colonne in COLONNES_RISK_ETENDUES:
        if colonne not in complet.columns:
            complet[colonne] = None
    clean = complet.astype(object).where(complet.notna(), None)
    return list(clean[list(COLONNES_RISK_ETENDUES)].itertuples(index=False, name=None))


def _normalize_risk_row(row: tuple) -> tuple:
    if len(row) == len(COLONNES_RISK_ETENDUES):
        return row
    if len(row) == len(COLONNES_RISK):
        return row
    if len(row) == 13:
        inferred = "DATA_AVAILABLE" if row[7] is not None else "DATA_UNAVAILABLE"
        return (*row, inferred)
    if len(row) == 9:
        inferred = "DATA_AVAILABLE" if row[7] is not None else "DATA_UNAVAILABLE"
        return (*row, None, None, None, None, inferred)
    raise ValueError(
        f"Ligne weather.risk_daily invalide : {len(row)} colonnes au lieu de "
        f"{len(COLONNES_RISK)} ou {len(COLONNES_RISK_ETENDUES)}"
    )


def load_risk_rows(rows):
    normalized = [_normalize_risk_row(tuple(row)) for row in rows]
    has_ext_rows = bool(normalized) and all(
        len(row) == len(COLONNES_RISK_ETENDUES) for row in normalized
    )
    with get_connection() as conn:
        with conn.cursor() as cursor:
            db_cols = _get_table_columns(cursor, "weather", "risk_daily") if normalized else set()
            use_ext = has_ext_rows and all(col in db_cols for col in COLONNES_RISK_METEO_EXTRA)
            has_v3_cols = {"score_global", "niveau_global"}.issubset(db_cols)
            if use_ext:
                query = upsert_risk_extended_reset_global_query if has_v3_cols else upsert_risk_extended_query
                cursor.executemany(query, normalized)
            else:
                legacy_rows = [row[: len(COLONNES_RISK)] for row in normalized]
                query = upsert_risk_reset_global_query if has_v3_cols else upsert_risk_query
                cursor.executemany(query, legacy_rows)
        conn.commit()
    return len(normalized)


read_risk_daily_legacy_query = """
SELECT commune_code, forecast_issued_on, target_date,
       precip_mm, tmax_c, rain_level, heat_level, danger, dominant,
       classe_trajet, score, niveau, raison, data_status, computed_at
FROM weather.risk_daily
WHERE forecast_issued_on = %s
ORDER BY target_date, commune_code;
"""

read_risk_daily_extended_query = """
SELECT commune_code, forecast_issued_on, target_date,
       precip_mm, tmax_c, rain_level, heat_level, danger, dominant,
       classe_trajet, score, niveau, raison, data_status,
       precip_24h, rain_level_24h,
       precip_forecast_3d, rain_level_forecast_3d,
       rain_danger_score, rain_status, rain_quality, rain_pattern,
       heat_danger_score, heat_status,
       computed_at
FROM weather.risk_daily
WHERE forecast_issued_on = %s
ORDER BY target_date, commune_code;
"""


def read_risk_daily(issued_on=None):
    """Lit les resultats de risque quotidien (colonnes etendues si la table est migree)."""
    target_issued = issued_on or get_latest_forecast_date()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            db_cols = _get_table_columns(cursor, "weather", "risk_daily")
            use_ext = all(col in db_cols for col in COLONNES_RISK_METEO_EXTRA)
            cols_default = [*(COLONNES_RISK_ETENDUES if use_ext else COLONNES_RISK), "computed_at"]
            if target_issued is None:
                return pd.DataFrame(columns=cols_default)
            query = read_risk_daily_extended_query if use_ext else read_risk_daily_legacy_query
            cursor.execute(query, (target_issued,))
            columns = [col.name for col in cursor.description]
            data = cursor.fetchall()
    return pd.DataFrame(data, columns=columns)
