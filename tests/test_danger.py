"""Tests unitaires du calcul du danger météo quotidien (Phase 2)."""

from __future__ import annotations

import pandas as pd
import pytest

from tta_risk.scoring.daily import ajouter_score
from tta_risk.scoring.danger import (
    DATA_AVAILABLE,
    DATA_INSUFFICIENT,
    DATA_UNAVAILABLE,
    PATTERN_ACCUM_3D,
    PATTERN_AUCUN,
    PATTERN_INSUFFISANT,
    PATTERN_PIC_24H,
    QUALITY_COMPLETE,
    QUALITY_PARTIAL,
    QUALITY_UNAVAILABLE,
    compute_combined_weather_danger,
    compute_danger,
    compute_forecast_3d_rain,
    compute_heat_danger,
    compute_rain_24h,
    compute_rain_danger,
)

pytestmark = pytest.mark.unit


def make_row(precip, tmax, **kw):
    base = dict(
        precip_mm=precip,
        tmax_c=tmax,
        rain_p65=5.0,
        rain_p80=10.0,
        rain_p90=20.0,
        heat_p65=28.0,
        heat_p80=32.0,
        heat_p90=36.0,
    )
    base.update(kw)
    return base


def danger_of(**kw):
    return compute_danger(pd.DataFrame([make_row(**kw)])).iloc[0]


def test_no_rain_below_one_mm():
    r = danger_of(precip=0.5, tmax=20)
    assert r.weather_status == DATA_AVAILABLE
    assert r.rain_level == 0 and r.danger == 0 and r.dominant == "none"


def test_rain_levels_at_boundaries():
    assert danger_of(precip=4.9, tmax=20).rain_level == 0
    assert danger_of(precip=5.0, tmax=20).rain_level == 1
    assert danger_of(precip=10.0, tmax=20).rain_level == 2
    assert danger_of(precip=20.0, tmax=20).rain_level == 3


def test_rain_only():
    r = danger_of(precip=12, tmax=20)
    assert r.weather_status == DATA_AVAILABLE
    assert r.rain_level == 2 and r.danger == 2 and r.dominant == "rain"


def test_heat_only():
    r = danger_of(precip=0, tmax=33)
    assert r.weather_status == DATA_AVAILABLE
    assert r.heat_level == 2 and r.danger == 2 and r.dominant == "heat"


def test_tie_gives_both():
    r = danger_of(precip=10.0, tmax=32)  # pluie 2, chaleur 2
    assert r.weather_status == DATA_AVAILABLE
    assert r.danger == 2 and r.dominant == "both"


def test_zero_zero_is_none_not_both():
    r = danger_of(precip=0, tmax=20)
    assert r.weather_status == DATA_AVAILABLE
    assert r.danger == 0 and r.dominant == "none"


def test_max_of_both():
    r = danger_of(precip=6, tmax=37)  # pluie 1, chaleur 3
    assert r.weather_status == DATA_AVAILABLE
    assert r.danger == 3 and r.dominant == "heat"


def test_null_thresholds_never_return_zero_danger():
    # Cas typique : seuils de pluie non mesurables (NULL) + chaleur disponible à 0
    r_summer = danger_of(precip=0.0, tmax=25.0, rain_p65=None, rain_p80=None, rain_p90=None)
    assert r_summer.rain_status == DATA_INSUFFICIENT
    assert r_summer.heat_status == DATA_AVAILABLE
    assert pd.isna(r_summer.rain_level)
    assert r_summer.heat_level == 0
    assert r_summer.weather_status == DATA_INSUFFICIENT
    assert pd.isna(r_summer.danger)
    assert r_summer.dominant is None

    # Tous seuils absents avec forte pluie et forte chaleur -> insuffisant, jamais 0
    r_all_null = danger_of(
        precip=50,
        tmax=40,
        rain_p65=None,
        rain_p80=None,
        rain_p90=None,
        heat_p65=None,
        heat_p80=None,
        heat_p90=None,
    )
    assert r_all_null.weather_status == DATA_INSUFFICIENT
    assert pd.isna(r_all_null.danger)
    assert r_all_null.dominant is None

    # Seuil P80 partiellement manquant -> rejeté comme insuffisant
    r_partial_thr = danger_of(precip=15.0, tmax=25.0, rain_p80=None)
    assert r_partial_thr.rain_status == DATA_INSUFFICIENT
    assert pd.isna(r_partial_thr.rain_level)
    assert pd.isna(r_partial_thr.danger)


