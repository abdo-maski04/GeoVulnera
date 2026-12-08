"""Tests unitaires pour la page « Carte des risques globaux » (disponible, manquant et risk_daily vide)."""

from __future__ import annotations

import sys
import unittest
from datetime import UTC
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import global_risk_data as grd  # noqa: E402
from pages.risk_map import (  # noqa: E402
    _global_risk_fill_color,
    build_global_risk_folium_map,
    render_global_risk_map,
)


def _sample_pg_connected() -> dict:
    return {
        "pg_status": "CONNECTED",
        "error_detail": None,
        "table_counts": {
            "risk_daily": 4,
            "forecast_daily": 4,
            "thresholds": 1752,
            "weather_daily": 533338,
        },
        "archive_period": "2016-01-01 → 2025-12-31",
        "forecast_issued_on": "2026-12-01",
        "last_updated": "2026-12-01T06:10:00+00:00",
        "risk_rows": [
            # Tanger : critique rouge (score 6 = danger 3 * classe 2)
            {
                "commune_code": "MA-01-511-0100",
                "forecast_issued_on": "2026-12-01",
                "target_date": "2026-12-01",
                "precip_mm": 32.0,
                "tmax_c": 22.0,
                "rain_level": 3,
                "heat_level": 0,
                "danger": 3,
                "dominant": "rain",
                "classe_trajet": 2,
                "score": 6,
                "niveau": "rouge",
                "raison": "pluie",
                "data_status": "DATA_AVAILABLE",
                "rain_p65": 5.0,
                "rain_p80": 10.0,
                "rain_p90": 20.0,
                "heat_p65": 25.0,
                "heat_p80": 30.0,
                "heat_p90": 35.0,
            },
            # Tétouan : élevé orange (score 4)
            {
                "commune_code": "MA-01-571-0111",
                "forecast_issued_on": "2026-12-01",
                "target_date": "2026-12-01",
                "precip_mm": 0.0,
                "tmax_c": 34.0,
                "rain_level": 0,
                "heat_level": 2,
                "danger": 2,
                "dominant": "heat",
                "classe_trajet": 2,
                "score": 4,
                "niveau": "orange",
                "raison": "chaleur",
                "data_status": "DATA_AVAILABLE",
                "rain_p65": 5.0,
                "rain_p80": 10.0,
                "rain_p90": 20.0,
                "heat_p65": 25.0,
                "heat_p80": 30.0,
                "heat_p90": 35.0,
            },
            # Tamorot : DATA_INSUFFICIENT -> jamais vert / jamais score 0
            {
                "commune_code": "MA-01-151-0323",
                "forecast_issued_on": "2026-12-01",
                "target_date": "2026-12-01",
                "precip_mm": 0.0,
                "tmax_c": 24.0,
                "rain_level": None,
                "heat_level": 0,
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
                "heat_p65": 25.0,
                "heat_p80": 30.0,
                "heat_p90": 35.0,
            },
            # Al Hoceima : DATA_UNAVAILABLE
            {
                "commune_code": "MA-01-051-0101",
                "forecast_issued_on": "2026-12-01",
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
                "raison": None,
                "data_status": "DATA_UNAVAILABLE",
            },
        ],
    }


