"""Tests unitaires du pipeline quotidien `run_risk_daily.py` et contrat SQL (Phase 3 & 4)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import psycopg
import pytest

from scripts import run_risk_daily
from src.tta_risk.db import database
from src.tta_risk.scoring.danger import DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _make_forecast_with_thresholds_df(
    commune_codes: list[str],
    *,
    rain_thresholds_null: bool = False,
    target_dates: list[date] | None = None,
):
    issued = date(2026, 11, 30)
    dates_list = target_dates if target_dates is not None else [issued + timedelta(days=i) for i in range(3)]
    rows = []
    for code in commune_codes:
        for d in dates_list:
            rows.append(
                {
                    "commune_code": code,
                    "forecast_issued_on": issued,
                    "target_date": d,
                    "precip_mm": 0.0,
                    "tmax_c": 22.0,
                    "rain_p65": None if rain_thresholds_null else 5.0,
                    "rain_p80": None if rain_thresholds_null else 10.0,
                    "rain_p90": None if rain_thresholds_null else 20.0,
                    "heat_p65": 28.0,
                    "heat_p80": 32.0,
                    "heat_p90": 36.0,
                }
            )
    return pd.DataFrame(rows)


def test_run_risk_daily_materializes_missing_communes_as_unavailable():
    temps_df = pd.DataFrame(
        [
            {"commune_code": "MA-01-051-0101", "temps_min": 3.1},
            {"commune_code": "MA-01-151-0323", "temps_min": 120.2},
        ]
    )
    # Seule la premiere commune a une prevision sur les 3 jours ; la seconde est absente
    forecast_df = _make_forecast_with_thresholds_df(["MA-01-051-0101"])

    captured_rows = []

    def fake_load_risk(rows):
        captured_rows.extend(rows)
        return len(rows)

    with (
        patch.object(run_risk_daily, "get_latest_forecast_date", return_value=date(2026, 11, 30)),
        patch.object(run_risk_daily, "read_forecast_with_thresholds", return_value=forecast_df),
        patch.object(run_risk_daily, "charger_temps", return_value=temps_df),
        patch.object(run_risk_daily, "load_risk_rows", side_effect=fake_load_risk),
    ):
        written = run_risk_daily.run()

    assert written == 6
    by_pair = {(row[0], row[2]): row for row in captured_rows}

    ok_row = by_pair[("MA-01-051-0101", date(2026, 12, 1))]
    assert ok_row[7] == 0       # danger nul valide
    assert ok_row[10] == 0      # score = 0
    assert ok_row[11] == "vert"
    assert ok_row[13] == DATA_AVAILABLE

    missing_row = by_pair[("MA-01-151-0323", date(2026, 12, 1))]
    assert missing_row[7] is None   # danger jamais mis a 0
    assert missing_row[10] is None  # score jamais mis a 0
    assert missing_row[11] is None  # jamais 'vert'
    assert missing_row[12] is None
    assert missing_row[13] == DATA_UNAVAILABLE


def test_run_risk_daily_detects_completely_missing_forecast_date(capsys):
    temps_df = pd.DataFrame(
        [
            {"commune_code": "MA-01-051-0101", "temps_min": 3.1},
            {"commune_code": "MA-01-151-0323", "temps_min": 120.2},
        ]
    )
    # J+2 (2026-12-02) est completement absent pour toutes les communes
    partial_dates_df = _make_forecast_with_thresholds_df(
        ["MA-01-051-0101", "MA-01-151-0323"],
        target_dates=[date(2026, 11, 30), date(2026, 12, 1)],
    )

    captured_rows = []
    with (
        patch.object(run_risk_daily, "get_latest_forecast_date", return_value=date(2026, 11, 30)),
        patch.object(run_risk_daily, "read_forecast_with_thresholds", return_value=partial_dates_df),
        patch.object(run_risk_daily, "charger_temps", return_value=temps_df),
        patch.object(run_risk_daily, "load_risk_rows", side_effect=lambda r: captured_rows.extend(r) or len(r)),
    ):
        written = run_risk_daily.run()

    out = capsys.readouterr().out
    assert "date(s) de prevision completement absente(s)" in out
    assert "2026-12-02" in out
    assert "PARTIAL" in out
    assert written == 6

    j2_rows = [row for row in captured_rows if row[2] == date(2026, 12, 2)]
    assert len(j2_rows) == 2
    for row in j2_rows:
        assert row[7] is None
        assert row[10] is None
        assert row[11] is None
        assert row[12] is None
        assert row[13] == DATA_UNAVAILABLE


def test_run_risk_daily_handles_partial_and_postgres_errors():
    temps_df = pd.DataFrame(
        [
            {"commune_code": "MA-01-051-0101", "temps_min": 3.1},
            {"commune_code": "MA-01-151-0323", "temps_min": 120.2},
        ]
    )
    mixed_df = _make_forecast_with_thresholds_df(["MA-01-051-0101", "MA-01-151-0323"], rain_thresholds_null=False)
    mixed_df.loc[mixed_df["commune_code"] == "MA-01-151-0323", ["rain_p65", "rain_p80", "rain_p90"]] = float("nan")

    captured_rows = []
    with (
        patch.object(run_risk_daily, "get_latest_forecast_date", return_value=date(2026, 11, 30)),
        patch.object(run_risk_daily, "read_forecast_with_thresholds", return_value=mixed_df),
        patch.object(run_risk_daily, "charger_temps", return_value=temps_df),
        patch.object(run_risk_daily, "load_risk_rows", side_effect=lambda r: captured_rows.extend(r) or len(r)),
    ):
        written = run_risk_daily.run()

    assert written == 6
    by_pair = {(row[0], row[2]): row for row in captured_rows}
    assert by_pair[("MA-01-051-0101", date(2026, 12, 1))][13] == DATA_AVAILABLE
    assert by_pair[("MA-01-151-0323", date(2026, 12, 1))][13] == DATA_INSUFFICIENT
    assert by_pair[("MA-01-151-0323", date(2026, 12, 1))][10] is None

    # Erreur PostgreSQL explicitement remontee
    with (
        patch.object(run_risk_daily, "get_latest_forecast_date", side_effect=psycopg.OperationalError("db down")),
        pytest.raises(RuntimeError, match="Erreur PostgreSQL"),
    ):
        run_risk_daily.run()


def test_load_risk_rows_upsert_protects_available_rows_and_accepts_legacy_tuples():
    fake_cursor = MagicMock()
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    legacy_9_tuple = ("TEST_RISK", "2000-01-01", "2000-01-02", 1.0, 20.0, 0, 0, 0, "none")
    with patch.object(database, "get_connection", return_value=fake_conn):
        count = database.load_risk_rows([legacy_9_tuple])

    assert count == 1
    sql_used, rows_sent = fake_cursor.executemany.call_args[0]
    assert "WHERE EXCLUDED.data_status = 'DATA_AVAILABLE'" in sql_used
    assert "OR weather.risk_daily.data_status <> 'DATA_AVAILABLE'" in sql_used
    assert len(rows_sent[0]) == len(database.COLONNES_RISK)
    assert rows_sent[0][13] == DATA_AVAILABLE
    fake_conn.commit.assert_called_once()


def test_sql_init_and_migration_preserve_data_and_support_unavailable_status():
    init_sql = (ROOT / "sql" / "init.sql").read_text(encoding="utf-8")
    mig_sql = (ROOT / "sql" / "migrate_risk_status.sql").read_text(encoding="utf-8")

    assert "data_status" in init_sql
    assert "DATA_UNAVAILABLE" in init_sql
    assert "DATA_INSUFFICIENT" in init_sql
    assert "risk_daily_status_consistency" in init_sql

    assert "DROP TABLE" not in mig_sql.upper()
    assert "TRUNCATE" not in mig_sql.upper()
    assert "DELETE FROM" not in mig_sql.upper()
    assert "ALTER COLUMN danger DROP NOT NULL" in mig_sql
    assert "ADD COLUMN IF NOT EXISTS data_status" in mig_sql
