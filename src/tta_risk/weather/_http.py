"""Utilitaires HTTP partagés pour les clients Open-Meteo (Archive & Forecast)."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

import requests as req

MAX_ATTEMPTS = 5
RETRYABLE_5XX = (500, 502, 503, 504)
MIN_PRECIP_MM = 0.0
MIN_TEMP_C = -50.0
MAX_TEMP_C = 60.0


class RateLimitError(Exception):
    """Limite horaire ou journalière atteinte : inutile de réessayer immédiatement."""


class OpenMeteoDataError(ValueError):
    """Réponse Open-Meteo vide, incomplète, mal formée ou physiquement incohérente."""


def validate_lat_lon(latitude: float, longitude: float) -> tuple[float, float]:
    """Vérifie qu'une paire (latitude, longitude) est finie et dans les bornes WGS84."""
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Coordonnées invalides : ({latitude}, {longitude})") from exc

    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError(f"Coordonnées non finies : ({latitude}, {longitude})")
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError(f"Coordonnées hors bornes WGS84 : ({lat}, {lon})")
    return lat, lon


def _extract_429_reason(response: req.Response) -> str:
    """Extrait le motif d'une réponse HTTP 429 Open-Meteo."""
    try:
        payload = response.json()
        if isinstance(payload, dict) and payload.get("reason"):
            return str(payload["reason"])
    except ValueError:
        pass
    return response.text or "Too Many Requests"


def _retry_after_seconds(response: req.Response, default: float = 65.0) -> float:
    """Lit Retry-After s'il est numérique et raisonnable (borné à 120 s)."""
    header = response.headers.get("Retry-After") if hasattr(response, "headers") else None
    if header is not None:
        try:
            seconds = float(header)
            if math.isfinite(seconds) and 0.0 <= seconds <= 120.0:
                return seconds
        except (TypeError, ValueError):
            pass
    return default


def request_open_meteo_json(
    url: str,
    params: dict[str, Any],
    *,
    timeout: int = 60,
    max_attempts: int = MAX_ATTEMPTS,
    backoff_base_seconds: float = 5.0,
    http_get: Callable[..., req.Response] | None = None,
) -> dict[str, Any]:
    """Exécute un GET Open-Meteo avec gestion homogène des 429, 5xx et pannes réseau."""
    getter = http_get or req.get
    response: req.Response | None = None
    for att in range(max_attempts):
        try:
            response = getter(url, params=params, timeout=timeout)
        except (req.exceptions.Timeout, req.exceptions.ConnectionError):
            if att == max_attempts - 1:
                raise
            time.sleep(backoff_base_seconds * (att + 1))
            continue

        if response.status_code == 429:
            reason = _extract_429_reason(response)
            is_minute_limit = "minute" in reason.lower()
            if is_minute_limit and att < max_attempts - 1:
                wait_seconds = _retry_after_seconds(response, default=65.0)
                print(
                    f"  429 (minute) : pause de {wait_seconds:.0f} s, "
                    f"tentative {att + 1}/{max_attempts}"
                )
                time.sleep(wait_seconds)
                continue
            raise RateLimitError(reason)

        if response.status_code in RETRYABLE_5XX:
            if att < max_attempts - 1:
                print(f"  http status {response.status_code}, tentative {att + 1}/{max_attempts}")
                time.sleep(backoff_base_seconds * (att + 1))
                continue
            response.raise_for_status()

        response.raise_for_status()
        break

    if response is None:
        raise RuntimeError("Aucune réponse HTTP reçue d'Open-Meteo")

    try:
        payload = response.json()
    except ValueError as exc:
        raise OpenMeteoDataError("Réponse Open-Meteo JSON invalide") from exc

    if not isinstance(payload, dict):
        raise OpenMeteoDataError("Réponse Open-Meteo inattendue (objet JSON requis)")
    return payload


def extract_daily_block(
    payload: dict[str, Any],
    required_keys: tuple[str, ...] = ("time", "precipitation_sum", "temperature_2m_max"),
) -> dict[str, list[Any]]:
    """Valide la présence et l'alignement des séries journalières Open-Meteo."""
    daily = payload.get("daily")
    if not isinstance(daily, dict):
        raise OpenMeteoDataError("Bloc 'daily' absent ou invalide dans la réponse Open-Meteo")

    lengths: set[int] = set()
    for key in required_keys:
        values = daily.get(key)
        if not isinstance(values, list) or len(values) == 0:
            raise OpenMeteoDataError(f"Série quotidienne '{key}' absente ou vide")
        lengths.add(len(values))

    if len(lengths) != 1:
        raise OpenMeteoDataError(f"Longueurs incohérentes dans 'daily' : {sorted(lengths)}")

    return daily
