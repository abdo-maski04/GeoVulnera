"""Tests d'intégration PostgreSQL pour la validation Phase C sur base de TEST isolée uniquement.

Ces tests sont STRICTEMENT bloqués sur la base de production (`tta_risk`) :
ils ne s'exécutent que si `TTA_TEST_POSTGRES_DB` pointe vers une base de test
dédiée (différente de `tta_risk`) et que `TTA_TEST_POSTGRES_PORT` / `POSTGRES_PORT`
est configuré.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest

from scripts import run_risk_daily
from src.tta_risk.db import database
from src.tta_risk.scoring.danger import DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE
from src.tta_risk.weather.thresholds import compute_thresholds

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_SQL = ROOT / "sql" / "migrate_weather_metrics.sql"


def _get_isolated_test_conn() -> psycopg.Connection:
    test_db = os.getenv("TTA_TEST_POSTGRES_DB", "").strip()
    if not test_db or test_db == "tta_risk":
        pytest.skip(
            "Aucune base PostgreSQL de test isolée configurée "
            "(definir TTA_TEST_POSTGRES_DB != 'tta_risk')."
        )
    return psycopg.connect(
        host=os.getenv("TTA_TEST_POSTGRES_HOST", os.getenv("POSTGRES_HOST", "localhost")),
        port=int(os.getenv("TTA_TEST_POSTGRES_PORT", os.getenv("POSTGRES_PORT", "5433"))),
        dbname=test_db,
        user=os.getenv("TTA_TEST_POSTGRES_USER", os.getenv("POSTGRES_USER", "user")),
        password=os.getenv("TTA_TEST_POSTGRES_PASSWORD", os.getenv("POSTGRES_PASSWORD", "")),
        connect_timeout=10,
    )


def _strip_psql_metacommands(sql_text: str) -> str:
    return "\n".join(
        line for line in sql_text.splitlines() if not line.lstrip().startswith("\\")
    )


@pytest.fixture(scope="module")
def test_conn():
    conn = _get_isolated_test_conn()
    try:
        yield conn
    finally:
        conn.close()


def test_migration_is_idempotent_and_adds_expected_columns_and_checks(test_conn):
    sql_body = _strip_psql_metacommands(MIGRATION_SQL.read_text(encoding="utf-8"))

    # Exécution double pour valider l'idempotence sans erreur ni perte
    with test_conn.cursor() as cur:
        cur.execute(sql_body)
        cur.execute(sql_body)
    test_conn.commit()

    with test_conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'weather' AND table_name = 'thresholds'
            """
        )
        thr_cols = {r[0] for r in cur.fetchall()}

        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'weather' AND table_name = 'risk_daily'
            """
        )
        risk_cols = {r[0] for r in cur.fetchall()}

        cur.execute(
            """
            SELECT conname
            FROM pg_constraint c
            JOIN pg_class t ON c.conrelid = t.oid
            JOIN pg_namespace n ON t.relnamespace = n.oid
            WHERE n.nspname = 'weather' AND t.relname = 'risk_daily' AND c.contype = 'c'
            """
        )
        checks = {r[0] for r in cur.fetchall()}

    assert set(database.COLONNES_THRESHOLDS_EXTENDED).issubset(thr_cols)
    assert set(database.COLONNES_RISK_ETENDUES).issubset(risk_cols)
    for expected_chk in (
        "risk_daily_status_consistency",
        "risk_daily_rain_level_24h_check",
        "risk_daily_rain_level_forecast_3d_check",
        "risk_daily_rain_danger_score_check",
        "risk_daily_rain_status_check",
        "risk_daily_rain_quality_check",
        "risk_daily_rain_pattern_check",
        "risk_daily_heat_danger_score_check",
        "risk_daily_heat_status_check",
    ):
        assert expected_chk in checks


def test_replace_thresholds_persists_3d_and_annual_thresholds_for_146_communes(test_conn):
    with patch.object(database, "get_connection", side_effect=_get_isolated_test_conn):
        weather_df = database.read_weather_daily()
        if weather_df.empty:
            pytest.skip("weather.weather_daily vide dans la base de test.")

        thr = compute_thresholds(weather_df)
        written = database.replace_thresholds(thr)
        assert written == 146 * 12

    with test_conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*),
                   COUNT(DISTINCT commune_code),
                   COUNT(*) FILTER (WHERE rain_3d_p65 IS NULL OR rain_3d_p80 IS NULL OR rain_3d_p90 IS NULL),
                   COUNT(*) FILTER (WHERE ann_heat_p80 IS NULL OR ann_heat_p90 IS NULL OR ann_heat_p95 IS NULL),
                   COUNT(*) FILTER (WHERE rain_p90 IS NOT NULL)
            FROM weather.thresholds
            """
        )
        total, communes, miss_3d, miss_ann, non_null_legacy = cur.fetchone()

    assert total == 146 * 12
    assert communes == 146
    assert miss_3d == 0
    assert miss_ann == 0
    assert non_null_legacy > 0


