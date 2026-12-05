"""Calcul et enregistrement quotidiens du risque d'acces aux soins (`weather.risk_daily`)."""

from __future__ import annotations

import sys
from datetime import date, timedelta

import pandas as pd
import psycopg

from src.tta_risk.db.database import (
    convert_risk_df_to_extended_rows,
    get_latest_forecast_date,
    load_risk_rows,
    read_forecast_with_thresholds,
)
from src.tta_risk.scoring.daily import ajouter_score, charger_temps, verifier_temps
from src.tta_risk.scoring.danger import (
    DATA_AVAILABLE,
    DATA_INSUFFICIENT,
    DATA_UNAVAILABLE,
    compute_danger,
)
from src.tta_risk.weather.forecast_client import FORECAST_DAYS


def _complete_commune_date_grid(
    df: pd.DataFrame,
    communes_temps: pd.DataFrame,
    issued_on: date,
) -> tuple[pd.DataFrame, list[str], list[date]]:
    """Garantit une ligne pour chaque `(commune_code, target_date)` attendu sur J..J+2.

    Une commune ou une date absente des previsions n'est jamais oubliee
    silencieusement ni convertie en risque nul : elle reste presente avec
    `precip_mm/tmax_c = NaN` pour etre propagee en `DATA_UNAVAILABLE`.
    """
    expected_codes = sorted(set(communes_temps["commune_code"].astype(str)))
    expected_dates = [issued_on + timedelta(days=i) for i in range(FORECAST_DAYS)]

    df_clean = df.copy()
    df_clean["commune_code"] = df_clean["commune_code"].astype(str).str.strip()
    df_clean["target_date"] = pd.to_datetime(df_clean["target_date"]).dt.date

    present_codes = set(df_clean["commune_code"])
    present_dates = set(df_clean["target_date"].dropna())
    missing_communes = sorted(set(expected_codes) - present_codes)
    missing_dates = [d for d in expected_dates if d not in present_dates]
    target_dates = sorted(set(expected_dates) | present_dates)

    grid = pd.MultiIndex.from_product(
        [expected_codes, target_dates],
        names=["commune_code", "target_date"],
    ).to_frame(index=False)
    grid["forecast_issued_on"] = issued_on

    merged = grid.merge(
        df_clean,
        on=["commune_code", "forecast_issued_on", "target_date"],
        how="left",
        validate="one_to_one",
    )
    return merged, missing_communes, missing_dates


def run(issued_on=None):
    try:
        issued_on = issued_on or get_latest_forecast_date()
    except psycopg.Error as exc:
        raise RuntimeError(f"Erreur PostgreSQL lors de la lecture de la derniere date : {exc}") from exc

    if issued_on is None:
        raise RuntimeError("Aucune prévision en base : lance d'abord le script des prévisions.")

    try:
        df = read_forecast_with_thresholds(issued_on)
    except psycopg.Error as exc:
        raise RuntimeError(
            f"Erreur PostgreSQL lors de la lecture des previsions ({issued_on}) : {exc}"
        ) from exc

    if df.empty:
        raise RuntimeError(f"Aucune prévision pour forecast_issued_on = {issued_on}")

    temps = charger_temps()
    full_df, missing_communes, missing_dates = _complete_commune_date_grid(df, temps, issued_on)
    if missing_dates:
        print(
            f"Attention : {len(missing_dates)} date(s) de prevision completement absente(s) "
            f"({', '.join(d.isoformat() for d in missing_dates)}) -> marquees {DATA_UNAVAILABLE}"
        )
    if missing_communes:
        print(
            f"Attention : {len(missing_communes)} commune(s) absente(s) des previsions "
            f"({', '.join(missing_communes[:5])}) -> marquees {DATA_UNAVAILABLE}"
        )

    missing_thr = full_df["rain_p65"].isna().sum()
    if missing_thr:
        print(f"Attention : {missing_thr} lignes sans seuils pluie complets (statut {DATA_INSUFFICIENT})")

    result = compute_danger(full_df)
    result = result.merge(temps, on="commune_code", how="left", validate="many_to_one")
    verifier_temps(result)
    result = ajouter_score(result, strict_temps=True)

    rows = convert_risk_df_to_extended_rows(result)
    try:
        n = load_risk_rows(rows)
    except psycopg.Error as exc:
        raise RuntimeError(
            f"Erreur PostgreSQL lors de l'enregistrement dans weather.risk_daily ({issued_on}) : {exc}"
        ) from exc

    available_count = int((result["data_status"] == DATA_AVAILABLE).sum())
    insufficient_count = int((result["data_status"] == DATA_INSUFFICIENT).sum())
    unavailable_count = int((result["data_status"] == DATA_UNAVAILABLE).sum())
    rain_avail_count = int((result["rain_status"] == DATA_AVAILABLE).sum())
    heat_avail_count = int((result["heat_status"] == DATA_AVAILABLE).sum())
    fc3d_count = int(result["precip_forecast_3d"].notna().sum())
    total_count = len(result)

    if available_count == total_count:
        exec_status = "COMPLETE"
    elif available_count > 0:
        exec_status = "PARTIAL"
    else:
        exec_status = "UNAVAILABLE"

    print(
        f"{n} lignes traitées dans weather.risk_daily (prévisions du {issued_on}) "
        f"| statut exécution : {exec_status} "
        f"({available_count} {DATA_AVAILABLE}, {insufficient_count} {DATA_INSUFFICIENT}, "
        f"{unavailable_count} {DATA_UNAVAILABLE}) "
        f"| météo séparée : rain={rain_avail_count}/{total_count} (3j_fc={fc3d_count}), "
        f"heat={heat_avail_count}/{total_count}"
    )
    print("data_status :")
    print(result["data_status"].value_counts().to_string())
    if available_count > 0:
        valid_rows = result[result["data_status"] == DATA_AVAILABLE]
        print("danger (0-3) :")
        print(valid_rows["danger"].value_counts().sort_index().to_string())
        print("score (0,1,2,3,4,6,9) :")
        print(valid_rows["score"].value_counts().sort_index().to_string())
        print("niveau :")
        print(valid_rows["niveau"].value_counts().to_string())
        print("raison :")
        print(valid_rows["raison"].value_counts().to_string())
    return n


if __name__ == "__main__":
    # python -m scripts.run_risk_daily            -> dernière prévision
    # python -m scripts.run_risk_daily 2026-11-22 -> une date précise
    arg = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else None
    run(arg)
