"""Tests unitaires du client et du chargeur historique Open-Meteo (Phase 1C)."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import requests

from src.tta_risk.db import database
from src.tta_risk.db.database import convert_df_to_rows, load_weather_rows
from src.tta_risk.weather import history_client, load_history
from src.tta_risk.weather._http import OpenMeteoDataError, RateLimitError

pytestmark = pytest.mark.unit


def _mock_response(status_code: int, payload: dict | None = None, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = ""
    if payload is not None:
        resp.json.return_value = payload
    else:
        resp.json.side_effect = ValueError("no json")
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status_code}")
    else:
        resp.raise_for_status.return_value = None
    return resp


def test_expected_3653_days_constant_accounts_for_leap_years():
    expected = (date(2025, 12, 31) - date(2016, 1, 1)).days + 1
    assert expected == 3653
    assert load_history.EXPECTED_DAYS == 3653


def test_history_client_rejects_missing_dates_duplicates_and_nulls():
    payload_missing_day = {
        "daily": {
            "time": ["2024-01-01", "2024-01-03"],
            "precipitation_sum": [1.0, 2.0],
            "temperature_2m_max": [18.0, 19.0],
        }
    }
    with patch.object(history_client.req, "get", return_value=_mock_response(200, payload_missing_day)):
        with pytest.raises(OpenMeteoDataError, match="incomplète ou désalignée"):
            history_client.fetch_commune_weather("MA-01-051-0101", 35.2, -3.9, "2024-01-01", "2024-01-03")

    payload_dup = {
        "daily": {
            "time": ["2024-01-01", "2024-01-01"],
            "precipitation_sum": [1.0, 2.0],
            "temperature_2m_max": [18.0, 19.0],
        }
    }
    with patch.object(history_client.req, "get", return_value=_mock_response(200, payload_dup)):
        with pytest.raises(OpenMeteoDataError, match="dupliquées"):
            history_client.fetch_commune_weather("MA-01-051-0101", 35.2, -3.9, "2024-01-01", "2024-01-02")

    payload_null = {
        "daily": {
            "time": ["2024-01-01", "2024-01-02"],
            "precipitation_sum": [None, 2.0],
            "temperature_2m_max": [18.0, 19.0],
        }
    }
    with patch.object(history_client.req, "get", return_value=_mock_response(200, payload_null)):
        with pytest.raises(OpenMeteoDataError, match="manquantes"):
            history_client.fetch_commune_weather("MA-01-051-0101", 35.2, -3.9, "2024-01-01", "2024-01-02")


def test_convert_df_to_rows_preserves_none_instead_of_nan_or_zero():
    df = pd.DataFrame(
        [
            {
                "commune_code": "MA-01-051-0101",
                "date": date(2024, 1, 1),
                "precipitation_sum": float("nan"),
                "temperature_2m_max": 20.5,
            }
        ]
    )
    rows = convert_df_to_rows(df)
    assert rows == [("MA-01-051-0101", date(2024, 1, 1), None, 20.5)]


def test_inspect_history_coverage_distinguishes_complete_incomplete_and_missing():
    start_d = date(2016, 1, 1)
    end_d = date(2025, 12, 31)
    db_rows = [
        # complète et valide
        ("MA-01-051-0101", 3653, 3653, start_d, end_d, 0, 0, 0),
        # 3653 lignes mais 2 NULLs de pluie -> doit être classée incomplete !
        ("MA-01-051-0103", 3653, 3653, start_d, end_d, 2, 0, 0),
        # 3652 lignes -> incomplete
        ("MA-01-051-0105", 3652, 3652, start_d, end_d - timedelta(days=1), 0, 0, 0),
        # 3653 lignes mais valeur aberrante -> incomplete
        ("MA-01-051-0107", 3653, 3653, start_d, end_d, 0, 0, 1),
    ]
    fake_cursor = MagicMock()
    fake_cursor.fetchall.return_value = db_rows
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    expected_codes = [
        "MA-01-051-0101",
        "MA-01-051-0103",
        "MA-01-051-0105",
        "MA-01-051-0107",
        "MA-01-051-0109",  # absente
    ]
    with patch.object(load_history, "get_connection", return_value=fake_conn):
        cov = load_history.inspect_history_coverage(expected_codes)

    assert cov["complete"] == {"MA-01-051-0101"}
    assert set(cov["incomplete"]) == {"MA-01-051-0103", "MA-01-051-0105", "MA-01-051-0107"}
    assert cov["missing"] == {"MA-01-051-0109"}


def test_run_history_load_reloads_incomplete_and_handles_rate_limit(tmp_path):
    csv_file = tmp_path / "communes.csv"
    csv_file.write_text(
        "commune_code,start_lat,start_lon\n"
        "MA-01-051-0101,35.24,-3.93\n"
        "MA-01-051-0103,35.16,-3.85\n"
        "MA-01-051-0105,35.14,-3.85\n",
        encoding="utf-8",
    )

    cov = {
        "complete": {"MA-01-051-0101"},
        "incomplete": {"MA-01-051-0103": {"null_precip": 1}},
        "missing": {"MA-01-051-0105"},
    }
    valid_df = pd.DataFrame(
        [{"commune_code": "MA-01-051-0103", "date": date(2024, 1, 1), "precipitation_sum": 1.0, "temperature_2m_max": 20.0}]
    )

    with (
        patch.object(load_history, "inspect_history_coverage", return_value=cov),
        patch.object(
            load_history,
            "fetch_commune_weather",
            side_effect=[valid_df, RateLimitError("Daily API limit exceeded")],
        ),
        patch.object(load_history, "load_weather_rows", return_value=3653) as mock_upsert,
    ):
        summary = load_history.run_history_load(csv_path=csv_file, pause_seconds=0.0)

    assert summary["complete"] == 1
    assert summary["incomplete_before"] == 1
    assert summary["missing_before"] == 1
    assert summary["fetched"] == 1
    assert summary["failed"] == ["MA-01-051-0105"]
    assert summary["rate_limited"] is True
    assert mock_upsert.call_count == 1


def test_history_client_rejects_physical_outliers_and_load_weather_rows_uses_upsert():
    bad_rain_payload = {
        "daily": {
            "time": ["2024-01-01"],
            "precipitation_sum": [-2.0],
            "temperature_2m_max": [18.0],
        }
    }
    with patch.object(history_client.req, "get", return_value=_mock_response(200, bad_rain_payload)):
        with pytest.raises(OpenMeteoDataError, match="négatives"):
            history_client.fetch_commune_weather("MA-01-051-0101", 35.2, -3.9, "2024-01-01", "2024-01-01")

    fake_cursor = MagicMock()
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    rows = [("MA-01-051-0101", date(2024, 1, 1), 12.0, 18.0)]
    with patch.object(database, "get_connection", return_value=fake_conn):
        written = load_weather_rows(rows)

    assert written == 1
    assert "ON CONFLICT (commune_code, date) DO UPDATE" in fake_cursor.executemany.call_args[0][0]
    assert fake_cursor.executemany.call_args[0][1] == rows
    fake_conn.commit.assert_called_once()

