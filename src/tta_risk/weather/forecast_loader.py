"""Chargement quotidien des prévisions Open-Meteo (146 communes × 3 jours = 438 lignes)."""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path

from ..db.database import convert_forecast_df_to_rows, load_forecast_rows
from .coordinates import DEFAULT_COMMUNES_CSV, load_commune_coordinates
from .forecast_client import (
    FORECAST_DAYS,
    OpenMeteoDataError,
    RateLimitError,
    fetch_commune_forecast,
)

CSV_PATH = DEFAULT_COMMUNES_CSV
PAUSE_SECONDS = 0.3


def load_forecast(
    issued_on: date | str | None = None,
    csv_path: str | Path = CSV_PATH,
    *,
    pause_seconds: float = PAUSE_SECONDS,
) -> tuple[int, int, list[str]]:
    """Récupère les prévisions des communes du CSV et les charge dans `weather.forecast_daily`.

    Utilise `start_lat`/`start_lon` avec `commune_code` en chaîne de caractères.
    Retourne `(nombre de lignes écrites, nombre de communes du CSV, liste des communes en échec)`.
    """
    communes = load_commune_coordinates(csv_path)
    codes = communes["commune_code"].tolist()

    total = 0
    failed: list[str] = []
    for idx, commune in enumerate(communes.itertuples(index=False)):
        try:
            df = fetch_commune_forecast(
                commune.commune_code,
                commune.start_lat,
                commune.start_lon,
                issued_on,
            )
            if len(df) != FORECAST_DAYS:
                raise OpenMeteoDataError(
                    f"Attendu {FORECAST_DAYS} jours pour {commune.commune_code}, reçu {len(df)}"
                )
            written = load_forecast_rows(convert_forecast_df_to_rows(df))
            if written != FORECAST_DAYS:
                raise OpenMeteoDataError(
                    f"Écriture incomplète pour {commune.commune_code} : {written}/{FORECAST_DAYS}"
                )
            total += written
            print(f"{commune.commune_code} OK ({total} lignes)")
        except RateLimitError as e:
            print(f"Limite de quota Open-Meteo atteinte sur {commune.commune_code} : {e}")
            failed.extend(codes[idx:])
            break
        except Exception as e:
            print(f"Échec pour {commune.commune_code} : {e}")
            failed.append(commune.commune_code)

        if pause_seconds > 0:
            time.sleep(pause_seconds)

    return total, len(communes), failed


if __name__ == "__main__":
    n, n_communes, failed = load_forecast()
    expected = n_communes * FORECAST_DAYS
    print(f"{n} lignes insérées (attendu : {n_communes} communes x {FORECAST_DAYS} jours = {expected})")
    if failed:
        print(f"{len(failed)} communes en échec : {failed}")
        raise SystemExit(1)
    if n != expected:
        print(f"ERREUR : nombre total de lignes incomplet ({n} != {expected})")
        raise SystemExit(1)
