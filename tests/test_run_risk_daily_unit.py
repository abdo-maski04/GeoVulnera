"""Tests unitaires du pipeline quotidien `run_risk_daily.py` et contrat SQL (Phase 3 & 4)."""

from __future__ import annotations

import sqlite3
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


def test_weather_metrics_migration_is_additive_idempotent_and_has_no_7d():
    init_sql = (ROOT / "sql" / "init.sql").read_text(encoding="utf-8")
    mig_sql = (ROOT / "sql" / "migrate_weather_metrics.sql").read_text(encoding="utf-8")

    for forbidden in ("precip_7d", "rain_7d", "rain_source_7d", "past_days"):
        assert forbidden not in init_sql
        assert forbidden not in mig_sql

    for expected_col in (
        "rain_3d_p65",
        "ann_heat_p80",
        "precip_forecast_3d",
        "rain_level_forecast_3d",
        "rain_danger_score",
        "rain_quality",
        "heat_danger_score",
    ):
        assert expected_col in init_sql
        assert expected_col in mig_sql

    assert "DROP COLUMN" not in mig_sql.upper()
    assert "DROP TABLE" not in mig_sql.upper()
    assert "TRUNCATE" not in mig_sql.upper()
    assert "DELETE FROM" not in mig_sql.upper()


def test_run_risk_daily_computes_3d_forecast_and_extended_columns_without_7d():
    temps_df = pd.DataFrame(
        [
            {"commune_code": "MA-01-051-0101", "temps_min": 5.0},
            {"commune_code": "MA-01-151-0323", "temps_min": 50.0},
        ]
    )
    forecast_df = _make_forecast_with_thresholds_df(["MA-01-051-0101", "MA-01-151-0323"])
    forecast_df["rain_3d_p65"] = 12.0
    forecast_df["rain_3d_p80"] = 20.0
    forecast_df["rain_3d_p90"] = 30.0
    forecast_df["ann_heat_p80"] = 28.0
    forecast_df["ann_heat_p90"] = 31.0
    forecast_df["ann_heat_p95"] = 33.0
    # Pluie modérée répétée J=8, J+1=12, J+2=6 => cumul 3j = 26 mm (>= 20 => niveau 2) pour commune 1
    mask_c1 = forecast_df["commune_code"] == "MA-01-051-0101"
    forecast_df.loc[mask_c1, "precip_mm"] = [8.0, 12.0, 6.0]

    captured_rows = []
    with (
        patch.object(run_risk_daily, "get_latest_forecast_date", return_value=date(2026, 11, 30)),
        patch.object(run_risk_daily, "read_forecast_with_thresholds", return_value=forecast_df),
        patch.object(run_risk_daily, "charger_temps", return_value=temps_df),
        patch.object(run_risk_daily, "load_risk_rows", side_effect=lambda r: captured_rows.extend(r) or len(r)),
    ):
        written = run_risk_daily.run()

    assert written == 6
    assert len(captured_rows[0]) == len(database.COLONNES_RISK_ETENDUES)
    by_pair = {(row[0], row[2]): dict(zip(database.COLONNES_RISK_ETENDUES, row)) for row in captured_rows}

    j0 = by_pair[("MA-01-051-0101", date(2026, 11, 30))]
    assert j0["precip_24h"] == pytest.approx(8.0)
    assert j0["rain_level_24h"] == 1
    assert j0["precip_forecast_3d"] == pytest.approx(26.0)
    assert j0["rain_level_forecast_3d"] == 2
    assert j0["rain_danger_score"] == 2
    assert j0["rain_quality"] == "COMPLETE"
    assert j0["heat_danger_score"] == 0

    j1 = by_pair[("MA-01-051-0101", date(2026, 12, 1))]
    assert j1["precip_forecast_3d"] is None
    assert j1["rain_level_forecast_3d"] is None
    assert j1["rain_danger_score"] == 2  # 12 mm >= P80 (24h seul disponible)
    assert j1["rain_quality"] == "PARTIAL"


def _sqlite_upsert_from_pg_query() -> str:
    """Adapte `database.upsert_risk_extended_query` à SQLite `:memory:` en conservant la clause WHERE exacte."""
    return (
        database.upsert_risk_extended_query.replace("weather.risk_daily", "risk_daily")
        .replace("%s", "?")
        .replace("now()", "CURRENT_TIMESTAMP")
    )