def test_nan_or_missing_forecasts_never_return_zero_danger():
    r_nan_rain = danger_of(precip=float("nan"), tmax=20.0)
    assert r_nan_rain.rain_status == DATA_UNAVAILABLE
    assert r_nan_rain.heat_status == DATA_AVAILABLE
    assert pd.isna(r_nan_rain.rain_level)
    assert r_nan_rain.heat_level == 0
    assert r_nan_rain.weather_status == DATA_UNAVAILABLE
    assert pd.isna(r_nan_rain.danger)
    assert r_nan_rain.dominant is None

    r_partial_hot = danger_of(precip=15.0, tmax=None)
    assert r_partial_hot.rain_status == DATA_AVAILABLE
    assert r_partial_hot.rain_level == 2
    assert r_partial_hot.heat_status == DATA_UNAVAILABLE
    assert pd.isna(r_partial_hot.heat_level)
    assert r_partial_hot.weather_status == DATA_UNAVAILABLE
    assert pd.isna(r_partial_hot.danger)
    assert r_partial_hot.dominant is None


def test_totally_unavailable_and_physically_invalid_inputs():
    r_none = danger_of(precip=None, tmax=None)
    assert r_none.weather_status == DATA_UNAVAILABLE
    assert pd.isna(r_none.rain_level)
    assert pd.isna(r_none.heat_level)
    assert pd.isna(r_none.danger)
    assert r_none.dominant is None

    r_invalid = danger_of(precip=-5.0, tmax=85.0)
    assert r_invalid.weather_status == DATA_UNAVAILABLE
    assert pd.isna(r_invalid.danger)
    assert r_invalid.dominant is None


# ---------------------------------------------------------------------------
# Nouveaux tests obligatoires : séparation pluie (24h + 3j prévisionnel) & chaleur
# ---------------------------------------------------------------------------

def _make_3day_forecast_df(
    precips: list[float | None],
    tmaxs: list[float | None] | None = None,
    *,
    commune_code: str = "MA-01-051-0101",
    dates: list[str] | None = None,
    rain_thr: tuple[float | None, float | None, float | None] = (8.0, 12.0, 20.0),
    rain_3d_thr: tuple[float | None, float | None, float | None] = (15.0, 25.0, 35.0),
    heat_thr: tuple[float | None, float | None, float | None] = (17.0, 18.5, 19.8),
    ann_heat_thr: tuple[float | None, float | None, float | None] | None = (28.0, 30.5, 32.5),
) -> pd.DataFrame:
    if dates is None:
        dates = ["2026-12-03", "2026-12-04", "2026-12-05"][: len(precips)]
    if tmaxs is None:
        tmaxs = [20.0] * len(precips)
    rows = []
    for d_str, p_val, t_val in zip(dates, precips, tmaxs):
        row = {
            "commune_code": commune_code,
            "forecast_issued_on": "2026-12-03",
            "target_date": d_str,
            "precip_mm": p_val,
            "tmax_c": t_val,
            "rain_p65": rain_thr[0],
            "rain_p80": rain_thr[1],
            "rain_p90": rain_thr[2],
            "rain_3d_p65": rain_3d_thr[0],
            "rain_3d_p80": rain_3d_thr[1],
            "rain_3d_p90": rain_3d_thr[2],
            "heat_p65": heat_thr[0],
            "heat_p80": heat_thr[1],
            "heat_p90": heat_thr[2],
        }
        if ann_heat_thr is not None:
            row["ann_heat_p80"] = ann_heat_thr[0]
            row["ann_heat_p90"] = ann_heat_thr[1]
            row["ann_heat_p95"] = ann_heat_thr[2]
        rows.append(row)
    return pd.DataFrame(rows)


@pytest.mark.parametrize("precip,expected", [(0.0, 0), (7.9, 0), (8.0, 1), (12.0, 2), (20.0, 3)])
def test_01_rain_24h_levels_0_to_3(precip, expected):
    df = pd.DataFrame([make_row(precip=precip, tmax=20.0, rain_p65=8.0, rain_p80=12.0, rain_p90=20.0)])
    r = compute_rain_24h(df).iloc[0]
    assert r["rain_status_24h"] == DATA_AVAILABLE
    assert r["rain_level_24h"] == expected


