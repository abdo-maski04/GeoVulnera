"""Tests unitaires pour le module analytique Weather & Vulnerability et le rapport PDF."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import weather_data_loader as wdl  # noqa: E402
from pages.weather_map import render_weather_vulnerability_map  # noqa: E402
from weather_analytics import (  # noqa: E402
    build_alert_center_rows,
    build_combined_score_distribution_figure,
    build_commune_comparison_figure,
    build_commune_comparison_table,
    build_date_commune_dataframe,
    build_rain_and_temp_distribution_figures,
    build_threshold_comparison_figure,
    build_top10_exposed_figure,
    build_weather_timeseries_figure,
    commune_dataframe_to_csv_bytes,
    compute_data_quality_summary,
    compute_distributions_and_top10,
    compute_spatial_hotspots_and_territorial_summary,
    compute_weather_kpis,
    filter_and_sort_communes_df,
)
from weather_pdf_report import generate_weather_pdf_report  # noqa: E402


def _rich_records() -> list[dict]:
    return [
        # Tanger (MA-01-511-0100) : J -> J+1
        {
            "commune_code": "MA-01-511-0100",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-11-30",
            "precip_mm": 2.0,
            "tmax_c": 20.0,
            "rain_level": 0,
            "heat_level": 0,
            "danger": 0,
            "dominant": "none",
            "classe_trajet": 1,
            "score": 0,
            "niveau": "vert",
            "raison": "eloignement",
            "data_status": "DATA_AVAILABLE",
            "computed_at": "2026-11-30T06:00:00+00:00",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 25.0,
            "heat_p80": 30.0,
            "heat_p90": 35.0,
        },
        {
            "commune_code": "MA-01-511-0100",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": 26.0,
            "tmax_c": 23.0,
            "rain_level": 3,
            "heat_level": 0,
            "danger": 3,
            "dominant": "rain",
            "classe_trajet": 2,
            "score": 6,
            "niveau": "rouge",
            "raison": "pluie",
            "data_status": "DATA_AVAILABLE",
            "computed_at": "2026-11-30T06:00:00+00:00",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 25.0,
            "heat_p80": 30.0,
            "heat_p90": 35.0,
        },
        # Ksar El Kébir (MA-01-331-0103) : DATA_AVAILABLE orange, proche plaine Loukkos ABHL
        {
            "commune_code": "MA-01-331-0103",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": 12.0,
            "tmax_c": 27.0,
            "rain_level": 2,
            "heat_level": 1,
            "danger": 2,
            "dominant": "rain",
            "classe_trajet": 2,
            "score": 4,
            "niveau": "orange",
            "raison": "pluie",
            "data_status": "DATA_AVAILABLE",
            "computed_at": "2026-11-30T06:00:00+00:00",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 25.0,
            "heat_p80": 30.0,
            "heat_p90": 35.0,
        },
        # Tamorot (MA-01-151-0323) : DATA_INSUFFICIENT (seuils pluie manquants -> jamais score 0)
        {
            "commune_code": "MA-01-151-0323",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": None,
            "tmax_c": 34.0,
            "rain_level": None,
            "heat_level": 2,
            "danger": None,
            "dominant": None,
            "classe_trajet": 3,
            "score": None,
            "niveau": None,
            "raison": "seuils_pluie_manquants",
            "data_status": "DATA_INSUFFICIENT",
            "computed_at": "2026-11-30T06:00:00+00:00",
            "rain_p65": None,
            "rain_p80": None,
            "rain_p90": None,
            "heat_p65": 25.0,
            "heat_p80": 30.0,
            "heat_p90": 35.0,
        },
        # Al Hoceïma (MA-01-051-0101) : DATA_UNAVAILABLE
        {
            "commune_code": "MA-01-051-0101",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": None,
            "tmax_c": None,
            "rain_level": None,
            "heat_level": None,
            "danger": None,
            "dominant": None,
            "classe_trajet": 1,
            "score": None,
            "niveau": None,
            "raison": "meteo_indisponible",
            "data_status": "DATA_UNAVAILABLE",
            "computed_at": "2026-11-30T06:00:00+00:00",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 25.0,
            "heat_p80": 30.0,
            "heat_p90": 35.0,
        },
    ]


class WeatherAnalyticsTests(unittest.TestCase):
    def test_dataframe_kpis_preserve_nulls_and_exact_averages(self):
        ds = wdl.build_weather_gis_dataset(raw_records=_rich_records(), source_status="CONNECTED")
        df = build_date_commune_dataframe(ds, "2026-12-01")

        self.assertEqual(len(df), 146)
        kpis = compute_weather_kpis(ds, df, "2026-12-01")

        # Moyenne pluie uniquement sur les 2 communes mesurées : (26.0 + 12.0) / 2 = 19.0
        self.assertEqual(kpis["precip_valid_count"], 2)
        self.assertEqual(kpis["avg_precip_mm"], 19.0)

        # Moyenne Tmax uniquement sur 3 communes mesurées : (23 + 27 + 34) / 3 = 28.0
        self.assertEqual(kpis["tmax_valid_count"], 3)
        self.assertEqual(kpis["avg_tmax_c"], 28.0)

        # Statuts & alertes (Tanger=6, Ksar El Kébir=4 -> 2 alertées ; Tamorot insuffisant exclus)
        self.assertEqual(kpis["available_communes"], 2)
        self.assertEqual(kpis["insufficient_communes"], 1)
        self.assertEqual(kpis["alerted_communes"], 2)

        # Dépassements seuils : P65 = Tanger (pluie), Ksar (pluie+chaleur), Tamorot (chaleur) -> 3 communes
        self.assertEqual(kpis["p65_exceedances"], 3)
        self.assertEqual(kpis["p80_exceedances"], 3)
        self.assertEqual(kpis["p90_exceedances"], 1)

        # Population rouge = uniquement population_2024 de Tanger
        tanger_pop = int(df.loc[df["commune_code"] == "MA-01-511-0100", "population_2024"].iloc[0])
        self.assertEqual(kpis["exposed_population_rouge"], tanger_pop)

    def test_kpis_empty_and_db_unavailable_never_fake_zero_averages(self):
        ds_off = wdl.build_weather_gis_dataset(raw_records=[], source_status="DB_UNAVAILABLE")
        df_off = build_date_commune_dataframe(ds_off, None)
        kpis_off = compute_weather_kpis(ds_off, df_off, None)

        self.assertEqual(kpis_off["total_communes"], 146)
        self.assertIsNone(kpis_off["avg_precip_mm"])
        self.assertIsNone(kpis_off["avg_tmax_c"])
        self.assertIsNone(kpis_off["alerted_communes"])
        self.assertIsNone(kpis_off["exposed_population_rouge"])

    def test_distributions_spatial_hotspots_comparison_and_alerts(self):
        ds = wdl.build_weather_gis_dataset(raw_records=_rich_records(), source_status="CONNECTED")
        df = build_date_commune_dataframe(ds, "2026-12-01")

        dist = compute_distributions_and_top10(df)
        self.assertEqual(len(dist["insufficient_communes"]), 1)
        self.assertEqual(dist["insufficient_communes"].iloc[0]["commune_code"], "MA-01-151-0323")
        self.assertGreaterEqual(len(dist["top10_exposed"]), 2)
        self.assertEqual(dist["top10_exposed"].iloc[0]["commune_code"], "MA-01-511-0100")

        # Figures Plotly
        self.assertIsNotNone(build_weather_timeseries_figure(ds))
        f_r, f_t = build_rain_and_temp_distribution_figures(dist)
        self.assertIsNotNone(f_r)
        self.assertIsNotNone(f_t)
        self.assertIsNotNone(build_threshold_comparison_figure(dist))
        self.assertIsNotNone(build_top10_exposed_figure(dist["top10_exposed"]))
        self.assertIsNotNone(build_combined_score_distribution_figure(dist))

        # Spatial ABHL & hotspots
        sp = compute_spatial_hotspots_and_territorial_summary(df)
        self.assertGreater(sp["flood_overlap_count"], 0)
        self.assertFalse(sp["by_province"].empty)
        self.assertFalse(sp["by_milieu"].empty)
        self.assertGreaterEqual(len(sp["hotspots"]), 2)

        # Comparaison 2-5 communes
        comp = build_commune_comparison_table(df, ["MA-01-511-0100", "MA-01-331-0103", "MA-01-151-0323"])
        self.assertEqual(len(comp), 3)
        self.assertIsNotNone(build_commune_comparison_figure(comp))

        # Centre d'alertes
        alerts = build_alert_center_rows(df, "2026-12-01")
        self.assertFalse(alerts.empty)
        self.assertIn("Pluie", alerts["phénomène"].tolist())
        self.assertIn("Chaleur", alerts["phénomène"].tolist())

    def test_table_filter_csv_quality_and_pdf_generation(self):
        ds = wdl.build_weather_gis_dataset(raw_records=_rich_records(), source_status="CONNECTED")
        df = build_date_commune_dataframe(ds, "2026-12-01")
        dist = compute_distributions_and_top10(df)
        kpis = compute_weather_kpis(ds, df, "2026-12-01")
        sp = compute_spatial_hotspots_and_territorial_summary(df)
        quality = compute_data_quality_summary(ds, df, "2026-12-01")

        self.assertEqual(quality["source_status"], "CONNECTED")
        self.assertEqual(quality["covered_communes"], 4)
        self.assertEqual(quality["data_available"], 2)
        self.assertEqual(quality["data_insufficient"], 1)

        filtered = filter_and_sort_communes_df(df, search_text="Tanger", data_status="DATA_AVAILABLE")
        self.assertTrue((filtered["commune_code"] == "MA-01-511-0100").any())

        # Vérifie que l'export CSV laisse NULL vide pour Tamorot (pas de 0 fabriqué)
        tamo_df = filter_and_sort_communes_df(df, search_text="Tamorot")
        csv_text = commune_dataframe_to_csv_bytes(tamo_df).decode("utf-8-sig")
        self.assertIn("MA-01-151-0323", csv_text)
        self.assertIn(",,", csv_text)

        # Rapport PDF valide avec données et en mode hors-ligne
        pdf_bytes = generate_weather_pdf_report(
            dataset=ds,
            df_date=df,
            kpis=kpis,
            distributions=dist,
            spatial_summary=sp,
            quality=quality,
            selected_date="2026-12-01",
        )
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_bytes), 5000)

        ds_off = wdl.build_weather_gis_dataset(raw_records=[], source_status="DB_UNAVAILABLE")
        df_off = build_date_commune_dataframe(ds_off, None)
        pdf_off = generate_weather_pdf_report(
            dataset=ds_off,
            df_date=df_off,
            kpis=compute_weather_kpis(ds_off, df_off, None),
            distributions=compute_distributions_and_top10(df_off),
            spatial_summary=compute_spatial_hotspots_and_territorial_summary(df_off),
            quality=compute_data_quality_summary(ds_off, df_off, None),
            selected_date=None,
        )
        self.assertTrue(pdf_off.startswith(b"%PDF-"))

    def test_render_analytical_and_detailed_modes_smoke(self):
        ds = wdl.build_weather_gis_dataset(raw_records=_rich_records(), source_status="CONNECTED")
        for mode in ("operational", "analytical", "detailed"):
            st.session_state["wm_pending_analysis_mode"] = mode
            with (
                patch("pages.weather_map.render_map"),
                patch("pages.weather_map.st.plotly_chart"),
                patch("pages.weather_map.st.download_button"),
            ):
                render_weather_vulnerability_map(dataset=ds)
        # Restaurer le mode opérationnel par défaut
        st.session_state["wm_pending_analysis_mode"] = "operational"

    def test_separated_weather_scores_prevent_false_winter_heat_alerts(self):
        records = [
            {
                "commune_code": "MA-01-331-0103",
                "forecast_issued_on": "2026-12-08",
                "target_date": "2026-12-08",
                "precip_mm": 0.0,
                "tmax_c": 21.0,
                "rain_level": 0,
                "heat_level": 3,
                "danger": 3,
                "dominant": "heat",
                "classe_trajet": 1,
                "score": 3,
                "niveau": "orange",
                "rain_danger_score": 0,
                "heat_danger_score": 0,
                "rain_status": "DATA_AVAILABLE",
                "heat_status": "DATA_AVAILABLE",
                "score_global": 0.0,
                "niveau_global": "vert",
                "raison": "chaleur",
                "data_status": "DATA_AVAILABLE",
                "rain_p65": 5.0,
                "rain_p80": 10.0,
                "rain_p90": 20.0,
                "heat_p65": 19.0,
                "heat_p80": 20.0,
                "heat_p90": 20.8,
                "ann_heat_p80": 29.0,
                "ann_heat_p90": 32.2,
                "ann_heat_p95": 35.0,
            }
        ]
        ds = wdl.build_weather_gis_dataset(raw_records=records, source_status="CONNECTED")
        df = build_date_commune_dataframe(ds, "2026-12-08")
        kpis = compute_weather_kpis(ds, df, "2026-12-08")
        alerts = build_alert_center_rows(df, "2026-12-08")
        self.assertEqual(kpis["heat_p80_exceedances"], 0)
        self.assertEqual(kpis["alerted_communes"], 0)
        self.assertTrue(alerts.empty)


if __name__ == "__main__":
    unittest.main()
