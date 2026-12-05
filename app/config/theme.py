"""Thème visuel centralisé de la plateforme TTA — aligné sur Wellnest."""

from __future__ import annotations

from dataclasses import dataclass

try:
    from wellnest_theme import RISK_COLORS, WELLNEST_CSS, WELLNEST_PALETTE
except ImportError:
    from app.wellnest_theme import RISK_COLORS, WELLNEST_CSS, WELLNEST_PALETTE


@dataclass(frozen=True)
class Theme:
    navy: str = WELLNEST_PALETTE["navy"]
    navy_deep: str = WELLNEST_PALETTE["navy_deep"]
    navy_dark: str = WELLNEST_PALETTE["navy_soft"]
    teal_primary: str = WELLNEST_PALETTE["teal_primary"]
    emerald_accent: str = WELLNEST_PALETTE["emerald_accent"]
    blue: str = "#2878B5"
    turquoise: str = WELLNEST_PALETTE["aqua_deep"]
    aqua: str = WELLNEST_PALETTE["aqua"]
    light_aqua: str = WELLNEST_PALETTE["light_aqua"]
    green: str = RISK_COLORS["vert"]
    orange: str = RISK_COLORS["orange"]
    red: str = RISK_COLORS["rouge"]
    grey: str = WELLNEST_PALETTE["border"]
    background: str = WELLNEST_PALETTE["page_bg"]
    surface: str = WELLNEST_PALETTE["surface"]
    border: str = WELLNEST_PALETTE["border"]
    text: str = WELLNEST_PALETTE["text"]
    text_muted: str = WELLNEST_PALETTE["text_muted"]


THEME = Theme()

COLORS = {
    "overview_milieu": {
        "Urbain": THEME.navy,
        "Mixte": THEME.turquoise,
        "Rural": THEME.aqua,
    },
    "overview_chart": {
        "primary": THEME.navy,
        "secondary": THEME.aqua,
        "rural": THEME.turquoise,
        "amber": RISK_COLORS["orange"],
        "alert": RISK_COLORS["rouge"],
        "positive": RISK_COLORS["vert"],
    },
    "risk_milieu": {
        "Urbain": THEME.navy,
        "Mixte": THEME.turquoise,
        "Rural": THEME.aqua,
        "Non assigné": RISK_COLORS["unavailable"],
    },
    "risk_facility": {
        "hospital": RISK_COLORS["rouge"],
        "clinic": THEME.navy,
        "pharmacy": RISK_COLORS["vert"],
        "doctors": THEME.turquoise,
        "laboratory": RISK_COLORS["orange"],
        "other": THEME.text_muted,
    },
    "milieu": {
        "Urbain": THEME.navy,
        "Mixte": THEME.turquoise,
        "Rural": THEME.aqua,
    },
    "province": [
        THEME.navy,
        THEME.aqua,
        THEME.turquoise,
        THEME.navy_dark,
        THEME.green,
        THEME.orange,
        THEME.red,
        THEME.text_muted,
    ],
    "map_scale": [THEME.light_aqua, THEME.aqua, THEME.turquoise, THEME.navy],
    "facility": {
        "hospital": THEME.navy,
        "clinic": THEME.navy_dark,
        "doctors": THEME.turquoise,
        "laboratory": THEME.orange,
        "pharmacy": THEME.green,
        "physiotherapist": THEME.red,
        "healthcare_unspecified": THEME.grey,
    },
}

APP_CSS = WELLNEST_CSS
