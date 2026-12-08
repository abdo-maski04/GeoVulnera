"""Tests du module SIG Météo & Vulnérabilité (intégrité données réelles, cartes, UI)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import weather_data_loader as wdl  # noqa: E402
from pages.weather_map import (  # noqa: E402
    build_dark_legend_html,
    build_weather_folium_map,
    render_weather_vulnerability_map,
)


def _sample_records() -> list[dict]:
    return [
        # Commune 1 (Tanger) : DATA_AVAILABLE, score 3 (orange), pluie 25 mm, tmax 18 -> 21 (+3 °C)
        {
            "commune_code": "MA-01-511-0100",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-11-30",
            "precip_mm": 0.0,
            "tmax_c": 18.0,
            "rain_level": 0,
            "heat_level": 0,
            "danger": 0,
            "dominant": "none",
            "classe_trajet": 1,
            "score": 0,
            "niveau": "vert",
            "raison": "eloignement",
            "data_status": "DATA_AVAILABLE",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 24.0,
            "heat_p80": 28.0,
            "heat_p90": 32.0,
        },
        {
            "commune_code": "MA-01-511-0100",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": 25.0,
            "tmax_c": 21.0,
            "rain_level": 3,
            "heat_level": 0,
            "danger": 3,
            "dominant": "rain",
            "classe_trajet": 1,
            "score": 3,
            "niveau": "orange",
            "raison": "pluie",
            "data_status": "DATA_AVAILABLE",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 24.0,
            "heat_p80": 28.0,
            "heat_p90": 32.0,
        },
        # Commune 2 (Tamorot) : DATA_INSUFFICIENT (seuils pluie NULL) -> jamais vert/0 !
        {
            "commune_code": "MA-01-151-0323",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": 0.0,
            "tmax_c": 34.0,
            "rain_level": None,
            "heat_level": 3,
            "danger": None,
            "dominant": None,
            "classe_trajet": 3,
            "score": None,
            "niveau": None,
            "raison": None,
            "data_status": "DATA_INSUFFICIENT",
            "rain_p65": None,
            "rain_p80": None,
            "rain_p90": None,
            "heat_p65": 24.0,
            "heat_p80": 28.0,
            "heat_p90": 32.0,
        },
        # Commune 3 (Al Hoceima) : DATA_UNAVAILABLE (NULLs météo)
        {
            "commune_code": "MA-01-051-0101",
            "forecast_issued_on": "2026-11-30",
            "target_date": "2026-12-01",
            "precip_mm": float("nan"),
            "tmax_c": None,
            "rain_level": None,
            "heat_level": None,
            "danger": None,
            "dominant": None,
            "classe_trajet": 1,
            "score": None,
            "niveau": None,
            "raison": None,
            "data_status": "DATA_UNAVAILABLE",
            "rain_p65": 5.0,
            "rain_p80": 10.0,
            "rain_p90": 20.0,
            "heat_p65": 24.0,
            "heat_p80": 28.0,
            "heat_p90": 32.0,
        },
    ]


class WeatherGisTests(unittest.TestCase):
    def test_empty_or_missing_postgres_keeps_146_communes_grey_and_disables_openmeteo(self):
        ds = wdl.build_weather_gis_dataset(raw_records=[], source_status="EMPTY")
        self.assertEqual(ds["source_status"], "EMPTY")
        self.assertEqual(ds["dates"], [])
        self.assertEqual(len(ds["communes"]), 146)

        avail = ds["layer_availability"]
        for lid in ("rain_precip", "rain_threshold", "temp_max", "temp_heat", "temp_delta_24h", "wind_speed", "wind_gusts", "combined_risk", "operational_alert"):
            self.assertFalse(avail[lid]["enabled"], f"{lid} doit être désactivé sans données")
            self.assertEqual(avail[lid]["reason"], wdl.DISABLED_LAYER_TOOLTIP)

        # La couche statique ABHL inondation reste disponible si présente sur disque
        self.assertTrue(avail["rain_flood"]["enabled"])

        gj, legend = wdl.join_weather_to_geojson(ds, None, "combined_risk")
        self.assertEqual(len(gj["features"]), 146)
        self.assertEqual(legend["counts"]["unavailable"], 146)
        self.assertTrue(
            all(feat["properties"]["_fill_color"] == wdl.UNAVAILABLE_COLOR for feat in gj["features"])
        )

    def test_missing_columns_nulls_and_unavailable_thresholds_never_become_green_or_zero(self):
        null_only = [
            {"commune_code": "MA-01-511-0100", "target_date": "2026-12-01", "precip_mm": None, "tmax_c": float("nan")},
        ]
        ds_null = wdl.build_weather_gis_dataset(raw_records=null_only, source_status="CONNECTED")
        self.assertFalse(ds_null["layer_availability"]["rain_precip"]["enabled"])
        self.assertFalse(ds_null["layer_availability"]["temp_max"]["enabled"])
        self.assertFalse(ds_null["layer_availability"]["wind_speed"]["enabled"])
        self.assertFalse(ds_null["layer_availability"]["combined_risk"]["enabled"])

        ds = wdl.build_weather_gis_dataset(raw_records=_sample_records(), source_status="CONNECTED")
        # Tamorot a rain_p* NULL -> gris neutre sur rain_threshold & combined_risk, jamais #22C55E
        gj_thr, _ = wdl.join_weather_to_geojson(ds, "2026-12-01", "rain_threshold")
        by_code = {f["properties"]["commune_code"]: f["properties"] for f in gj_thr["features"]}
        self.assertEqual(by_code["MA-01-151-0323"]["_fill_color"], wdl.UNAVAILABLE_COLOR)
        self.assertEqual(by_code["MA-01-151-0323"]["_display_val"], "Seuil pluie non mesurable")

        gj_risk, _ = wdl.join_weather_to_geojson(ds, "2026-12-01", "combined_risk")
        by_code_risk = {f["properties"]["commune_code"]: f["properties"] for f in gj_risk["features"]}
        # Couleur du score affiché 0-100 (D-021) : Tanger (M = 1, 5,8 min) = 61,6/100
        # -> orange de la palette de l'interface (#E5A13A), plus l'ancien orange vif.
        self.assertEqual(by_code_risk["MA-01-511-0100"]["_fill_color"], "#E5A13A")
        self.assertEqual(by_code_risk["MA-01-151-0323"]["_fill_color"], wdl.UNAVAILABLE_COLOR)
        self.assertEqual(by_code_risk["MA-01-051-0101"]["_fill_color"], wdl.UNAVAILABLE_COLOR)
        # Les 143 autres communes non présentes dans l'échantillon restent gris neutre
        other_codes = [
            code
            for code in by_code_risk
            if code not in {"MA-01-511-0100", "MA-01-151-0323", "MA-01-051-0101"}
        ]
        self.assertEqual(len(other_codes), 143)
        self.assertTrue(all(by_code_risk[c]["_fill_color"] == wdl.UNAVAILABLE_COLOR for c in other_codes))

    def test_commune_code_join_ignores_mismatched_name_fr(self):
        # La jointure doit reposer sur commune_code meme si name_fr est different ou absent
        records = [
            {
                "commune_code": "MA-01-511-0100",
                "name_fr": "NOM_DIFFERENT_HORS_REFERENTIEL",
                "target_date": "2026-12-01",
                "precip_mm": 30.0,
                "tmax_c": 22.0,
                "rain_level": 3,
                "heat_level": 0,
                "danger": 3,
                "dominant": "rain",
                "classe_trajet": 1,
                "score": 3,
                "niveau": "orange",
                "raison": "pluie",
                "data_status": "DATA_AVAILABLE",
                "rain_p65": 5.0,
                "rain_p80": 10.0,
                "rain_p90": 20.0,
                "heat_p65": 24.0,
                "heat_p80": 28.0,
                "heat_p90": 32.0,
            }
        ]
        ds = wdl.build_weather_gis_dataset(raw_records=records, source_status="CONNECTED")
        gj, _ = wdl.join_weather_to_geojson(ds, "2026-12-01", "combined_risk")
        tanger = next(f["properties"] for f in gj["features"] if f["properties"]["commune_code"] == "MA-01-511-0100")
        self.assertEqual(tanger["name_fr"], "Tanger")
        self.assertEqual(tanger["score"], 3)
        self.assertEqual(tanger["_fill_color"], "#E5A13A")  # 61,6/100 -> orange (D-021)

    def test_streamlit_apptest_weather_drawer_views_and_disabled_layers(self):
        from streamlit.testing.v1 import AppTest

        script = f"""