def test_extended_upsert_protection_and_read_roundtrip(test_conn):
    issued = date(2099, 12, 3)
    target = date(2099, 12, 3)
    code = "TEST_MIG_01"

    row_available = (
        code, issued, target, 15.0, 20.0,
        2, 0, 2, "rain", 3, 6, "rouge", "pluie", DATA_AVAILABLE,
        15.0, 2, 22.0, 1, 2, DATA_AVAILABLE, "COMPLETE", "pic_intense_24h",
        0, DATA_AVAILABLE,
    )
    row_degraded = (
        code, issued, target, None, 21.0,
        None, 0, None, None, 3, None, None, None, DATA_UNAVAILABLE,
        None, None, None, None, None, DATA_UNAVAILABLE, "UNAVAILABLE", "donnees_insuffisantes",
        1, DATA_AVAILABLE,
    )
    target_summer = date(2099, 7, 25)
    row_summer_1 = (
        code, issued, target_summer, 0.0, 35.0,
        None, 2, None, None, 3, None, None, None, DATA_INSUFFICIENT,
        0.0, None, None, None, None, DATA_INSUFFICIENT, "UNAVAILABLE", "donnees_insuffisantes",
        2, DATA_AVAILABLE,
    )
    row_summer_2 = (
        code, issued, target_summer, 0.0, 41.0,
        None, 3, None, None, 3, None, None, None, DATA_INSUFFICIENT,
        0.0, None, None, None, None, DATA_INSUFFICIENT, "UNAVAILABLE", "donnees_insuffisantes",
        3, DATA_AVAILABLE,
    )

    try:
        with patch.object(database, "get_connection", side_effect=_get_isolated_test_conn):
            assert database.load_risk_rows([row_available]) == 1
            # L'exécution dégradée ne doit pas écraser les valeurs valides existantes
            assert database.load_risk_rows([row_degraded]) == 1
            # Mise à jour légitime d'une ligne DATA_INSUFFICIENT (chaleur mise à jour à 3)
            assert database.load_risk_rows([row_summer_1]) == 1
            assert database.load_risk_rows([row_summer_2]) == 1
            df_read = database.read_risk_daily(issued)

        rec = df_read[(df_read["commune_code"] == code) & (df_read["target_date"] == target)].iloc[0]
        assert rec["data_status"] == DATA_AVAILABLE
        assert int(rec["danger"]) == 2
        assert int(rec["score"]) == 6
        assert rec["niveau"] == "rouge"
        assert int(rec["rain_danger_score"]) == 2
        assert int(rec["heat_danger_score"]) == 0
        assert rec["rain_quality"] == "COMPLETE"

        rec_sum = df_read[(df_read["commune_code"] == code) & (df_read["target_date"] == target_summer)].iloc[0]
        assert rec_sum["data_status"] == DATA_INSUFFICIENT
        assert int(rec_sum["heat_danger_score"]) == 3
        assert rec_sum["heat_status"] == DATA_AVAILABLE
    finally:
        with test_conn.cursor() as cur:
            cur.execute("DELETE FROM weather.risk_daily WHERE commune_code = %s", (code,))
        test_conn.commit()


def test_full_pipeline_forecast_to_read_risk_daily_on_migrated_test_db(test_conn):
    issued = date(2099, 11, 30)
    with patch.object(database, "get_connection", side_effect=_get_isolated_test_conn):
        temps = run_risk_daily.charger_temps()
        codes = temps["commune_code"].tolist()
        assert len(codes) == 146

        fc_rows = []
        for idx, code in enumerate(codes):
            for offset in range(3):
                fc_rows.append(
                    (
                        code,
                        issued,
                        issued + timedelta(days=offset),
                        10.0 if idx == 0 else 0.0,
                        20.0,
                    )
                )
        try:
            database.load_forecast_rows(fc_rows)
            fc_joined = database.read_forecast_with_thresholds(issued)
            assert "rain_3d_p65" in fc_joined.columns
            assert "ann_heat_p80" in fc_joined.columns

            n_written = run_risk_daily.run(issued_on=issued)
            assert n_written == 146 * 3

            df_risk = database.read_risk_daily(issued)
            assert len(df_risk) == 146 * 3
            assert set(database.COLONNES_RISK_METEO_EXTRA).issubset(df_risk.columns)
            j0 = df_risk[df_risk["target_date"] == issued]
            assert (j0["rain_quality"] == "COMPLETE").all()
            assert j0["precip_forecast_3d"].notna().all()
        finally:
            with test_conn.cursor() as cur:
                cur.execute("DELETE FROM weather.risk_daily WHERE forecast_issued_on = %s", (issued,))
                cur.execute("DELETE FROM weather.forecast_daily WHERE forecast_issued_on = %s", (issued,))
            test_conn.commit()