def _create_sqlite_risk_daily(conn: sqlite3.Connection) -> None:
    cols_ddl = ", ".join(
        f"{c} TEXT"
        if c in ("commune_code", "forecast_issued_on", "target_date", "dominant", "niveau", "raison", "data_status", "rain_status", "rain_quality", "rain_pattern", "heat_status")
        else (f"{c} REAL" if c in ("precip_mm", "tmax_c", "precip_24h", "precip_forecast_3d") else f"{c} INTEGER")
        for c in database.COLONNES_RISK_ETENDUES
    )
    conn.execute(
        f"CREATE TABLE risk_daily ({cols_ddl}, computed_at TEXT, "
        "PRIMARY KEY (commune_code, forecast_issued_on, target_date))"
    )


def test_upsert_risk_extended_preserves_available_row_on_partial_degradation():
    # 1. Vérifie que load_risk_rows sélectionne upsert_risk_extended_query et la clause WHERE stricte
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = [(c,) for c in database.COLONNES_RISK_ETENDUES]
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    row_available = (
        "MA-01-051-0101", "2026-12-03", "2026-12-03", 15.0, 20.0,
        2, 0, 2, "rain", 3, 6, "rouge", "pluie", DATA_AVAILABLE,
        15.0, 2, 22.0, 1, 2, DATA_AVAILABLE, "COMPLETE", "pic_intense_24h",
        0, DATA_AVAILABLE,
    )
    with patch.object(database, "get_connection", return_value=fake_conn):
        count = database.load_risk_rows([row_available])

    assert count == 1
    sql_used, rows_sent = fake_cursor.executemany.call_args[0]
    assert sql_used == database.upsert_risk_extended_query
    assert len(rows_sent[0]) == len(database.COLONNES_RISK_ETENDUES)
    assert "WHERE EXCLUDED.data_status = 'DATA_AVAILABLE'" in sql_used
    assert "OR weather.risk_daily.data_status <> 'DATA_AVAILABLE'" in sql_used
    assert "OR EXCLUDED.rain_status = 'DATA_AVAILABLE'" not in sql_used
    assert "OR EXCLUDED.heat_status = 'DATA_AVAILABLE'" not in sql_used

    # 2. Exécute la requête SQL réelle en SQLite mémoire : une exécution dégradée
    #    (pluie indisponible, chaleur disponible) ne doit jamais écraser une ligne DATA_AVAILABLE
    row_degraded_partial = (
        "MA-01-051-0101", "2026-12-03", "2026-12-03", None, 21.0,
        None, 0, None, None, 3, None, None, None, DATA_UNAVAILABLE,
        None, None, None, None, None, DATA_UNAVAILABLE, "UNAVAILABLE", "donnees_insuffisantes",
        1, DATA_AVAILABLE,
    )
    sql_sqlite = _sqlite_upsert_from_pg_query()
    with sqlite3.connect(":memory:") as sconn:
        _create_sqlite_risk_daily(sconn)
        sconn.execute(sql_sqlite, row_available)
        sconn.execute(sql_sqlite, row_degraded_partial)
        stored = dict(
            zip(
                database.COLONNES_RISK_ETENDUES,
                sconn.execute(f"SELECT {', '.join(database.COLONNES_RISK_ETENDUES)} FROM risk_daily").fetchone(),
            )
        )

    assert stored["data_status"] == DATA_AVAILABLE
    assert stored["danger"] == 2
    assert stored["score"] == 6
    assert stored["niveau"] == "rouge"
    assert stored["raison"] == "pluie"
    assert stored["rain_danger_score"] == 2
    assert stored["heat_danger_score"] == 0


