"""Tests unitaires de robustesse des prévisions Open-Meteo (Phase 1D)."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import requests

from src.tta_risk.weather import forecast_client, forecast_loader
from src.tta_risk.weather._http import OpenMeteoDataError, RateLimitError

pytestmark = pytest.mark.unit


def _mock_response(status_code: int, payload: dict | None = None, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = (payload or {}).get("reason", "") if isinstance(payload, dict) else ""
    if payload is not None:
        resp.json.return_value = payload
    else:
        resp.json.side_effect = ValueError("no json")
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status_code}")
    else:
        resp.raise_for_status.return_value = None
    return resp


def _valid_3day_payload(issued: str = "2026-11-30"):
    assert issued == "2026-11-30"
    return {
        "daily": {
            "time": ["2026-11-30", "2026-12-01", "2026-12-02"],
            "precipitation_sum": [0.0, 12.4, 3.1],
            "temperature_2m_max": [19.5, 17.0, 18.2],
        }
    }


def test_forecast_client_retries_minute_429_and_5xx_then_succeeds():
    responses = [
        _mock_response(429, {"reason": "Minutely API request limit exceeded."}, headers={"Retry-After": "0"}),
        _mock_response(503, None),
        _mock_response(200, _valid_3day_payload()),
    ]
    with (
        patch.object(forecast_client.req, "get", side_effect=responses) as mock_get,
        patch("src.tta_risk.weather._http.time.sleep") as mock_sleep,
    ):
        df = forecast_client.fetch_commune_forecast(
            "MA-01-511-0100", 35.732579, -5.827096, issued_on=date(2026, 11, 30)
        )

    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2
    assert len(df) == 3
    assert df["target_date"].tolist() == [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)]
    assert df["precip_mm"].tolist() == [0.0, 12.4, 3.1]


def test_forecast_client_fails_fast_on_hourly_or_daily_429():
    resp = _mock_response(429, {"reason": "Hourly API request limit exceeded."})
    with patch.object(forecast_client.req, "get", return_value=resp) as mock_get:
        with pytest.raises(RateLimitError, match="Hourly"):
            forecast_client.fetch_commune_forecast("MA-01-511-0100", 35.73, -5.82, issued_on="2026-11-30")
    assert mock_get.call_count == 1


def test_forecast_client_handles_timeout_and_5xx_exhaustion():
    with (
        patch.object(forecast_client.req, "get", side_effect=requests.exceptions.Timeout("timeout")) as mock_get,
        patch("src.tta_risk.weather._http.time.sleep"),
    ):
        with pytest.raises(requests.exceptions.Timeout):
            forecast_client.fetch_commune_forecast("MA-01-511-0100", 35.73, -5.82, issued_on="2026-11-30")
    assert mock_get.call_count == forecast_client.MAX_ATTEMPTS

    with (
        patch.object(forecast_client.req, "get", return_value=_mock_response(500)) as mock_get500,
        patch("src.tta_risk.weather._http.time.sleep"),
    ):
        with pytest.raises(requests.HTTPError):
            forecast_client.fetch_commune_forecast("MA-01-511-0100", 35.73, -5.82, issued_on="2026-11-30")
    assert mock_get500.call_count == forecast_client.MAX_ATTEMPTS


@pytest.mark.parametrize(
    "bad_payload",
    [
        {},
        {"daily": {"time": [], "precipitation_sum": [], "temperature_2m_max": []}},
        {
            "daily": {
                "time": ["2026-11-30", "2026-12-01"],
                "precipitation_sum": [1.0, 2.0],
                "temperature_2m_max": [20.0, 21.0],
            }
        },
        {
            "daily": {
                "time": ["2026-11-29", "2026-11-30", "2026-12-01"],
                "precipitation_sum": [1.0, 2.0, 3.0],
                "temperature_2m_max": [20.0, 21.0, 22.0],
            }
        },
        {
            "daily": {
                "time": ["2026-11-30", "2026-12-01", "2026-12-02"],
                "precipitation_sum": [1.0, None, 3.0],
                "temperature_2m_max": [20.0, 21.0, 22.0],
            }
        },
        {
            "daily": {
                "time": ["2026-11-30", "2026-12-01", "2026-12-02"],
                "precipitation_sum": [-0.5, 1.0, 2.0],
                "temperature_2m_max": [20.0, 21.0, 22.0],
            }
        },
    ],
)
def test_forecast_client_rejects_empty_incomplete_or_invalid_responses(bad_payload):
    with patch.object(forecast_client.req, "get", return_value=_mock_response(200, bad_payload)):
        with pytest.raises(OpenMeteoDataError):
            forecast_client.fetch_commune_forecast("MA-01-511-0100", 35.73, -5.82, issued_on="2026-11-30")


def test_load_forecast_covers_all_146_communes_and_records_failures(tmp_path):
    # 1) Couverture complète simulée des 146 communes -> 438 lignes
    with (
        patch.object(
            forecast_loader,
            "fetch_commune_forecast",
            side_effect=lambda code, lat, lon, issued_on=None: pd.DataFrame(
                [
                    {
                        "commune_code": code,
                        "forecast_issued_on": date(2026, 11, 30),
                        "target_date": date(2026, 11, 30) + timedelta(days=i),
                        "precip_mm": 0.0,
                        "tmax_c": 20.0,
                    }
                    for i in range(3)
                ]
            ),
        ),
        patch.object(forecast_loader, "load_forecast_rows", return_value=3),
    ):
        total, n_communes, failed = forecast_loader.load_forecast(issued_on="2026-11-30", pause_seconds=0.0)

    assert n_communes == 146
    assert total == 438
    assert failed == []

    # 2) Échec sur une commune + RateLimitError sur la suivante -> toutes les restantes dans failed
    csv_file = tmp_path / "c3.csv"
    csv_file.write_text(
        "commune_code,start_lat,start_lon\n"
        "MA-01-051-0101,35.24,-3.93\n"
        "MA-01-051-0103,35.16,-3.85\n"
        "MA-01-051-0105,35.14,-3.85\n",
        encoding="utf-8",
    )
    with (
        patch.object(
            forecast_loader,
            "fetch_commune_forecast",
            side_effect=[
                OpenMeteoDataError("réponse incomplète"),
                RateLimitError("Daily limit exceeded"),
            ],
        ),
        patch.object(forecast_loader, "load_forecast_rows", return_value=3),
    ):
        total_err, n_c, failed_err = forecast_loader.load_forecast(
            issued_on="2026-11-30", csv_path=csv_file, pause_seconds=0.0
        )

    assert n_c == 3
    assert total_err == 0
    assert failed_err == ["MA-01-051-0101", "MA-01-051-0103", "MA-01-051-0105"]