@pytest.mark.parametrize(
    "precips,expected_sum,expected_level",
    [
        ([0.5, 0.5, 0.5], 1.5, 0),    # sous seuil physique 3.0 mm
        ([4.0, 5.0, 5.0], 14.0, 0),   # < rain_3d_p65 (15.0)
        ([5.0, 6.0, 4.0], 15.0, 1),   # == rain_3d_p65
        ([8.0, 12.0, 6.0], 26.0, 2),  # >= rain_3d_p80 (25.0)
        ([12.0, 14.0, 10.0], 36.0, 3),  # >= rain_3d_p90 (35.0)
    ],
)
def test_02_03_rain_forecast_3d_levels_and_all_three_days_available(precips, expected_sum, expected_level):
    df = _make_3day_forecast_df(precips)
    r3 = compute_forecast_3d_rain(df)
    j0 = r3.iloc[0]
    assert j0["rain_status_forecast_3d"] == DATA_AVAILABLE
    assert j0["precip_forecast_3d"] == pytest.approx(expected_sum)
    assert j0["rain_level_forecast_3d"] == expected_level

    # Vérifie que l'agrégation globale sur J0 donne COMPLETE et repère l'accumulation 3j si dominante
    agg = compute_rain_danger(df).iloc[0]
    assert agg["rain_quality"] == QUALITY_COMPLETE
    assert agg["rain_danger_score"] >= expected_level
    if agg["rain_danger_score"] == 0:
        assert agg["rain_pattern"] == PATTERN_AUCUN


def test_04_missing_or_duplicate_date_in_3d_window_makes_3d_unavailable():
    # Date J+1 manquante (saut de 2026-12-03 à 2026-12-05)
    df_gap = _make_3day_forecast_df([10.0, 15.0], dates=["2026-12-03", "2026-12-05"])
    r_gap = compute_forecast_3d_rain(df_gap).iloc[0]
    assert pd.isna(r_gap["precip_forecast_3d"])
    assert pd.isna(r_gap["rain_level_forecast_3d"])
    assert r_gap["rain_status_forecast_3d"] == DATA_UNAVAILABLE

    # Date J+1 dupliquée -> fenêtre 3j rejetée (jamais de double comptage)
    df_dup = _make_3day_forecast_df([8.0, 10.0, 10.0], dates=["2026-12-03", "2026-12-04", "2026-12-04"])
    r_dup = compute_forecast_3d_rain(df_dup).iloc[0]
    assert pd.isna(r_dup["precip_forecast_3d"])
    assert r_dup["rain_status_forecast_3d"] == DATA_UNAVAILABLE


def test_05_null_precip_value_invalidates_affected_windows_without_zero_imputation():
    # J+2 = NULL -> 24h sur J0 reste valide (=2), mais 3j devient NULL (DATA_UNAVAILABLE)
    df = _make_3day_forecast_df([15.0, 5.0, None])
    res = compute_rain_danger(df)
    j0 = res.iloc[0]
    assert j0["rain_level_24h"] == 2
    assert pd.isna(j0["precip_forecast_3d"])
    assert pd.isna(j0["rain_level_forecast_3d"])
    assert j0["rain_status_forecast_3d"] == DATA_UNAVAILABLE
    assert j0["rain_danger_score"] == 2
    assert j0["rain_quality"] == QUALITY_PARTIAL

    # J+2 lui-même avec precip=NULL -> aucune fenêtre disponible -> NULL
    j2 = res.iloc[2]
    assert pd.isna(j2["rain_danger_score"])
    assert j2["rain_status"] == DATA_UNAVAILABLE
    assert j2["rain_quality"] == QUALITY_UNAVAILABLE


def test_06_missing_rain_thresholds_returns_insufficient_never_zero():
    df = _make_3day_forecast_df(
        [25.0, 15.0, 10.0],
        rain_thr=(None, None, None),
        rain_3d_thr=(None, None, None),
    )
    res = compute_rain_danger(df).iloc[0]
    assert res["rain_status_24h"] == DATA_INSUFFICIENT
    assert res["rain_status_forecast_3d"] == DATA_INSUFFICIENT
    assert res["rain_status"] == DATA_INSUFFICIENT
    assert pd.isna(res["rain_danger_score"])
    assert res["rain_quality"] == QUALITY_UNAVAILABLE
    assert res["rain_pattern"] == PATTERN_INSUFFISANT


