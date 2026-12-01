"""Tests unitaires de cohérence des coordonnées géographiques (Phase 1A)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from shapely.geometry import Point, shape

from src.tta_risk.weather import forecast_loader, load_history
from src.tta_risk.weather.coordinates import load_commune_coordinates

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
COMMUNES_CSV = ROOT / "data" / "processed" / "communes_TTA_2024.csv"
COMMUNES_GEOJSON = ROOT / "data" / "processed" / "communes_TTA.geojson"
TRAVEL_TIME_CSV = ROOT / "data" / "processed" / "travel_time_TTA_2024.csv"


def test_communes_referentiel_has_146_valid_start_coordinates():
    df = load_commune_coordinates(COMMUNES_CSV, validate_tta_bounds=True)

    assert len(df) == 146
    assert df["commune_code"].nunique() == 146
    assert df["commune_code"].map(type).eq(str).all()
    assert df["commune_code"].str.startswith("MA-01-").all()
    assert df["start_lat"].between(34.0, 36.2).all()
    assert df["start_lon"].between(-6.5, -3.5).all()


def test_all_146_start_points_fall_inside_their_own_commune_polygon():
    df = load_commune_coordinates(COMMUNES_CSV, validate_tta_bounds=True)
    geojson = json.loads(COMMUNES_GEOJSON.read_text(encoding="utf-8"))
    polygons = {
        str(feat["properties"]["commune_code"]).strip(): shape(feat["geometry"])
        for feat in geojson["features"]
    }

    outside = [
        row.commune_code
        for row in df.itertuples(index=False)
        if not polygons[row.commune_code].contains(Point(row.start_lon, row.start_lat))
    ]
    assert outside == []


def test_start_coordinates_match_ors_travel_time_reference():
    weather_coords = load_commune_coordinates(COMMUNES_CSV)
    ors_coords = pd.read_csv(
        TRAVEL_TIME_CSV,
        usecols=["commune_code", "start_lat", "start_lon"],
        dtype={"commune_code": str},
    )
    merged = weather_coords.merge(ors_coords, on="commune_code", suffixes=("_ref", "_ors"))

    assert len(merged) == 146
    assert (merged["start_lat_ref"].round(5) == merged["start_lat_ors"].round(5)).all()
    assert (merged["start_lon_ref"].round(5) == merged["start_lon_ors"].round(5)).all()


def test_rejects_missing_or_invalid_coordinates_and_duplicate_codes(tmp_path):
    missing_csv = tmp_path / "missing.csv"
    missing_csv.write_text(
        "commune_code,start_lat,start_lon\nMA-01-051-0101,, -3.9\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Coordonnées manquantes"):
        load_commune_coordinates(missing_csv)

    invalid_wgs_csv = tmp_path / "invalid_wgs.csv"
    invalid_wgs_csv.write_text(
        "commune_code,start_lat,start_lon\nMA-01-051-0101,95.0,-3.9\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="WGS84"):
        load_commune_coordinates(invalid_wgs_csv)

    invalid_tta_csv = tmp_path / "invalid_tta.csv"
    invalid_tta_csv.write_text(
        "commune_code,start_lat,start_lon\nMA-01-051-0101,31.6,-8.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="emprise TTA"):
        load_commune_coordinates(invalid_tta_csv, validate_tta_bounds=True)

    dup_csv = tmp_path / "dup.csv"
    dup_csv.write_text(
        "commune_code,start_lat,start_lon\n"
        "MA-01-051-0101,35.2,-3.9\n"
        "MA-01-051-0101,35.2,-3.9\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="dupliqués"):
        load_commune_coordinates(dup_csv)


def test_history_and_forecast_loaders_use_identical_start_coordinates(tmp_path):
    csv_file = tmp_path / "communes.csv"
    csv_file.write_text(
        "commune_code,centroid_lat,centroid_lon,start_lat,start_lon\n"
        "MA-01-511-0109,35.679517,-5.923245,35.650900,-5.966400\n",
        encoding="utf-8",
    )

    history_calls: list[tuple[str, float, float]] = []
    forecast_calls: list[tuple[str, float, float]] = []

    def fake_fetch_history(code, lat, lon, start_date, end_date):
        history_calls.append((code, lat, lon))
        return pd.DataFrame(
            [{"commune_code": code, "date": start_date, "precipitation_sum": 0.0, "temperature_2m_max": 20.0}]
        )

    def fake_fetch_forecast(code, lat, lon, issued_on=None):
        forecast_calls.append((code, lat, lon))
        return pd.DataFrame(
            [
                {
                    "commune_code": code,
                    "forecast_issued_on": "2026-11-30",
                    "target_date": f"2026-12-0{i}",
                    "precip_mm": 0.0,
                    "tmax_c": 20.0,
                }
                for i in (1, 2, 3)
            ]
        )

    with (
        patch.object(
            load_history,
            "inspect_history_coverage",
            return_value={"complete": set(), "incomplete": {}, "missing": {"MA-01-511-0109"}},
        ),
        patch.object(load_history, "fetch_commune_weather", side_effect=fake_fetch_history),
        patch.object(load_history, "load_weather_rows", return_value=1),
        patch.object(forecast_loader, "fetch_commune_forecast", side_effect=fake_fetch_forecast),
        patch.object(forecast_loader, "load_forecast_rows", return_value=3),
    ):
        load_history.run_history_load(csv_path=csv_file, pause_seconds=0.0)
        forecast_loader.load_forecast(issued_on="2026-11-30", csv_path=csv_file, pause_seconds=0.0)

    assert history_calls == [("MA-01-511-0109", 35.6509, -5.9664)]
    assert forecast_calls == [("MA-01-511-0109", 35.6509, -5.9664)]