def test_upsert_risk_extended_allows_legitimate_weather_updates():
    sql_sqlite = _sqlite_upsert_from_pg_query()
    with sqlite3.connect(":memory:") as sconn:
        _create_sqlite_risk_daily(sconn)

        # Cas 1 : ligne existante DATA_INSUFFICIENT (été sans seuils pluie) mise à jour
        #         légitimement par une nouvelle exécution avec chaleur disponible à jour
        row_summer_init = (
            "MA-01-051-0101", "2026-07-25", "2026-07-25", 0.0, 35.0,
            None, 2, None, None, 2, None, None, None, DATA_INSUFFICIENT,
            0.0, None, None, None, None, DATA_INSUFFICIENT, "UNAVAILABLE", "donnees_insuffisantes",
            2, DATA_AVAILABLE,
        )
        row_summer_updated = (
            "MA-01-051-0101", "2026-07-25", "2026-07-25", 0.0, 41.0,
            None, 3, None, None, 2, None, None, None, DATA_INSUFFICIENT,
            0.0, None, None, None, None, DATA_INSUFFICIENT, "UNAVAILABLE", "donnees_insuffisantes",
            3, DATA_AVAILABLE,
        )
        sconn.execute(sql_sqlite, row_summer_init)
        sconn.execute(sql_sqlite, row_summer_updated)
        stored_summer = dict(
            zip(
                database.COLONNES_RISK_ETENDUES,
                sconn.execute(
                    f"SELECT {', '.join(database.COLONNES_RISK_ETENDUES)} FROM risk_daily "
                    "WHERE target_date = '2026-07-25'"
                ).fetchone(),
            )
        )
        assert stored_summer["tmax_c"] == pytest.approx(41.0)
        assert stored_summer["heat_danger_score"] == 3
        assert stored_summer["heat_status"] == DATA_AVAILABLE

        # Cas 2 : ligne existante DATA_AVAILABLE mise à jour légitimement par une nouvelle
        #         prévision complète DATA_AVAILABLE (cumul 3j et danger pluie augmentés)
        row_avail_1 = (
            "MA-01-051-0101", "2026-12-03", "2026-12-03", 8.0, 18.0,
            1, 0, 1, "rain", 2, 2, "jaune", "pluie", DATA_AVAILABLE,
            8.0, 1, 14.0, 0, 1, DATA_AVAILABLE, "COMPLETE", "pic_intense_24h",
            0, DATA_AVAILABLE,
        )
        row_avail_2 = (
            "MA-01-051-0101", "2026-12-03", "2026-12-03", 8.0, 18.0,
            1, 0, 1, "rain", 2, 2, "jaune", "pluie", DATA_AVAILABLE,
            8.0, 1, 36.0, 3, 3, DATA_AVAILABLE, "COMPLETE", "accumulation_previsionnelle_3j",
            0, DATA_AVAILABLE,
        )
        sconn.execute(sql_sqlite, row_avail_1)
        sconn.execute(sql_sqlite, row_avail_2)
        stored_avail = dict(
            zip(
                database.COLONNES_RISK_ETENDUES,
                sconn.execute(
                    f"SELECT {', '.join(database.COLONNES_RISK_ETENDUES)} FROM risk_daily "
                    "WHERE target_date = '2026-12-03'"
                ).fetchone(),
            )
        )
        assert stored_avail["precip_forecast_3d"] == pytest.approx(36.0)
        assert stored_avail["rain_level_forecast_3d"] == 3
        assert stored_avail["rain_danger_score"] == 3
        assert stored_avail["rain_pattern"] == "accumulation_previsionnelle_3j"


def test_read_risk_daily_adapts_to_legacy_and_extended_schemas():
    fake_cursor = MagicMock()
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    # Cas 1 : schéma non migré -> requête legacy
    fake_cursor.fetchall.side_effect = [
        [(c,) for c in database.COLONNES_RISK],
        [],
    ]
    fake_cursor.description = [type("Col", (), {"name": c})() for c in [*database.COLONNES_RISK, "computed_at"]]
    with patch.object(database, "get_connection", return_value=fake_conn):
        df_legacy = database.read_risk_daily(date(2026, 12, 3))
    assert list(df_legacy.columns) == [*database.COLONNES_RISK, "computed_at"]
    assert fake_cursor.execute.call_args_list[-1][0][0] == database.read_risk_daily_legacy_query

    # Cas 2 : schéma migré -> requête étendue avec les 10 nouvelles colonnes météo
    fake_cursor.execute.reset_mock()
    fake_cursor.fetchall.side_effect = [
        [(c,) for c in database.COLONNES_RISK_ETENDUES],
        [],
    ]
    fake_cursor.description = [
        type("Col", (), {"name": c})() for c in [*database.COLONNES_RISK_ETENDUES, "computed_at"]
    ]
    with patch.object(database, "get_connection", return_value=fake_conn):
        df_ext = database.read_risk_daily(date(2026, 12, 3))
    assert list(df_ext.columns) == [*database.COLONNES_RISK_ETENDUES, "computed_at"]
    assert fake_cursor.execute.call_args_list[-1][0][0] == database.read_risk_daily_extended_query