def test_07_24h_available_and_3d_unavailable_uses_24h():
    df = _make_3day_forecast_df([22.0, 0.0, None])
    res = compute_rain_danger(df).iloc[0]
    assert res["rain_status_24h"] == DATA_AVAILABLE
    assert res["rain_status_forecast_3d"] == DATA_UNAVAILABLE
    assert res["rain_danger_score"] == 3
    assert res["rain_quality"] == QUALITY_PARTIAL
    assert res["rain_pattern"] == PATTERN_PIC_24H


def test_08_3d_available_and_24h_unavailable_uses_3d():
    # Seuils mensuels 24h absents (été) mais seuils 3j valides + 3 jours valides -> 3j utilisé !
    df = _make_3day_forecast_df(
        [10.0, 12.0, 15.0],  # 37 mm >= 35 -> niveau 3
        rain_thr=(None, None, None),
        rain_3d_thr=(15.0, 25.0, 35.0),
    )
    res = compute_rain_danger(df).iloc[0]
    assert res["rain_status_24h"] == DATA_INSUFFICIENT
    assert res["rain_status_forecast_3d"] == DATA_AVAILABLE
    assert res["rain_danger_score"] == 3
    assert res["rain_status"] == DATA_AVAILABLE
    assert res["rain_quality"] == QUALITY_PARTIAL
    assert res["rain_pattern"] == PATTERN_ACCUM_3D


def test_09_both_windows_available_uses_max_never_sum():
    # 24h = 9 mm -> niveau 1 (>=8) ; 3j = 9+11+16 = 36 mm -> niveau 3 (>=35) => max(1, 3) = 3 (jamais 1+3=4)
    df = _make_3day_forecast_df([9.0, 11.0, 16.0])
    res = compute_rain_danger(df).iloc[0]
    assert res["rain_level_24h"] == 1
    assert res["rain_level_forecast_3d"] == 3
    assert res["rain_danger_score"] == 3
    assert res["rain_quality"] == QUALITY_COMPLETE
    assert res["rain_pattern"] == PATTERN_ACCUM_3D


def test_10_both_windows_unavailable_returns_null():
    df = pd.DataFrame([{"commune_code": "MA-01-051-0101", "target_date": "2026-12-03", "precip_mm": None}])
    res = compute_rain_danger(df).iloc[0]
    assert pd.isna(res["rain_danger_score"])
    assert res["rain_status"] == DATA_UNAVAILABLE
    assert res["rain_quality"] == QUALITY_UNAVAILABLE


def test_11_heat_computed_independently_when_rain_missing_or_rain_thresholds_null():
    df = _make_3day_forecast_df(
        [None, None, None],
        tmaxs=[34.0, 31.0, 29.0],
        rain_thr=(None, None, None),
        rain_3d_thr=(None, None, None),
        heat_thr=(31.0, 33.0, 35.0),
        ann_heat_thr=(28.0, 30.5, 32.5),
    )
    res = compute_danger(df).iloc[0]
    assert res["rain_status"] == DATA_UNAVAILABLE
    assert pd.isna(res["rain_danger_score"])
    assert res["heat_status"] == DATA_AVAILABLE
    assert res["heat_danger_score"] == 2  # 34.0 >= 33.0 (eff_p80) et < 35.0


def test_12_rain_computed_independently_when_heat_thresholds_missing():
    df = _make_3day_forecast_df(
        [25.0, 5.0, 5.0],
        tmaxs=[20.0, 20.0, 20.0],
        heat_thr=(None, None, None),
        ann_heat_thr=(28.0, 30.5, 32.5),
    )
    res = compute_danger(df).iloc[0]
    assert res["rain_status"] == DATA_AVAILABLE
    assert res["rain_danger_score"] == 3
    assert res["heat_status"] == DATA_INSUFFICIENT
    assert pd.isna(res["heat_danger_score"])


