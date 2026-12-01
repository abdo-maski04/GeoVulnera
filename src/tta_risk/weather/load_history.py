"""Chargement et contrôle qualité de l'historique météorologique (2016–2025)."""

from __future__ import annotations

import time
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

from ..db.database import convert_df_to_rows, get_connection, load_weather_rows
from .coordinates import DEFAULT_COMMUNES_CSV, load_commune_coordinates
from .history_client import OpenMeteoDataError, RateLimitError, fetch_commune_weather

# Constants : 2016-01-01 -> 2025-12-31 couvre 10 ans dont 3 années bissextiles
# (2016, 2020, 2024) : 7 * 365 + 3 * 366 = 3 653 jours.
START_DATE = "2016-01-01"
END_DATE = "2025-12-31"
EXPECTED_DAYS = 3653
CSV_PATH = DEFAULT_COMMUNES_CSV
MAX_PER_RUN = 90  # ~52 appels pondérés chacun : reste sous la limite horaire (5000)


def inspect_history_coverage(
    commune_codes: Iterable[str] | None = None,
    *,
    start_date: str | date = START_DATE,
    end_date: str | date = END_DATE,
    expected_days: int = EXPECTED_DAYS,
) -> dict[str, Any]:
    """Audit qualité par commune sur `weather.weather_daily` (lecture seule).

    Distingue :
    - `complete` : exactement `expected_days` jours distincts sans trou entre
      `start_date` et `end_date`, aucun doublon, aucun NULL/NaN ni valeur aberrante ;
    - `incomplete` : données présentes mais partielles, avec trous, NULL/NaN ou anomalies ;
    - `missing` : aucune ligne présente pour le `commune_code` attendu.
    """
    start_d = start_date if isinstance(start_date, date) else date.fromisoformat(str(start_date))
    end_d = end_date if isinstance(end_date, date) else date.fromisoformat(str(end_date))

    query = """
        SELECT
            commune_code,
            COUNT(*) AS total_rows,
            COUNT(DISTINCT date) AS distinct_days,
            MIN(date) AS min_date,
            MAX(date) AS max_date,
            COUNT(*) FILTER (
                WHERE precipitation_sum IS NULL
                   OR precipitation_sum::text = 'NaN'
            ) AS null_precip,
            COUNT(*) FILTER (
                WHERE temperature_2m_max IS NULL
                   OR temperature_2m_max::text = 'NaN'
            ) AS null_tmax,
            COUNT(*) FILTER (
                WHERE precipitation_sum < 0
                   OR temperature_2m_max < -50
                   OR temperature_2m_max > 60
            ) AS invalid_values
        FROM weather.weather_daily
        WHERE date BETWEEN %s AND %s
        GROUP BY commune_code
    """
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(query, (start_d, end_d))
        rows = cursor.fetchall()

    expected_set = {str(code).strip() for code in commune_codes} if commune_codes is not None else None

    complete: set[str] = set()
    incomplete: dict[str, dict[str, Any]] = {}
    seen_codes: set[str] = set()

    for (
        code,
        total_rows,
        distinct_days,
        min_date,
        max_date,
        null_precip,
        null_tmax,
        invalid_values,
    ) in rows:
        code_str = str(code).strip()
        if expected_set is not None and code_str not in expected_set:
            continue
        seen_codes.add(code_str)
        is_ok = (
            total_rows == expected_days
            and distinct_days == expected_days
            and min_date == start_d
            and max_date == end_d
            and null_precip == 0
            and null_tmax == 0
            and invalid_values == 0
        )
        if is_ok:
            complete.add(code_str)
        else:
            incomplete[code_str] = {
                "total_rows": total_rows,
                "distinct_days": distinct_days,
                "min_date": min_date,
                "max_date": max_date,
                "null_precip": null_precip,
                "null_tmax": null_tmax,
                "invalid_values": invalid_values,
            }

    missing = (expected_set - seen_codes) if expected_set is not None else set()
    return {
        "complete": complete,
        "incomplete": incomplete,
        "missing": missing,
    }


def already_loaded(
    commune_codes: Iterable[str] | None = None,
    *,
    start_date: str | date = START_DATE,
    end_date: str | date = END_DATE,
    expected_days: int = EXPECTED_DAYS,
) -> set[str]:
    """Communes dont l'historique est complet ET qualitativement valide en base."""
    coverage = inspect_history_coverage(
        commune_codes=commune_codes,
        start_date=start_date,
        end_date=end_date,
        expected_days=expected_days,
    )
    return coverage["complete"]


def run_history_load(
    csv_path: str | Path = CSV_PATH,
    *,
    max_per_run: int = MAX_PER_RUN,
    pause_seconds: float = 2.0,
) -> dict[str, Any]:
    """Charge les communes manquantes ou incomplètes en utilisant `start_lat`/`start_lon`."""
    communes = load_commune_coordinates(csv_path)
    coverage = inspect_history_coverage(communes["commune_code"])
    done = coverage["complete"]
    todo = communes[~communes["commune_code"].isin(done)]

    print(
        f"{len(done)} communes complètes et valides, "
        f"{len(coverage['incomplete'])} incomplètes/invalides, "
        f"{len(coverage['missing'])} absentes -> {len(todo)} à charger "
        f"(maximum {max_per_run} pour cette exécution)"
    )

    fetched = 0
    failed: list[str] = []
    rate_limited = False

    for commune in todo.itertuples(index=False):
        if fetched >= max_per_run:
            print(f"Budget atteint ({fetched} communes). Relance dans 1 h.")
            break

        code = commune.commune_code
        print(f"Processing commune: {code}")

        try:
            df = fetch_commune_weather(
                code,
                commune.start_lat,
                commune.start_lon,
                START_DATE,
                END_DATE,
            )
            n = load_weather_rows(convert_df_to_rows(df))
            fetched += 1
            print(f"{n} rows loaded for {code}")
        except RateLimitError as e:
            rate_limited = True
            failed.append(code)
            print(f"Limite atteinte sur {code} : {e}")
            print(f"{fetched} communes chargées pendant cette exécution. Relance plus tard.")
            break
        except (OpenMeteoDataError, Exception) as e:
            failed.append(code)
            print(f"Échec qualité ou réseau sur {code} : {e}")

        if pause_seconds > 0:
            time.sleep(pause_seconds)

    remaining = len(todo) - fetched
    if remaining == 0 and not failed:
        print("Historical weather ingestion completed!")
    else:
        print(
            f"Bilan chargement : {fetched} chargées, {len(failed)} en échec, "
            f"{remaining} restantes à traiter."
        )

    return {
        "complete": len(done),
        "incomplete_before": len(coverage["incomplete"]),
        "missing_before": len(coverage["missing"]),
        "fetched": fetched,
        "failed": failed,
        "remaining": remaining,
        "rate_limited": rate_limited,
    }


def main() -> int:
    summary = run_history_load()
    return 1 if summary["failed"] or summary["rate_limited"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
