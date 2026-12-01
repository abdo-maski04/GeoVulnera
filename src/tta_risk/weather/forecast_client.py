"""Client Open-Meteo Forecast pour les prévisions quotidiennes sur 3 jours."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import requests as req

from ._http import (
    MAX_ATTEMPTS,
    MAX_TEMP_C,
    MIN_PRECIP_MM,
    MIN_TEMP_C,
    OpenMeteoDataError,
    RateLimitError,
    extract_daily_block,
    request_open_meteo_json,
    validate_lat_lon,
)

URL_API = "https://api.open-meteo.com/v1/forecast"
DAILY = "precipitation_sum,temperature_2m_max"
TIMEZONE = "Africa/Casablanca"
FORECAST_DAYS = 3

__all__ = [
    "DAILY",
    "FORECAST_DAYS",
    "MAX_ATTEMPTS",
    "OpenMeteoDataError",
    "RateLimitError",
    "TIMEZONE",
    "URL_API",
    "fetch_commune_forecast",
]


def _normalize_issued_on(issued_on: date | str | None) -> date:
    if issued_on is None:
        return datetime.now(ZoneInfo(TIMEZONE)).date()
    if isinstance(issued_on, date):
        return issued_on
    return date.fromisoformat(str(issued_on).strip())


def fetch_commune_forecast(
    commune_code: str,
    latitude: float,
    longitude: float,
    issued_on: date | str | None = None,
) -> pd.DataFrame:
    """Télécharge et valide les prévisions Open-Meteo sur `FORECAST_DAYS` jours."""
    code = str(commune_code).strip()
    if not code:
        raise ValueError("commune_code vide")
    lat, lon = validate_lat_lon(latitude, longitude)
    issued_date = _normalize_issued_on(issued_on)
    expected_dates = [issued_date + timedelta(days=i) for i in range(FORECAST_DAYS)]

    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": DAILY,
        "timezone": TIMEZONE,
        "forecast_days": FORECAST_DAYS,
    }
    payload = request_open_meteo_json(
        URL_API,
        params,
        timeout=60,
        max_attempts=MAX_ATTEMPTS,
        backoff_base_seconds=10.0,
        http_get=req.get,
    )
    daily = extract_daily_block(payload)

    df = pd.DataFrame(
        {
            "commune_code": code,
            "forecast_issued_on": issued_date,
            "target_date": daily["time"],
            "precip_mm": pd.to_numeric(daily["precipitation_sum"], errors="coerce"),
            "tmax_c": pd.to_numeric(daily["temperature_2m_max"], errors="coerce"),
        }
    )

    try:
        df["target_date"] = pd.to_datetime(df["target_date"], format="%Y-%m-%d").dt.date
    except (ValueError, TypeError) as exc:
        raise OpenMeteoDataError(f"Dates de prévision invalides pour {code}") from exc

    if df["target_date"].duplicated().any():
        raise OpenMeteoDataError(f"Dates de prévision dupliquées pour {code}")
    if len(df) != FORECAST_DAYS or df["target_date"].tolist() != expected_dates:
        raise OpenMeteoDataError(
            f"Prévision incomplète ou désalignée pour {code} "
            f"(attendu {expected_dates}, reçu {df['target_date'].tolist()})"
        )

    if df["precip_mm"].isna().any() or df["tmax_c"].isna().any():
        raise OpenMeteoDataError(f"Valeurs de prévision manquantes (NULL/NaN) pour {code}")

    if (df["precip_mm"] < MIN_PRECIP_MM).any():
        raise OpenMeteoDataError(f"Précipitation prévue négative pour {code}")
    if ((df["tmax_c"] < MIN_TEMP_C) | (df["tmax_c"] > MAX_TEMP_C)).any():
        raise OpenMeteoDataError(f"Température prévue aberrante pour {code}")

    return df[["commune_code", "forecast_issued_on", "target_date", "precip_mm", "tmax_c"]]