def test_13_winter_false_positives_eliminated_and_summer_heat_preserved():
    # Cas réel type Jbel Lahbib en décembre : 20.3 °C dépasse heat_p90 mensuel (19.8 °C)
    # mais reste largement sous ann_heat_p80 (28.0 °C) -> heat_danger_score == 0 !
    winter_df = _make_3day_forecast_df(
        [0.0, 0.0, 0.0],
        tmaxs=[20.3, 21.5, 19.0],
        heat_thr=(17.0, 18.5, 19.8),
        ann_heat_thr=(28.0, 30.5, 32.5),
    )
    winter_res = compute_heat_danger(winter_df).iloc[0]
    assert winter_res["heat_status"] == DATA_AVAILABLE
    assert winter_res["heat_danger_score"] == 0
    assert winter_res["eff_heat_p65"] == pytest.approx(28.0)

    # Canicule estivale : 38.0 °C dépasse max(34.5, 32.5) -> heat_danger_score == 3
    summer_df = _make_3day_forecast_df(
        [0.0, 0.0, 0.0],
        tmaxs=[38.0, 37.0, 36.0],
        heat_thr=(31.0, 33.0, 34.5),
        ann_heat_thr=(28.0, 30.5, 32.5),
    )
    summer_res = compute_heat_danger(summer_df).iloc[0]
    assert summer_res["heat_status"] == DATA_AVAILABLE
    assert summer_res["heat_danger_score"] == 3


def test_14_legacy_global_score_contract_compatibility_and_no_7d_columns():
    df = _make_3day_forecast_df([22.0, 2.0, 2.0], tmaxs=[18.0, 18.0, 18.0])
    df["temps_min"] = 60.0  # classe_trajet = 3

    dangers = compute_danger(df)
    # Aucune colonne 7 jours ne doit exister
    assert not any("7d" in col for col in dangers.columns)

    scored = ajouter_score(dangers, strict_temps=True)
    j0 = scored.iloc[0]
    assert j0["weather_status"] == DATA_AVAILABLE
    assert j0["data_status"] == DATA_AVAILABLE
    assert j0["rain_level"] == 3
    assert j0["danger"] == 3
    assert j0["classe_trajet"] == 3
    assert j0["score"] == 9
    assert j0["niveau"] == "rouge"
    assert j0["raison"] == "pluie"


@pytest.mark.parametrize(
    "rain_score,heat_score,exp_r,exp_h,exp_m",
    [
        (0, 0, 0.0, 0.0, 0.0),
        (1, 0, 1.0 / 3.0, 0.0, 1.0 / 3.0),
        (0, 2, 0.0, 2.0 / 3.0, 2.0 / 3.0),
        (3, 0, 1.0, 0.0, 1.0),
        (0, 3, 0.0, 1.0, 1.0),
        (1, 2, 1.0 / 3.0, 2.0 / 3.0, 7.0 / 9.0),
        (2, 2, 2.0 / 3.0, 2.0 / 3.0, 8.0 / 9.0),
        (3, 3, 1.0, 1.0, 1.0),
    ],
)
def test_15_combined_weather_danger_exact_formula_from_existing_scores(
    rain_score, heat_score, exp_r, exp_h, exp_m
):
    df = pd.DataFrame(
        [
            {
                "commune_code": "MA-01-051-0101",
                "rain_danger_score": rain_score,
                "rain_status": DATA_AVAILABLE,
                "heat_danger_score": heat_score,
                "heat_status": DATA_AVAILABLE,
            }
        ]
    )
    res = compute_combined_weather_danger(df).iloc[0]
    assert res["rain_norm"] == pytest.approx(exp_r)
    assert res["heat_norm"] == pytest.approx(exp_h)
    assert res["weather_danger_combined"] == pytest.approx(exp_m)
    assert res["weather_combined_status"] == DATA_AVAILABLE