import sys
from unittest.mock import patch
sys.path.insert(0, {str(APP)!r})
import weather_data_loader as wdl
from pages.weather_map import render_weather_vulnerability_map

ds = wdl.build_weather_gis_dataset(raw_records=[], source_status="EMPTY")
with patch("pages.weather_map.render_map"):
    render_weather_vulnerability_map(dataset=ds)
"""
        at = AppTest.from_string(script, default_timeout=60).run()
        self.assertEqual(list(at.exception), [])

        # Accordéon replié par défaut -> 0 case ouverte tant qu'aucune section n'est ouverte
        self.assertIsNone(at.session_state["wm_open_accordion"])
        self.assertEqual(len(at.checkbox), 0)

        # Ouverture d'une seule section ("Vent & Conditions") : cases sans données désactivées
        at.button(key="wm_acc_btn_Vent & Conditions").click()
        at.run(timeout=60)
        self.assertEqual(at.session_state["wm_open_accordion"], "Vent & Conditions")
        self.assertEqual(len(at.checkbox), 2)
        self.assertTrue(all(cb.disabled for cb in at.checkbox))
        self.assertTrue(all(cb.help == wdl.DISABLED_LAYER_TOOLTIP for cb in at.checkbox))

        # Ouvrir une autre section ferme automatiquement la précédente (1 seule ouverte à la fois)
        at.button(key="wm_acc_btn_Précipitations & Pluie").click()
        at.run(timeout=60)
        self.assertEqual(at.session_state["wm_open_accordion"], "Précipitations & Pluie")
        self.assertEqual(len(at.checkbox), 3)

        # Bascule vers Carte Temperature et Carte Risque Combine
        view_radio = at.radio(key="wm_view_radio")
        view_radio.set_value(view_radio.options[1])
        at.run(timeout=60)
        self.assertEqual(list(at.exception), [])
        self.assertEqual(at.session_state["wm_view"], "temperature")

        # Clic sur Réinitialiser ferme l'accordéon et réinitialise les couches
        at.button(key="wm_btn_clear").click()
        at.run(timeout=60)
        self.assertEqual(list(at.exception), [])
        self.assertFalse(at.session_state["wm_chk_rain_flood"])
        self.assertIsNone(at.session_state["wm_open_accordion"])

    def test_weather_ui_controls_labels_and_risk_map_routing(self):
        weather_src = (APP / "pages" / "weather_map.py").read_text(encoding="utf-8")
        for expected_ui in (
            "Vue cartographique",
            "Vue analytique",
            "Alertes",
            "Précipitations & Pluie",
            "Température & Chaleur",
            "Vent & Conditions",
            "Vulnérabilité Combinée TTA",
            "Réinitialiser",
            "Risque combiné et population",
            "Tableau par province",
            "Tableau par milieu territorial",
            "Points chauds détectés",
        ):
            self.assertIn(expected_ui, weather_src)

        risk_map_src = (APP / "pages" / "risk_map.py").read_text(encoding="utf-8")
        self.assertNotIn("🌐 Vue SIG Plein Écran (Historique)", risk_map_src)
        self.assertNotIn("territorial_risk_map", risk_map_src)
        self.assertIn("Carte Météo & Vulnérabilité", risk_map_src)

    def test_palettes_commune_code_join_24h_delta_and_folium_rendering(self):
        ds = wdl.build_weather_gis_dataset(raw_records=_sample_records(), source_status="CONNECTED")
        avail = ds["layer_availability"]
        self.assertTrue(avail["rain_precip"]["enabled"])
        self.assertTrue(avail["temp_max"]["enabled"])
        self.assertTrue(avail["temp_delta_24h"]["enabled"])
        self.assertFalse(avail["wind_speed"]["enabled"])
        self.assertFalse(avail["wind_gusts"]["enabled"])

        # Variation 24h sur Tanger : 21.0 - 18.0 = +3.0 °C
        tanger_dec01 = ds["records_by_date"]["2026-12-01"]["MA-01-511-0100"]
        self.assertEqual(tanger_dec01["delta_tmax_24h"], 3.0)

        # Palette température strictement séparée de la palette pluie
        gj_temp, legend_temp = wdl.join_weather_to_geojson(ds, "2026-12-01", "temp_max")
        self.assertEqual(legend_temp["palette"], list(wdl.TEMP_WIND_PALETTE))
        by_code_t = {f["properties"]["commune_code"]: f["properties"] for f in gj_temp["features"]}
        self.assertNotEqual(by_code_t["MA-01-511-0100"]["_fill_color"], wdl.UNAVAILABLE_COLOR)
        self.assertNotIn(by_code_t["MA-01-511-0100"]["_fill_color"], wdl.RAIN_RISK_PALETTE)

        # Rendu Folium + légende sombre #0F172A + contrôles bas-gauche + opacité 0.72 + flood overlay
        fmap = build_weather_folium_map(
            gj_temp,
            legend_temp,
            aux_layers=ds["aux_layers"],
            show_flood_overlay=True,
            target_commune_code="MA-01-511-0100",
        )
        rendered = fmap.get_root().render()
        self.assertIn("#1E3A52", rendered)
        self.assertIn("tta-wx-ctrl-stack", rendered)
        self.assertIn("ttaWxResetExtent", rendered)
        self.assertIn("Température maximale", rendered)
        self.assertIn("Oued Loukkos", rendered)
        self.assertIn("fillOpacity", rendered)
        self.assertIn("0.76", rendered)

        legend_html = build_dark_legend_html(legend_temp)
        self.assertIn("#FEF3C7", legend_html)
        self.assertIn("#B91C1C", legend_html)

    def test_render_weather_vulnerability_map_smoke_empty_and_with_data(self):
        # Vérifie que la vue se rend sans exception en mode attente et avec données réelles
        ds_empty = wdl.build_weather_gis_dataset(raw_records=[], source_status="DB_UNAVAILABLE")
        with (
            patch("pages.weather_map.render_map") as mock_render_map,
            patch("pages.weather_map.st.plotly_chart"),
        ):
            render_weather_vulnerability_map(dataset=ds_empty)
            self.assertEqual(mock_render_map.call_count, 1)

        ds_data = wdl.build_weather_gis_dataset(raw_records=_sample_records(), source_status="CONNECTED")
        with (
            patch("pages.weather_map.render_map") as mock_render_map,
            patch("pages.weather_map.st.plotly_chart") as mock_chart,
        ):
            render_weather_vulnerability_map(dataset=ds_data)
            self.assertEqual(mock_render_map.call_count, 1)
            self.assertGreaterEqual(mock_chart.call_count, 1)


if __name__ == "__main__":
    unittest.main()