def test_upsert_risk_extended_resets_stale_v3_columns_when_migrated():
    # 1. Avec score_global & niveau_global en base, load_risk_rows utilise la variante reset
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = [
        (c,) for c in (*database.COLONNES_RISK_ETENDUES, "score_global", "niveau_global")
    ]
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    row_available = (
        "MA-01-051-0101", "2026-12-03", "2026-12-03", 15.0, 20.0,
        2, 0, 2, "rain", 3, 6, "rouge", "pluie", DATA_AVAILABLE,
        15.0, 2, 22.0, 1, 2, DATA_AVAILABLE, "COMPLETE", "pic_intense_24h",
        0, DATA_AVAILABLE,
    )
    with patch.object(database, "get_connection", return_value=fake_conn):
        database.load_risk_rows([row_available])

    sql_used = fake_cursor.executemany.call_args[0][0]
    assert sql_used == database.upsert_risk_extended_reset_global_query
    assert "score_global           = NULL" in sql_used
    assert "niveau_global          = NULL" in sql_used

    # 2. Vérification en SQLite mémoire :
    #    - une mise à jour DATA_AVAILABLE réinitialise score_global / niveau_global devenus obsolètes
    #    - une exécution dégradée ne touche ni les métriques ni score_global / niveau_global existants
    sql_sqlite = (
        database.upsert_risk_extended_reset_global_query.replace("weather.risk_daily", "risk_daily")
        .replace("%s", "?")
        .replace("now()", "CURRENT_TIMESTAMP")
    )
    with sqlite3.connect(":memory:") as sconn:
        _create_sqlite_risk_daily(sconn)
        sconn.execute("ALTER TABLE risk_daily ADD COLUMN score_global REAL")
        sconn.execute("ALTER TABLE risk_daily ADD COLUMN niveau_global TEXT")

        sconn.execute(sql_sqlite, row_available)
        sconn.execute(
            "UPDATE risk_daily SET score_global = 88.5, niveau_global = 'rouge' "
            "WHERE commune_code = 'MA-01-051-0101'"
        )

        # Exécution dégradée -> rien n'est écrasé, score_global reste intact
        row_degraded = (
            "MA-01-051-0101", "2026-12-03", "2026-12-03", None, 20.0,
            None, 0, None, None, 3, None, None, None, DATA_UNAVAILABLE,
            None, None, None, None, None, DATA_UNAVAILABLE, "UNAVAILABLE", "donnees_insuffisantes",
            0, DATA_AVAILABLE,
        )
        sconn.execute(sql_sqlite, row_degraded)
        sc_after_deg, niv_after_deg = sconn.execute(
            "SELECT score_global, niveau_global FROM risk_daily WHERE commune_code = 'MA-01-051-0101'"
        ).fetchone()
        assert sc_after_deg == pytest.approx(88.5)
        assert niv_after_deg == "rouge"

        # Nouvelle prévision valide -> score_global et niveau_global sont remis à NULL
        row_new_avail = (
            "MA-01-051-0101", "2026-12-03", "2026-12-03", 0.0, 18.0,
            0, 0, 0, "none", 3, 0, "vert", "eloignement", DATA_AVAILABLE,
            0.0, 0, 0.0, 0, 0, DATA_AVAILABLE, "COMPLETE", "aucun_danger",
            0, DATA_AVAILABLE,
        )
        sconn.execute(sql_sqlite, row_new_avail)
        sc_after_upd, niv_after_upd = sconn.execute(
            "SELECT score_global, niveau_global FROM risk_daily WHERE commune_code = 'MA-01-051-0101'"
        ).fetchone()
        assert sc_after_upd is None
        assert niv_after_upd is None
