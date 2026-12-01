"""Tests unitaires du calcul du danger météo quotidien (Phase 2)."""

from __future__ import annotations

import pandas as pd
import pytest

from tta_risk.scoring.danger import (
    DATA_AVAILABLE,
    DATA_INSUFFICIENT,
    DATA_UNAVAILABLE,
    compute_danger,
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
