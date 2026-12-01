import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from components.kpi_card import kpi_card  # noqa: E402
from components.sidebar import DASHBOARDS, NAVIGATION_ICON_SVGS  # noqa: E402
from components.states import unavailable_state  # noqa: E402
from config.settings import APP_TITLE, REGION_NAME  # noqa: E402
from config.theme import APP_CSS, COLORS, THEME  # noqa: E402
from wellnest_theme import WELLNEST_CSS, WELLNEST_PALETTE  # noqa: E402


class AppComponentTests(unittest.TestCase):
    def test_theme_has_centralized_primary_colors(self):
        expected = {
            "navy": WELLNEST_PALETTE["navy"],
            "navy_dark": WELLNEST_PALETTE["navy_soft"],
            "aqua": WELLNEST_PALETTE["aqua"],
            "light_aqua": WELLNEST_PALETTE["light_aqua"],
            "turquoise": WELLNEST_PALETTE["aqua_deep"],
            "blue": "#2878B5",
            "background": WELLNEST_PALETTE["page_bg"],
            "surface": WELLNEST_PALETTE["surface"],
            "text": WELLNEST_PALETTE["text"],
            "text_muted": WELLNEST_PALETTE["text_muted"],
            "border": WELLNEST_PALETTE["border"],
            "green": "#27966F",
            "orange": "#E5A13A",
            "red": "#CE5252",
            "grey": WELLNEST_PALETTE["border"],
        }
        for name, value in expected.items():
            self.assertEqual(getattr(THEME, name), value)
        self.assertIn("--wn-navy", APP_CSS)
        self.assertIn("--wn-aqua", APP_CSS)
        self.assertIn("Plus Jakarta Sans", WELLNEST_CSS)

    def test_milieu_colors_exist_for_three_categories(self):
        self.assertEqual(COLORS["milieu"], {
            "Urbain": WELLNEST_PALETTE["navy"],
            "Mixte": WELLNEST_PALETTE["aqua_deep"],
            "Rural": WELLNEST_PALETTE["aqua"],
        })
        self.assertEqual(COLORS["risk_milieu"], {
            "Urbain": WELLNEST_PALETTE["navy"],
            "Mixte": WELLNEST_PALETTE["aqua_deep"],
            "Rural": WELLNEST_PALETTE["aqua"],
            "Non assigné": "#94A3B8",
        })
        self.assertIn("#EAEEF1", APP_CSS)
        self.assertIn("#1E3A52", APP_CSS)
        self.assertIn("#8BE3E0", APP_CSS)
        self.assertIn("#D9F5F3", APP_CSS)
        self.assertIn(".tta-sidebar-navy-card", APP_CSS)
        self.assertIn('[data-baseweb="tab"]', APP_CSS)
        self.assertIn('header[data-testid="stHeader"]', APP_CSS)
        self.assertIn('[data-testid="stToolbar"]', APP_CSS)
        self.assertIn('[data-testid="stDecoration"]', APP_CSS)
        self.assertIn("#MainMenu", APP_CSS)
        self.assertIn('[data-testid="collapsedControl"]', APP_CSS)
        self.assertIn('button[aria-label="Expand sidebar"]', APP_CSS)
        self.assertIn('[data-stale="true"]', APP_CSS)

    def test_facility_colors_do_not_represent_risk(self):
        self.assertIn("hospital", COLORS["facility"])
        self.assertIn("pharmacy", COLORS["facility"])
        self.assertNotIn("low_risk", COLORS)
        self.assertNotIn("high_risk", COLORS)

    def test_sidebar_lists_exactly_seven_dashboards(self):
        self.assertEqual(len(DASHBOARDS), 7)
        self.assertEqual(len(NAVIGATION_ICON_SVGS), 7)
        self.assertTrue(
            all("<svg " in icon for icon in NAVIGATION_ICON_SVGS.values())
        )
        labels = [label for label, _ in DASHBOARDS]
        self.assertEqual(
            labels,
            [
                "Overview Dashboard",
                "Interactive Risk Map",
                "Commune Ranking",
                "Commune Details",
                "Trends & Historical Analysis",
                "Alerts & Priority Areas",
                "System Monitoring",
            ],
        )

    def test_application_identity_is_centralized(self):
        self.assertEqual(APP_TITLE, "TTA Health Access Risk")
        self.assertIn("Tanger", REGION_NAME)

    def test_component_imports_are_available(self):
        self.assertTrue(callable(kpi_card))
        self.assertTrue(callable(unavailable_state))

    def test_kpi_card_keeps_missing_values_explicit(self):
        with patch("components.kpi_card.st.markdown") as render:
            kpi_card("Population 2024", None, unit="habitants")

        markup = render.call_args.args[0]
        self.assertIn("Données non disponibles", markup)
        self.assertIn("tta-kpi-icon", markup)
        self.assertNotIn("habitants", markup)


if __name__ == "__main__":
    unittest.main()
