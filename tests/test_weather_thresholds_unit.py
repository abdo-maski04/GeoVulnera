"""Tests unitaires du calcul des seuils climatiques mensuels (Phase 1B)."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from src.tta_risk.weather.thresholds import (
    MIN_HEAT_DAYS,
    MIN_RAIN_DAYS,
    RAIN_MIN_MM,
    compute_thresholds,
    summarize_thresholds_quality,
)

pytestmark = pytest.mark.unit


def _make_month_df(
    commune_code: str,
    year_month: tuple[int, int],
    rain_values: list[float | None],
    tmax_values: list[float | None],
) -> pd.DataFrame:
    year, month = year_month
    start = date(year, month, 1)
    assert len(rain_values) == len(tmax_values)
    rows = []
    for i, (precip, tmax) in enumerate(zip(rain_values, tmax_values)):
        rows.append(
            {
                "commune_code": commune_code,
                "date": start + timedelta(days=i),
                "precipitation_sum": precip,
                "temperature_2m_max": tmax,
            }
        )
    return pd.DataFrame(rows)


def test_thresholds_sufficient_rain_days_computes_exact_ordered_percentiles():
    assert MIN_RAIN_DAYS == 20
    assert RAIN_MIN_MM == 1.0

    # 20 jours pluvieux (>= 1.0 mm) : 1..20, plus 5 jours secs (< 1.0 mm) exclus du filtre pluie
    rain_vals = [float(i) for i in range(1, 21)] + [0.0, 0.2, 0.5, 0.9, 0.0]
    tmax_vals = [20.0 + 0.5 * i for i in range(25)]
    df = _make_month_df("MA-01-151-0101", (2024, 1), rain_vals, tmax_vals)

    res = compute_thresholds(df)
    assert len(res) == 1
    row = res.iloc[0]

    expected_rain = pd.Series([float(i) for i in range(1, 21)]).quantile([0.65, 0.80, 0.90])
    expected_heat = pd.Series(tmax_vals).quantile([0.65, 0.80, 0.90])

    assert row["commune_code"] == "MA-01-151-0101"
    assert row["month"] == 1
    assert row["rain_p65"] == pytest.approx(expected_rain.loc[0.65])
    assert row["rain_p80"] == pytest.approx(expected_rain.loc[0.80])
    assert row["rain_p90"] == pytest.approx(expected_rain.loc[0.90])
    assert row["rain_p65"] <= row["rain_p80"] <= row["rain_p90"]
    assert row["heat_p65"] == pytest.approx(expected_heat.loc[0.65])
    assert row["heat_p80"] == pytest.approx(expected_heat.loc[0.80])
    assert row["heat_p90"] == pytest.approx(expected_heat.loc[0.90])
    assert row["heat_p65"] <= row["heat_p80"] <= row["heat_p90"]


def test_thresholds_below_min_rain_days_marks_rain_thresholds_nan():
    # 19 jours pluvieux (< MIN_RAIN_DAYS=20) et 6 jours secs = 25 jours au total
    rain_vals = [float(i) for i in range(1, 20)] + [0.0] * 6
    tmax_vals = [32.0 + 0.1 * i for i in range(25)]
    df = _make_month_df("MA-01-051-0101", (2024, 7), rain_vals, tmax_vals)

    res = compute_thresholds(df)
    row = res.iloc[0]

    assert pd.isna(row["rain_p65"])
    assert pd.isna(row["rain_p80"])
    assert pd.isna(row["rain_p90"])
    assert pd.notna(row["heat_p65"])
    assert pd.notna(row["heat_p80"])
    assert pd.notna(row["heat_p90"])

    diag = summarize_thresholds_quality(df).iloc[0]
    assert diag["n_total_days"] == 25
    assert diag["n_rain_days"] == 19
    assert not bool(diag["rain_sufficient"])
    assert bool(diag["heat_sufficient"])


def test_thresholds_zero_rain_days_handled_without_crash():
    rain_vals = [0.0, 0.3, 0.8] * 8 + [0.0]
    tmax_vals = [35.0] * 25
    df = _make_month_df("MA-01-573-0101", (2024, 8), rain_vals, tmax_vals)

    res = compute_thresholds(df)
    row = res.iloc[0]

    assert pd.isna(row["rain_p65"])
    assert pd.isna(row["rain_p80"])
    assert pd.isna(row["rain_p90"])
    assert row["heat_p65"] == pytest.approx(35.0)


def test_thresholds_filters_nulls_and_physical_outliers_without_zero_imputation():
    # 21 jours >= 1 mm valides + 2 valeurs invalides/NULL qui doivent être ignorées
    rain_vals = [2.0] * 21 + [-5.0, None] + [0.0] * 2
    tmax_vals = [22.0] * 21 + [120.0, None] + [23.0, 24.0]
    df = _make_month_df("MA-01-511-0100", (2024, 11), rain_vals, tmax_vals)

    res = compute_thresholds(df)
    row = res.iloc[0]

    # Ni -5.0 ni None ni 120.0 ne polluent les quantiles
    assert row["rain_p65"] == pytest.approx(2.0)
    assert row["rain_p90"] == pytest.approx(2.0)
    assert row["heat_p90"] <= 24.0

    # Mois très incomplet pour la chaleur (< MIN_HEAT_DAYS) -> heat NaN aussi
    short_df = _make_month_df(
        "MA-01-511-0100",
        (2024, 12),
        [5.0] * (MIN_HEAT_DAYS - 1),
        [20.0] * (MIN_HEAT_DAYS - 1),
    )
    short_res = compute_thresholds(short_df).iloc[0]
    assert pd.isna(short_res["heat_p65"])
    assert pd.isna(short_res["rain_p65"])


def test_thresholds_compute_3d_rain_and_annual_heat_without_7d():
    # 25 jours continus >= 1 mm => 23 fenêtres continues 3j >= 3 mm (>= MIN_RAIN_DAYS=20)
    rain_vals = [float((i % 5) + 2) for i in range(25)]  # entre 2 et 6 mm -> somme 3j entre 8 et 15 mm
    tmax_vals = [18.0 + 0.5 * i for i in range(25)]
    df = _make_month_df("MA-01-051-0101", (2024, 3), rain_vals, tmax_vals)

    res = compute_thresholds(df)
    assert len(res) == 1
    row = res.iloc[0]

    # Aucune colonne 7 jours ne doit exister
    assert not any("7d" in col for col in res.columns)

    assert pd.notna(row["rain_3d_p65"])
    assert row["rain_3d_p65"] <= row["rain_3d_p80"] <= row["rain_3d_p90"]
    assert pd.notna(row["ann_heat_p80"])
    assert row["ann_heat_p80"] <= row["ann_heat_p90"] <= row["ann_heat_p95"]

    # Trou calendaire cassant la continuité 3 jours -> fenêtres 3j insuffisantes => NaN
    gapped = df.iloc[::2].copy()  # 1 jour sur 2 => jamais 3 dates consécutives
    res_gap = compute_thresholds(gapped).iloc[0]
    assert pd.isna(res_gap["rain_3d_p65"])
    assert pd.isna(res_gap["rain_3d_p90"])