@pytest.mark.parametrize(
    "rain_score,rain_st,heat_score,heat_st,exp_r_na,exp_h_na,exp_status",
    [
        (None, DATA_UNAVAILABLE, 2, DATA_AVAILABLE, True, False, DATA_UNAVAILABLE),
        (2, DATA_AVAILABLE, pd.NA, DATA_UNAVAILABLE, False, True, DATA_UNAVAILABLE),
        (float("nan"), DATA_INSUFFICIENT, 1, DATA_AVAILABLE, True, False, DATA_INSUFFICIENT),
        (None, DATA_UNAVAILABLE, None, DATA_UNAVAILABLE, True, True, DATA_UNAVAILABLE),
    ],
)
def test_16_combined_weather_danger_preserves_nulls_without_zero_imputation(
    rain_score, rain_st, heat_score, heat_st, exp_r_na, exp_h_na, exp_status
):
    df = pd.DataFrame(
        [
            {
                "commune_code": "MA-01-051-0101",
                "rain_danger_score": rain_score,
                "rain_status": rain_st,
                "heat_danger_score": heat_score,
                "heat_status": heat_st,
            }
        ]
    )
    res = compute_combined_weather_danger(df).iloc[0]
    assert pd.isna(res["rain_norm"]) is exp_r_na
    assert pd.isna(res["heat_norm"]) is exp_h_na
    assert pd.isna(res["weather_danger_combined"])
    assert res["weather_combined_status"] == exp_status


@pytest.mark.parametrize(
    "bad_rain,bad_heat",
    [
        (-1, 2),
        (4, 1),
        (1.5, 2),
        (1, float("inf")),
    ],
)
def test_17_combined_weather_danger_rejects_out_of_domain_scores(bad_rain, bad_heat):
    df = pd.DataFrame([{"rain_danger_score": bad_rain, "heat_danger_score": bad_heat}])
    res = compute_combined_weather_danger(df).iloc[0]
    assert pd.isna(res["weather_danger_combined"])
    assert res["weather_combined_status"] == DATA_UNAVAILABLE


def test_18_compute_danger_integrates_combined_weather_without_breaking_hakima_contract():
    # Jour 0 : pluie=12mm (niv 1 sur 24h) + cumul 3j=36mm (niv 3) => rain_danger_score = 3
    #          tmax=33.0°C (eff_p80=33.0) => heat_danger_score = 2
    #          => R = 1.0, H = 2/3, M = 1 - (1-1)*(1-2/3) = 1.0
    # Jour 2 : cumul 3j indisponible mais 24h disponible (12mm -> niv 1), tmax=31.0°C -> heat=1
    #          => R = 1/3, H = 1/3, M = 1 - (2/3)*(2/3) = 5/9
    df = _make_3day_forecast_df(
        [12.0, 12.0, 12.0],
        tmaxs=[33.0, 31.0, 31.0],
        rain_thr=(8.0, 15.0, 25.0),
        rain_3d_thr=(15.0, 25.0, 35.0),
        heat_thr=(28.0, 33.0, 36.0),
        ann_heat_thr=(28.0, 30.5, 32.5),
    )
    df["temps_min"] = 60.0

    dangers = compute_danger(df)
    assert not any("7d" in col for col in dangers.columns)

    j0 = dangers.iloc[0]
    assert j0["rain_danger_score"] == 3
    assert j0["heat_danger_score"] == 2
    assert j0["rain_norm"] == pytest.approx(1.0)
    assert j0["heat_norm"] == pytest.approx(2.0 / 3.0)
    assert j0["weather_danger_combined"] == pytest.approx(1.0)
    assert j0["weather_combined_status"] == DATA_AVAILABLE

    j2 = dangers.iloc[2]
    assert j2["rain_danger_score"] == 1
    assert j2["heat_danger_score"] == 1
    assert j2["rain_norm"] == pytest.approx(1.0 / 3.0)
    assert j2["heat_norm"] == pytest.approx(1.0 / 3.0)
    assert j2["weather_danger_combined"] == pytest.approx(5.0 / 9.0)

    # Le contrat historique d'Hakima (ajouter_score) reste strictement identique
    scored = ajouter_score(dangers, strict_temps=True)
    assert scored.loc[0, "danger"] == max(scored.loc[0, "rain_level"], scored.loc[0, "heat_level"]) == 2
    assert scored.loc[0, "score"] == 6
    assert scored.loc[0, "niveau"] == "rouge"

    # DataFrame vide : aucune erreur
    empty_res = compute_combined_weather_danger(df.iloc[0:0][["rain_danger_score", "heat_danger_score"]] if "rain_danger_score" in df else df.iloc[0:0])
    assert empty_res.empty
    assert list(empty_res.columns) == [
        "rain_norm",
        "heat_norm",
        "weather_danger_combined",
        "weather_combined_status",
    ]