class GlobalRiskMapTests(unittest.TestCase):
    def test_access_class_rules_strictly_respected(self):
        self.assertEqual(grd.compute_access_class_from_minutes(5.0), 1)
        self.assertEqual(grd.compute_access_class_from_minutes(14.9), 1)
        self.assertEqual(grd.compute_access_class_from_minutes(15.0), 2)
        self.assertEqual(grd.compute_access_class_from_minutes(45.0), 2)
        self.assertEqual(grd.compute_access_class_from_minutes(45.1), 3)
        self.assertIsNone(grd.compute_access_class_from_minutes(None))
        self.assertIsNone(grd.compute_access_class_from_minutes(700.0))

    def test_score_global_et_population_exposee(self):
        """D-021 : score 0-100 exposé partout, population en propriété dérivée."""
        ds = grd.build_global_risk_dataset(pg_payload=_sample_pg_connected())
        df = grd.build_global_risk_table(ds, "2026-12-01")

        for colonne in ("score_global", "niveau_global", "score_source", "population_exposee"):
            self.assertIn(colonne, df.columns)

        tanger = df[df["commune_code"] == "MA-01-511-0100"].iloc[0].to_dict()
        # Pas de colonne en base dans la fixture -> repli sur le calcul à la lecture
        self.assertEqual(tanger["score_source"], "CALCULE")
        self.assertIsNotNone(tanger["score_global"])
        # Recalcul indépendant : M = 1 - (1-R)(1-H), A = (T-1)/119,2, S = 100·M·(0,60+0,40·A)
        m_meteo = 1 - (1 - tanger["rain_level"] / 3) * (1 - (tanger["heat_level"] or 0) / 3)
        a_acces = min(max((tanger["temps_min"] - 1.0) / 119.2, 0.0), 1.0)
        self.assertAlmostEqual(tanger["score_global"], round(100 * m_meteo * (0.60 + 0.40 * a_acces), 2), places=2)
        self.assertIn(tanger["niveau_global"], ("vert", "jaune", "orange", "rouge"))
        # population_exposee = population * S / 100 (jamais un facteur de S)
        self.assertEqual(
            tanger["population_exposee"],
            int(round(tanger["population_2024"] * tanger["score_global"] / 100.0)),
        )

        # Donnée insuffisante -> aucun score, aucune population exposée (jamais 0)
        tamo = df[df["commune_code"] == "MA-01-151-0323"].iloc[0].to_dict()
        self.assertTrue(pd.isna(tamo["score_global"]))
        self.assertTrue(pd.isna(tamo["population_exposee"]))

        kpis = grd.compute_global_kpis(df, grd.build_justified_alerts(df, ds["pg_status"]), ds["pg_status"])
        self.assertEqual(kpis["exposed_population"], int(df["population_exposee"].dropna().sum()))
        self.assertGreater(kpis["exposed_population"], 0)
        self.assertIsNotNone(kpis["rouge_score_count"])
    def test_connected_risk_daily_kpis_alerts_analytics_and_colors(self):
        ds = grd.build_global_risk_dataset(pg_payload=_sample_pg_connected())
        df = grd.build_global_risk_table(ds, "2026-12-01")
        alerts = grd.build_justified_alerts(df, ds["pg_status"])
        kpis = grd.compute_global_kpis(df, alerts, ds["pg_status"])
        analytics = grd.compute_global_analytics(df)

        self.assertEqual(len(df), 146)
        self.assertEqual(kpis["total_communes"], 146)
        self.assertEqual(kpis["high_critical_count"], 2)
        self.assertGreater(kpis["avg_access_min"], 0.0)
        self.assertGreater(kpis["over_45_count"], 0)

        tanger = df[df["commune_code"] == "MA-01-511-0100"].iloc[0].to_dict()
        tamo = df[df["commune_code"] == "MA-01-151-0323"].iloc[0].to_dict()
        self.assertEqual(kpis["exposed_population_rouge"], tanger["population_2024"])

        # Couleurs selon le score affiché (D-021) : Tanger = danger max + trajet court
        # => S ≈ 60/100 => ORANGE (le rouge exige plus de 75 min de trajet).
        # Gris neutre pour DATA_INSUFFICIENT (jamais vert).
        self.assertEqual(_global_risk_fill_color(tanger), grd.RISK_LEVEL_COLORS["orange"])
        self.assertEqual(_global_risk_fill_color(tamo), grd.PALETTE_DATATHON["muted"])
        self.assertNotEqual(_global_risk_fill_color(tamo), grd.RISK_LEVEL_COLORS["vert"])

        # Alertes justifiées, pilotées par le score 0-100 (D-021) :
        # Tanger (M = 1, 5,8 min) = 61,6/100 -> orange -> « Risque élevé » ;
        # Tétouan (M = 2/3) = 40,9/100 -> jaune -> « Vigilance » ;
        # aucune commune n'atteint 85/100 dans cette fixture -> pas de « Risque critique ».
        cats = set(alerts["catégorie"].tolist())
        self.assertIn("Risque élevé", cats)
        self.assertIn("Vigilance", cats)
        self.assertNotIn("Risque critique", cats)
        self.assertIn("Pluie", cats)
        self.assertIn("Chaleur", cats)
        self.assertIn("Accessibilité > 45 min", cats)

        # Explication commune
        exp_ok = grd.explain_commune_risk(tanger, "CONNECTED")
        exp_insuff = grd.explain_commune_risk(tamo, "CONNECTED")
        self.assertIn("/100 (orange)", exp_ok)
        self.assertNotIn("/9", exp_ok.split("Explication D-018")[0])
        self.assertIn("DATA_INSUFFICIENT", exp_insuff)

        # Top 10 et facteurs dominants
        self.assertEqual(len(analytics["top10"]), 2)
        self.assertEqual(analytics["top10"].iloc[0]["commune_code"], "MA-01-511-0100")
        dom_map = {r["raison"]: r["communes"] for r in analytics["dominant_factors"]}
        self.assertEqual(dom_map["Pluie"], 1)
        self.assertEqual(dom_map["Chaleur"], 1)

        # Carte Folium avec les 5 couches activées
        fmap = build_global_risk_folium_map(
            df_communes=df,
            commune_geojson=ds["geojson"],
            facilities=ds["facilities"],
            overlays=ds["overlays"],
            selected_commune_code="MA-01-511-0100",
            show_risk_layer=True,
            show_weather_layer=True,
            show_access_layer=True,
            show_facilities_layer=True,
            show_relief_hydro_layer=True,
        )
        rendered = fmap.get_root().render()
        self.assertIn("MA-01-511-0100", rendered)
        self.assertIn("#CE5252", rendered)
        self.assertIn("#E5A13A", rendered)
        self.assertIn("#94A3B8", rendered)
        self.assertIn("Risque global :", rendered)
        self.assertIn("data:image/png;base64,", rendered)
        self.assertIn("Oued Loukkos", rendered)
        self.assertIn("Zone :", rendered)

    def test_empty_risk_daily_keeps_geo_layers_and_never_fakes_zero_scores(self):
        pg_empty = {
            "pg_status": "EMPTY",
            "error_detail": None,
            "table_counts": {"risk_daily": 0, "forecast_daily": 0, "thresholds": 1752, "weather_daily": 533338},
            "archive_period": "2016-01-01 → 2025-12-31",
            "forecast_issued_on": None,
            "last_updated": None,
            "risk_rows": [],
        }
        ds = grd.build_global_risk_dataset(pg_payload=pg_empty)
        df = grd.build_global_risk_table(ds, None)
        alerts = grd.build_justified_alerts(df, ds["pg_status"])
        kpis = grd.compute_global_kpis(df, alerts, ds["pg_status"])
        analytics = grd.compute_global_analytics(df)

        self.assertEqual(len(df), 146)
        self.assertTrue(df["score"].isna().all())
        self.assertIsNone(kpis["high_critical_count"])
        self.assertIsNone(kpis["exposed_population_rouge"])
        # Les données géographiques et d'accessibilité restent disponibles
        self.assertIsNotNone(kpis["avg_access_min"])
        self.assertGreater(kpis["over_45_count"], 0)
        # Seules les alertes structurelles d'accessibilité (> 45 min) sont présentes
        self.assertFalse(alerts.empty)
        self.assertEqual(set(alerts["catégorie"]), {"Accessibilité > 45 min"})
        self.assertTrue(analytics["top10"].empty)

        fmap = build_global_risk_folium_map(
            df_communes=df,
            commune_geojson=ds["geojson"],
            facilities=ds["facilities"],
            overlays=ds["overlays"],
            show_risk_layer=True,
            show_access_layer=True,
            show_facilities_layer=True,
            show_relief_hydro_layer=True,
        )
        rendered = fmap.get_root().render()
        self.assertIn(grd.PALETTE_DATATHON["muted"], rendered)

    def test_db_unavailable_renders_page_cleanly_without_exceptions(self):
        pg_down = {
            "pg_status": "DB_UNAVAILABLE",
            "error_detail": "connection refused",
            "table_counts": {"risk_daily": 0, "forecast_daily": 0, "thresholds": 0, "weather_daily": 0},
            "archive_period": None,
            "forecast_issued_on": None,
            "last_updated": None,
            "risk_rows": [],
        }
        ds_down = grd.build_global_risk_dataset(pg_payload=pg_down)
        ds_ok = grd.build_global_risk_dataset(pg_payload=_sample_pg_connected())

        for ds in (ds_down, ds_ok):
            with (
                patch("pages.risk_map.render_map", return_value=None) as mock_map,
                patch("pages.risk_map.st.plotly_chart"),
                patch("pages.risk_map.st.dataframe"),
            ):
                render_global_risk_map(dataset=ds)
                self.assertEqual(mock_map.call_count, 1)

    def test_risk_map_selector_invariants_preserved(self):
        src = (APP / "pages" / "risk_map.py").read_text(encoding="utf-8")
        self.assertNotIn("🌐 Vue SIG Plein Écran (Historique)", src)
        self.assertNotIn("Carte 2 : Risque & Vulnérabilité Territoriale", src)
        self.assertFalse((APP / "pages" / "territorial_risk_map.py").exists())
        for label in (
            '"Carte des risques globaux"',
            '"Carte Sanitaire & Démographique"',
            '"Itinéraires vers les Hôpitaux"',
            '"Carte Météo & Vulnérabilité"',
        ):
            self.assertIn(label, src)
        self.assertIn("def render_global_risk_map(", src)
        self.assertIn("gr_btn_refresh", src)

    def test_wellnest_design_system_and_reorganized_map_pages(self):
        import tomllib

        from pages.health_map import build_health_map_legend_html, render_health_map
        from pages.leaflet_sig_builder import generate_leaflet_sig_html
        from pages.weather_map import render_weather_vulnerability_map
        from wellnest_theme import RISK_COLORS, WELLNEST_CSS, WELLNEST_PALETTE

        # 1. Config TOML & Wellnest Theme
        cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["theme"]["primaryColor"], "#1E3A52")
        self.assertEqual(cfg["theme"]["backgroundColor"], "#FAFBFC")
        self.assertEqual(cfg["theme"]["secondaryBackgroundColor"], "#FFFFFF")
        self.assertEqual(cfg["theme"]["textColor"], "#1B2B3A")
        self.assertIn("Plus Jakarta Sans", WELLNEST_CSS)
        self.assertEqual(WELLNEST_PALETTE["aqua"], "#8BE3E0")
        self.assertEqual(WELLNEST_PALETTE["light_aqua"], "#D9F5F3")
        self.assertEqual(RISK_COLORS["vert"], "#27966F")
        self.assertEqual(RISK_COLORS["rouge"], "#CE5252")

        # 2. Health Map : aucun conteneur HTML vide, légende dynamique Folium & fixture isolée
        hm_src = (APP / "pages" / "health_map.py").read_text(encoding="utf-8")
        self.assertNotIn("sig-card-container", hm_src)
        legend_html = build_health_map_legend_html(
            "Population", show_hosp=True, show_essp=False, show_pharm=True, show_clinics=False
        )
        self.assertIn("Population", legend_html)
        self.assertIn("Hôpitaux publics", legend_html)
        self.assertNotIn("Soins primaires ESSP", legend_html)

        communes = [
            {
                "commune_code": "MA-01-511-0100",
                "name_fr": "Tanger",
                "province": "Tanger-Assilah",
                "milieu": "Urbain",
                "population_2024": 1_200_000,
                "densite_hab_km2": 3200.0,
                "centroid_lat": 35.76,
                "centroid_lon": -5.80,
                "pub_hospitals": 2,
                "pub_primary_total": 6,
                "pub_csu": 6,
                "pub_csr": 0,
                "pub_dr": 0,
                "osm_pharmacies_mapped": 20,
                "osm_clinics_mapped": 5,
                "primary_care_per_10k": 1.2,
                "pharmacy_per_10k": 2.4,
            }
        ]
        geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "commune_code": "MA-01-511-0100",
                        "name_fr": "Tanger",
                        "province": "Tanger-Assilah",
                        "population_2024": 1_200_000,
                    },
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[
                            [-5.85, 35.73],
                            [-5.75, 35.73],
                            [-5.75, 35.79],
                            [-5.85, 35.79],
                            [-5.85, 35.73],
                        ]],
                    },
                }
            ],
        }
        facilities = [
            {
                "commune_code": "MA-01-511-0100",
                "name": "Hôpital Régional",
                "commune_name_official": "Tanger",
                "province": "Tanger-Assilah",
                "has_gps": True,
                "validation_status": "OFFICIAL_MINISTRY",
                "facility_tier": "PUBLIC_CORE",
                "category_code": "HOSP_RECONCILED",
                "lat": 35.76,
                "lon": -5.80,
            },
            {
                "commune_code": "MA-01-511-0100",
                "name": "Pharmacie Centrale",
                "commune_name_official": "Tanger",
                "province": "Tanger-Assilah",
                "has_gps": True,
                "validation_status": "VALIDATED",
                "facility_tier": "PRIVATE_VALID",
                "category_code": "PHARMACY",
                "lat": 35.77,
                "lon": -5.81,
            },
        ]
        with patch("pages.health_map.render_map", return_value=None) as mock_hm:
            render_health_map(communes, geojson, facilities)
            self.assertEqual(mock_hm.call_count, 1)

        # 3. Hospital Routes : mode embarqué sans panneau flottant, légende bas-gauche uniquement couches actives
        sig_html = generate_leaflet_sig_html(
            routes_geojson={"type": "FeatureCollection", "features": []},
            hospitals_geojson={"type": "FeatureCollection", "features": []},
            communes_geojson={"type": "FeatureCollection", "features": []},
            hydro_rivers_geojson={"type": "FeatureCollection", "features": []},
            hydro_basins_geojson={"type": "FeatureCollection", "features": []},
            hazards_geojson={"type": "FeatureCollection", "features": []},
            isochrones_geojson={"type": "FeatureCollection", "features": []},
            terrain_bounds=[-6.2, 34.4, -3.7, 35.9],
            active_layers={"routes": True, "communes": False, "hospitals": True, "hydro": False},
            embedded_mode=True,
        )
        self.assertIn("floating-dynamic-legend", sig_html)
        self.assertNotIn('<div id="sig-panel">', sig_html)

        hr_src = (APP / "pages" / "hospital_routes_map.py").read_text(encoding="utf-8")
        self.assertIn("expanded=False", hr_src)
        self.assertIn("Carte interactive", hr_src)
        self.assertIn("Vue 3D", hr_src)

        # 4. Weather Map : KPI « — » sans erreur en absence de données
        import weather_data_loader as wdl

        ds_empty = wdl.build_weather_gis_dataset(raw_records=[], source_status="EMPTY")
        with (
            patch("pages.weather_map.render_map"),
            patch("pages.weather_map.st.plotly_chart"),
            patch("pages.weather_map.st.markdown") as mock_md,
        ):
            render_weather_vulnerability_map(dataset=ds_empty)
            all_md = " ".join(str(c.args[0]) for c in mock_md.call_args_list if c.args)
            self.assertIn("—", all_md)

        # 5. Système d'icônes Lucide : aucun emoji dans app/, carrés pastel arrondis
        import re

        from components.icons import icon_tile, lucide_svg, title_with_icon

        tile_html = icon_tile("heart-pulse", tone="aqua")
        self.assertIn("border-radius:11px", tile_html)
        self.assertIn("#E8F8F6", tile_html)
        self.assertIn("viewBox='0 0 24 24'", lucide_svg("layout-dashboard"))
        self.assertIn("Filtres", title_with_icon("sliders-horizontal", "Filtres"))

        emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF]")
        for py_file in (APP).rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            self.assertFalse(emoji_re.search(content), f"Emoji trouvé dans {py_file}")

    def test_sanitary_prepared_data_raises_on_missing_profile_file(self):
        import tempfile

        from data_loader import get_sanitary_prepared_data

        with tempfile.TemporaryDirectory() as tmp:
            missing_profile = Path(tmp) / "missing_communes_health_profile_TTA.csv"
            with self.assertRaises(FileNotFoundError):
                get_sanitary_prepared_data(
                    profile_path=missing_profile,
                    _cache_token=("missing-profile-ci", tmp),
                )

    def test_priorite_rain_et_heat_danger_score_et_base_non_migree(self):
        """Vérifie la priorité des métriques météo séparées et la tolérance aux schémas non migrés."""
        from datetime import date, datetime
        from unittest.mock import MagicMock

        # 1. Priorité de rain_danger_score (3j=3) et heat_danger_score (plancher annuel=0)
        #    sur rain_level (0) et heat_level (3 faux positif d'hiver)
        payload = {
            "pg_status": "CONNECTED",
            "error_detail": None,
            "table_counts": {"risk_daily": 2, "forecast_daily": 2, "thresholds": 1752, "weather_daily": 533338},
            "archive_period": "2016-01-01 → 2025-12-31",
            "forecast_issued_on": "2026-12-03",
            "last_updated": "2026-12-03T06:00:00+00:00",
            "risk_rows": [
                {
                    "commune_code": "MA-01-511-0100",
                    "forecast_issued_on": "2026-12-03",
                    "target_date": "2026-12-03",
                    "precip_mm": 4.0,
                    "tmax_c": 21.0,
                    "rain_level": 0,
                    "heat_level": 3,
                    "rain_danger_score": 3,
                    "heat_danger_score": 0,
                    "rain_status": "DATA_AVAILABLE",
                    "heat_status": "DATA_AVAILABLE",
                    "danger": 3,
                    "dominant": "heat",
                    "classe_trajet": 1,
                    "score": 3,
                    "niveau": "orange",
                    "raison": "chaleur",
                    "data_status": "DATA_AVAILABLE",
                },
                # Cas estival : 24h manquante (data_status=DATA_INSUFFICIENT) mais 3j + chaleur dispos
                {
                    "commune_code": "MA-01-151-0323",
                    "forecast_issued_on": "2026-12-03",
                    "target_date": "2026-12-03",
                    "precip_mm": 0.0,
                    "tmax_c": 38.0,
                    "rain_level": None,
                    "heat_level": 3,
                    "rain_danger_score": 0,
                    "heat_danger_score": 3,
                    "rain_status": "DATA_AVAILABLE",
                    "heat_status": "DATA_AVAILABLE",
                    "danger": None,
                    "dominant": None,
                    "classe_trajet": 3,
                    "score": None,
                    "niveau": None,
                    "raison": None,
                    "data_status": "DATA_INSUFFICIENT",
                },
            ],
        }
        ds = grd.build_global_risk_dataset(pg_payload=payload)
        df = grd.build_global_risk_table(ds, "2026-12-03")
        tanger = df[df["commune_code"] == "MA-01-511-0100"].iloc[0]
        # Tanger (R=1, H=0 => M=1, T=5.8 -> 61.6)
        self.assertEqual(tanger["score_source"], "CALCULE")
        self.assertAlmostEqual(float(tanger["score_global"]), 61.61, delta=0.15)
        tamo = df[df["commune_code"] == "MA-01-151-0323"].iloc[0]
        self.assertEqual(tamo["score_source"], "CALCULE")
        self.assertEqual(float(tamo["score_global"]), 100.0)
        self.assertEqual(tamo["niveau_global"], "rouge")

        # 2. Aucun mélange d'échelle si V3 désactivé / incalculable (score_global reste NaN)
        payload_legacy_only = {
            **payload,
            "risk_rows": [{
                "commune_code": "MA-01-511-0100",
                "forecast_issued_on": "2026-12-03",
                "target_date": "2026-12-03",
                "rain_level": 2,
                "heat_level": 0,
                "danger": 2,
                "classe_trajet": 1,
                "score": 2,
                "niveau": "jaune",
                "raison": "pluie",
                "data_status": "DATA_AVAILABLE",
            }],
        }
        ds_leg = grd.build_global_risk_dataset(pg_payload=payload_legacy_only, travel_lookup={})
        df_leg = grd.build_global_risk_table(ds_leg, "2026-12-03")
        row_leg = df_leg[df_leg["commune_code"] == "MA-01-511-0100"].iloc[0]
        self.assertTrue(pd.isna(row_leg["score_global"]))
        self.assertEqual(row_leg["score_source"], "HISTORIQUE")
        self.assertEqual(row_leg["score"], 2)

        # 3. Requête PostgreSQL sur base NON MIGRÉE (sans score_global ni rain_danger_score) :
        #    ne doit jamais provoquer UndefinedColumn
        fake_cursor = MagicMock()
        fake_conn = MagicMock()
        fake_conn.__enter__.return_value = fake_conn
        fake_conn.cursor.return_value.__enter__.return_value = fake_cursor
        fake_cursor.fetchone.side_effect = [
            (1, 1, 1752, 533338, date(2016, 1, 1), date(2025, 12, 31)),
            (date(2026, 12, 3), datetime(2026, 12, 3, 6, 0, tzinfo=UTC)),
        ]
        legacy_db_cols = [
            ("commune_code",), ("forecast_issued_on",), ("target_date",),
            ("precip_mm",), ("tmax_c",), ("rain_level",), ("heat_level",),
            ("danger",), ("dominant",), ("classe_trajet",), ("score",),
            ("niveau",), ("raison",), ("data_status",), ("computed_at",),
        ]
        legacy_thr_cols = [
            ("commune_code",), ("month",), ("rain_p65",), ("rain_p80",),
            ("rain_p90",), ("heat_p65",), ("heat_p80",), ("heat_p90",), ("computed_at",),
        ]
        fake_cursor.fetchall.side_effect = [legacy_db_cols, legacy_thr_cols, []]
        with patch("src.tta_risk.db.database.get_connection", return_value=fake_conn):
            pg_out = grd.query_postgres_global_risk()
        self.assertFalse(pg_out["has_v3_columns"])
        self.assertFalse(pg_out["has_weather_metrics_columns"])
        executed_sqls = "\n".join(str(c[0][0]) for c in fake_cursor.execute.call_args_list)
        self.assertIn("NULL::numeric(5,2) AS score_global", executed_sqls)
        self.assertIn("NULL::smallint AS rain_danger_score", executed_sqls)

    def test_winter_heat_no_false_alerts_and_priority_list_reuses_score_provider(self):
        # 1. Cohérence backend/dashboard : en hiver doux (tmax 21 °C >= heat_p80=20 °C mais
        #    heat_danger_score=0 via ann_heat_p90=32.2 °C), aucune fausse alerte chaleur !
        payload = {
            "pg_status": "CONNECTED",
            "forecast_issued_on": "2026-12-08",
            "last_updated": "2026-12-08T06:00:00+00:00",
            "table_counts": {"risk_daily": 438, "forecast_daily": 438, "thresholds": 1752, "weather_daily": 533338},
            "archive_period": "2016-01-01 → 2025-12-31",
            "has_v3_columns": True,
            "has_weather_metrics_columns": True,
            "risk_rows": [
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
                    "heat_p65": 19.0,
                    "heat_p80": 20.0,
                    "heat_p90": 20.8,
                    "ann_heat_p80": 29.0,
                    "ann_heat_p90": 32.2,
                    "ann_heat_p95": 35.0,
                },
                {
                    "commune_code": "MA-01-151-0323",
                    "forecast_issued_on": "2026-12-08",
                    "target_date": "2026-12-08",
                    "precip_mm": 18.0,
                    "tmax_c": 20.0,
                    "rain_level": 2,
                    "heat_level": 0,
                    "danger": 2,
                    "dominant": "rain",
                    "classe_trajet": 3,
                    "score": 6,
                    "niveau": "rouge",
                    "rain_danger_score": 2,
                    "heat_danger_score": 0,
                    "rain_status": "DATA_AVAILABLE",
                    "heat_status": "DATA_AVAILABLE",
                    "score_global": 66.67,
                    "niveau_global": "orange",
                    "raison": "pluie",
                    "data_status": "DATA_AVAILABLE",
                },
            ],
        }
        ds = grd.build_global_risk_dataset(pg_payload=payload)
        tbl = grd.build_global_risk_table(ds, "2026-12-08")
        alerts = grd.build_justified_alerts(tbl, "CONNECTED")
        self.assertFalse((alerts["catégorie"] == "Chaleur").any())
        self.assertFalse(((alerts["commune_code"] == "MA-01-331-0103") & (alerts["catégorie"].str.contains("Risque"))).any())

        # 2. Liste des priorités : déduplique, réutilise score_provider, trie sans imputer NULL par 0
        dup_tbl = pd.concat([tbl, tbl.iloc[[0]]], ignore_index=True)
        prio = grd.build_priority_communes_table(dup_tbl)
        self.assertEqual(len(prio), 146)
        self.assertEqual(prio["commune_code"].nunique(), 146)
        self.assertEqual(prio.iloc[0]["commune_code"], "MA-01-151-0323")
        self.assertEqual(prio.iloc[0]["Rang"], 1)
        self.assertEqual(prio.iloc[0]["Score de danger pluie"], 2)
        self.assertEqual(prio.iloc[0]["Score de danger chaleur"], 0)
        # Larache doit avoir Score de danger chaleur = 0 (pas 3 hérité)
        larache = prio[prio["commune_code"] == "MA-01-331-0103"].iloc[0]
        self.assertEqual(larache["Score de danger chaleur"], 0)
        self.assertEqual(larache["Niveau de risque"], "vert")
        # Communes sans prévisions : restent après les communes scorées avec NULL conservés
        unavail = prio[prio["commune_code"] == "MA-01-511-0100"].iloc[0]
        self.assertEqual(unavail["Score global"], "—")
        self.assertTrue(pd.isna(unavail["score_val"]))
        self.assertTrue(pd.isna(unavail["Population exposée"]))

        # 3. Export CSV respecte les filtres et laisse NULL vide (pas 0)
        chef_prio = prio[prio["Province"] == "Chefchaouen"]
        csv_text = grd.priority_table_to_csv_bytes(chef_prio).decode("utf-8-sig")
        self.assertIn("MA-01-151-0323", csv_text)
        self.assertIn(",,", csv_text)

        # 4. Rendu HTML de la liste de priorités sous la carte avec toutes les colonnes demandées
        from pages.risk_map import _render_priority_list_section

        with (
            patch("pages.risk_map.st.markdown") as mock_md,
            patch("pages.risk_map.st.download_button") as mock_dl,
            patch("pages.risk_map.st.text_input", return_value=""),
            patch("pages.risk_map.st.selectbox", return_value="Tous les niveaux"),
        ):
            _render_priority_list_section(
                tbl[tbl["province"] == "Chefchaouen"],
                selected_date="2026-12-08",
                selected_province="Chefchaouen",
                selected_code="MA-01-151-0323",
            )
            self.assertEqual(mock_dl.call_count, 1)
            rendered_html = "\n".join(str(c.args[0]) for c in mock_md.call_args_list if c.args)
            for expected_col in (
                "Liste des communes prioritaires",
                "Rang",
                "Commune",
                "Province",
                "Score global",
                "Niveau de risque",
                "Score de danger pluie",
                "Score de danger chaleur",
                "Temps d'accès aux soins (minutes)",
                "Population",
                "Population exposée",
            ):
                self.assertIn(expected_col, rendered_html)


if __name__ == "__main__":
    unittest.main()
