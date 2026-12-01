"""Client Open-Meteo Archive pour l'historique météorologique communal."""

from __future__ import annotations

from datetime import date, timedelta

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

# constants
URL_API = "https://archive-api.open-meteo.com/v1/archive"
DAILY = "precipitation_sum,temperature_2m_max"
TIMEZONE = "Africa/Casablanca"

__all__ = [
    "DAILY",
    "MAX_ATTEMPTS",
    "OpenMeteoDataError",
    "RateLimitError",
    "TIMEZONE",
    "URL_API",
    "fetch_commune_weather",
]


def _parse_iso_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def fetch_commune_weather(
    commune_code: str,
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
) -> pd.DataFrame:
    """Télécharge et valide la série journalière historique d'une commune."""
    code = str(commune_code).strip()
    if not code:
        raise ValueError("commune_code vide")
    lat, lon = validate_lat_lon(latitude, longitude)

    start_d = _parse_iso_date(start_date)
    end_d = _parse_iso_date(end_date)
    if end_d < start_d:
        raise ValueError(f"Plage de dates invalide : {start_d} > {end_d}")
    expected_days = (end_d - start_d).days + 1
    expected_dates = [start_d + timedelta(days=i) for i in range(expected_days)]

    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_d.isoformat(),
        "end_date": end_d.isoformat(),
        "daily": DAILY,
        "timezone": TIMEZONE,
    }
    payload = request_open_meteo_json(
        URL_API,
        params,
        timeout=60,
        max_attempts=MAX_ATTEMPTS,
        backoff_base_seconds=5.0,
        http_get=req.get,
    )
    daily = extract_daily_block(payload)

    df = pd.DataFrame(
        {
            "commune_code": code,
            "date": daily["time"],
            "precipitation_sum": pd.to_numeric(daily["precipitation_sum"], errors="coerce"),
            "temperature_2m_max": pd.to_numeric(daily["temperature_2m_max"], errors="coerce"),
        }
    )

    try:
        df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d").dt.date
    except (ValueError, TypeError) as exc:
        raise OpenMeteoDataError(f"Dates invalides reçues pour {code}") from exc

    if df["date"].duplicated().any():
        raise OpenMeteoDataError(f"Dates dupliquées reçues pour {code}")
    if df["date"].tolist() != expected_dates:
        raise OpenMeteoDataError(
            f"Série historique incomplète ou désalignée pour {code} : "
            f"{len(df)} jours reçus au lieu de {expected_days}"
        )

    if df["precipitation_sum"].isna().any() or df["temperature_2m_max"].isna().any():
        raise OpenMeteoDataError(f"Valeurs météorologiques manquantes (NULL/NaN) pour {code}")

    if (df["precipitation_sum"] < MIN_PRECIP_MM).any():
        raise OpenMeteoDataError(f"Précipitations négatives détectées pour {code}")
    if ((df["temperature_2m_max"] < MIN_TEMP_C) | (df["temperature_2m_max"] > MAX_TEMP_C)).any():
        raise OpenMeteoDataError(f"Températures aberrantes détectées pour {code}")

    return df[["commune_code", "date", "precipitation_sum", "temperature_2m_max"]]
