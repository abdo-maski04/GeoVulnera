"""Système de design global Wellnest pour toute l'application GeoVulnera TTA."""

from __future__ import annotations

import html
from typing import Any

import plotly.graph_objects as go
import streamlit as st

WELLNEST_PALETTE: dict[str, str] = {
    "page_bg": "#FAFBFC",
    "surface": "#FFFFFF",
    "navy": "#1E3A52",
    "navy_deep": "#0B2235",
    "navy_soft": "#2D4F6C",
    "teal_primary": "#0D5C75",
    "emerald_accent": "#14B8A6",
    "aqua": "#8BE3E0",
    "aqua_deep": "#43A8A4",
    "light_aqua": "#D9F5F3",
    "text": "#0B2235",
    "text_muted": "#475569",
    "border": "#E2E8F0",
    "input_bg": "#F8FAFC",
}

HIGH_CONTRAST_RISK_BADGES: dict[str, tuple[str, str, str]] = {
    "rouge": ("#FEE2E2", "#B91C1C", "#FCA5A5"),
    "orange": ("#FFEDD5", "#C2410C", "#FDBA74"),
    "jaune": ("#FEF3C7", "#B45309", "#FCD34D"),
    "vert": ("#D1FAE5", "#065F46", "#6EE7B7"),
    "unavailable": ("#F1F5F9", "#475569", "#CBD5E1"),
}

RISK_COLORS: dict[str, str] = {
    "vert": "#27966F",
    "jaune": "#FACC15",
    "orange": "#E5A13A",
    "rouge": "#CE5252",
    "unavailable": "#94A3B8",
}

STATUS_BADGE_STYLES: dict[str, tuple[str, str, str]] = {
    "available": ("#DCFCE7", "#15803D", "#86EFAC"),
    "confirmed": ("#D9F5F3", "#15803D", "#8BE3E0"),
    "unavailable": ("#FEE2E2", "#B91C1C", "#FECACA"),
    "cancelled": ("#F1F5F9", "#64748B", "#E2E8F0"),
    "missing": ("#F1F5F9", "#64748B", "#E2E8F0"),
    "pending": ("#E0EDF5", "#1E3A52", "#BFD5E4"),
}

WELLNEST_FONT_STACK = (
    '"Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
)
PLUS_JAKARTA_IMPORT = (
    "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:"
    "wght@400;500;600;700;800&display=swap"
)

WELLNEST_CSS = f"""
<style>
@import url('{PLUS_JAKARTA_IMPORT}');

:root {{
    --tta-header-height: 3.75rem;
    --wn-bg: {WELLNEST_PALETTE['page_bg']};
    --wn-surface: {WELLNEST_PALETTE['surface']};
    --wn-navy: {WELLNEST_PALETTE['navy']};
    --wn-navy-deep: {WELLNEST_PALETTE['navy_deep']};
    --wn-navy-soft: {WELLNEST_PALETTE['navy_soft']};
    --wn-teal: {WELLNEST_PALETTE['teal_primary']};
    --wn-emerald: {WELLNEST_PALETTE['emerald_accent']};
    --wn-aqua: {WELLNEST_PALETTE['aqua']};
    --wn-aqua-deep: {WELLNEST_PALETTE['aqua_deep']};
    --wn-light-aqua: {WELLNEST_PALETTE['light_aqua']};
    --wn-text: {WELLNEST_PALETTE['text']};
    --wn-muted: {WELLNEST_PALETTE['text_muted']};
    --wn-border: {WELLNEST_PALETTE['border']};
    --wn-input-bg: {WELLNEST_PALETTE['input_bg']};
    --wn-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    --wn-shadow-sm: 0 2px 10px rgba(15, 23, 42, 0.04);

    /* Alias de compatibilité internes */
    --tta-navy: var(--wn-navy);
    --tta-navy-secondary: var(--wn-navy-soft);
    --tta-blue: #2878B5;
    --tta-turquoise: var(--wn-aqua-deep);
    --tta-green: {RISK_COLORS['vert']};
    --tta-orange: {RISK_COLORS['orange']};
    --tta-red: {RISK_COLORS['rouge']};
    --tta-grey: var(--wn-border);
    --tta-background: var(--wn-bg);
    --tta-surface: var(--wn-surface);
    --tta-border: var(--wn-border);
    --tta-text: var(--wn-text);
    --tta-text-muted: var(--wn-muted);
    --tta-card-shadow: var(--wn-shadow);
}}

html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
    font-family: {WELLNEST_FONT_STACK} !important;
    background: var(--wn-bg) !important;
    color: var(--wn-text);
}}

h1, h2, h3, h4 {{
    font-family: {WELLNEST_FONT_STACK} !important;
    font-weight: 700 !important;
    color: var(--wn-text) !important;
    letter-spacing: -0.015em;
}}

p, li, span, div, label, input, select, textarea, button {{
    font-family: {WELLNEST_FONT_STACK};
}}

[data-testid="stMainBlockContainer"],
.block-container {{
    width: 100% !important;
    max-width: 100% !important;
    box-sizing: border-box !important;
    padding: 0.75rem clamp(0.85rem, 2.2vw, 1.5rem) 1.5rem !important;
    margin-top: 0 !important;
}}

header[data-testid="stHeader"] {{
    height: auto !important;
    min-height: 0 !important;
    background: transparent !important;
    overflow: visible !important;
    pointer-events: none !important;
    z-index: 999990 !important;
}}

[data-testid="stToolbar"] {{
    display: flex !important;
    visibility: visible !important;
    background: transparent !important;
    height: auto !important;
    pointer-events: none !important;
    z-index: 999999 !important;
}}

[data-testid="stToolbarActions"],
[data-testid="stAppDeployButton"],
[data-testid="stMainMenu"],
[data-testid="stStatusWidget"],
[data-testid="stDecoration"],
#MainMenu {{
    display: none !important;
}}

[data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(style),
[data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(.tta-overview) {{
    display: none !important;
}}

div[data-stale="true"],
.stApp [data-stale="true"] {{
    opacity: 1 !important;
    filter: none !important;
    transition: none !important;
}}

/* ---------------- Sidebar Wellnest (fond blanc, pilule aqua, carte navy) ---------------- */
[data-testid="stSidebar"] {{
    background: var(--wn-surface) !important;
    border-right: 1px solid var(--wn-border) !important;
}}
[data-testid="stSidebar"][aria-expanded="true"],
[data-testid="stSidebar"][data-collapsed="false"] {{
    width: 248px !important;
    min-width: 248px !important;
    max-width: 248px !important;
}}
[data-testid="stSidebar"][aria-expanded="false"],
[data-testid="stSidebar"][data-collapsed="true"] {{
    width: 0 !important;
    min-width: 0 !important;
    max-width: 0 !important;
}}
[data-testid="stSidebarContent"] {{
    padding-top: 0.35rem !important;
}}
[data-testid="stSidebar"] [data-testid="stSidebarNav"] {{
    display: none !important;
}}
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"]:has(.tta-sidebar-navy-card) {{
    min-height: calc(100vh - 36px);
}}
[data-testid="stSidebar"] .st-key-tta-sidebar-brand {{
    padding: 4px 4px 2px !important;
    margin: 0 !important;
}}
[data-testid="stSidebar"] [data-testid="stImage"] {{
    margin: 0 !important;
}}
[data-testid="stSidebar"] [data-testid="stImage"] img {{
    max-height: 46px;
    object-fit: contain;
    object-position: left center;
}}
[data-testid="stSidebar"] .tta-sidebar-divider {{
    height: 1px;
    margin: 8px 4px 12px;
    background: var(--wn-border);
}}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {{
    gap: 5px !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label {{
    display: flex;
    align-items: center;
    min-height: 40px;
    margin: 0 !important;
    padding: 9px 13px !important;
    border: 0 !important;
    border-radius: 12px !important;
    background: transparent !important;
    color: var(--wn-muted) !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    transition: background-color 140ms ease, color 140ms ease;
    cursor: pointer;
}}
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child,
[data-testid="stSidebar"] [role="radiogroup"] input[type="radio"],
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child {{
    display: none !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label > div:nth-child(2) {{
    display: flex;
    align-items: center;
    gap: 10px;
}}
[data-testid="stSidebar"] [role="radiogroup"] label img {{
    width: 17px;
    height: 17px;
    flex: 0 0 17px;
    opacity: 0.72;
}}
[data-testid="stSidebar"] [role="radiogroup"] label :is(span, p, div) {{
    color: var(--wn-muted) !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {{
    background: var(--wn-light-aqua) !important;
    color: var(--wn-navy) !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label:hover :is(span, p, div) {{
    color: var(--wn-navy) !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {{
    background: var(--wn-aqua) !important;
    color: var(--wn-navy) !important;
    font-weight: 700 !important;
    box-shadow: 0 3px 10px rgba(139, 227, 224, 0.35) !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) :is(span, p, div) {{
    color: var(--wn-navy) !important;
    font-weight: 700 !important;
}}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) img {{
    opacity: 1 !important;
    filter: brightness(0) saturate(100%) invert(18%) sepia(32%) saturate(1100%) hue-rotate(168deg) brightness(92%) contrast(92%) !important;
}}

.tta-sidebar-navy-card {{
    margin: 18px 2px 6px !important;
    padding: 14px 13px !important;
    background: var(--wn-navy) !important;
    border-radius: 16px !important;
    color: #FFFFFF !important;
    box-shadow: 0 8px 20px rgba(30, 58, 82, 0.18);
}}
.tta-sidebar-navy-label {{
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: rgba(255, 255, 255, 0.7);
    margin-bottom: 4px;
}}
.tta-sidebar-navy-value {{
    font-size: 13px;
    font-weight: 700;
    color: #FFFFFF;
    margin-bottom: 8px;
    line-height: 1.3;
}}
.tta-sidebar-navy-meta {{
    font-size: 11px;
    color: #D9F5F3;
    margin-bottom: 10px;
}}
.st-key-sidebar_navy_action button {{
    background: #FFFFFF !important;
    color: var(--wn-navy) !important;
    border: none !important;
    border-radius: 10px !important;
    font-size: 12px !important;
    font-weight: 700 !important;
    min-height: 32px !important;
    padding: 4px 10px !important;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.12) !important;
}}
.st-key-sidebar_navy_action button:hover {{
    background: var(--wn-light-aqua) !important;
    color: var(--wn-navy) !important;
}}
.tta-sidebar-bottom-footer {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: 8px;
    padding: 4px 6px;
    color: var(--wn-muted) !important;
    font-size: 11px;
}}
.tta-settings-icon svg {{
    width: 15px;
    height: 15px;
    stroke: var(--wn-muted);
}}

[data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"] {{
    display: flex !important;
    visibility: visible !important;
    opacity: 1 !important;
    pointer-events: auto !important;
    z-index: 999999 !important;
}}

[data-testid="stExpandSidebarButton"] button,
[data-testid="stSidebarCollapseButton"] button,
[data-testid="collapsedControl"] button,
[data-testid="stSidebarCollapsedControl"] button,
button[aria-label="Expand sidebar"],
button[aria-label="Collapse sidebar"],
button[aria-label="Open sidebar"],
button[aria-label="Close sidebar"] {{
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    border-radius: 8px !important;
    background: #FFFFFF !important;
    color: #0B2235 !important;
    border: 1px solid #CBD5E1 !important;
    padding: 0 !important;
    width: 38px !important;
    min-width: 38px !important;
    height: 38px !important;
    min-height: 38px !important;
    pointer-events: auto !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06) !important;
}}
[data-testid="stExpandSidebarButton"] svg,
[data-testid="stSidebarCollapseButton"] svg,
[data-testid="collapsedControl"] svg,
[data-testid="stSidebarCollapsedControl"] svg {{
    color: #0B2235 !important;
    stroke: #0B2235 !important;
    fill: none !important;
}}

/* ---------------- En-tête global & Page Headers ---------------- */
.st-key-tta-global-header {{
    box-sizing: border-box;
    width: 100%;
    margin: 0 0 10px 0 !important;
    padding: 0.55rem 1.15rem !important;
    background: var(--wn-surface);
    border: 1px solid var(--wn-border);
    border-radius: 12px;
    box-shadow: var(--wn-shadow-sm);
}}
.st-key-tta-global-header [data-testid="stImage"] {{
    margin: 0 !important;
}}
.st-key-tta-global-header [data-testid="stImage"] img {{
    width: clamp(8rem, 14vw, 11rem) !important;
    max-height: 2.3rem;
    object-fit: contain;
    object-position: left center;
}}
.tta-header-breadcrumb {{
    display: none;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 600;
    color: #475569;
    white-space: nowrap;
}}
.tta-header-breadcrumb strong {{
    color: #0B2235;
    font-weight: 700;
}}
body:has([data-testid="stSidebar"][aria-expanded="true"]) .st-key-tta-global-header .tta-header-brand-logo {{
    display: none !important;
}}
body:has([data-testid="stSidebar"][aria-expanded="true"]) .st-key-tta-global-header .tta-header-breadcrumb {{
    display: inline-flex !important;
}}
.st-key-tta-global-header [data-testid="stPopover"] button {{
    width: 38px !important;
    min-width: 38px !important;
    max-width: 38px !important;
    height: 38px !important;
    min-height: 38px !important;
    padding: 0 !important;
    background-color: #FFFFFF !important;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='%230B2235' stroke-width='2.25' stroke-linecap='round'%3E%3Cline x1='4' y1='6' x2='20' y2='6'/%3E%3Cline x1='4' y1='12' x2='20' y2='12'/%3E%3Cline x1='4' y1='18' x2='20' y2='18'/%3E%3C/svg%3E") !important;
    background-repeat: no-repeat !important;
    background-position: center !important;
    background-size: 18px 18px !important;
    color: transparent !important;
    font-size: 0 !important;
    border: 1px solid #CBD5E1 !important;
    border-radius: 8px !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04) !important;
}}
.st-key-tta-global-header [data-testid="stPopover"] button:hover {{
    background-color: #F8FAFC !important;
    border-color: #0D5C75 !important;
}}
.st-key-tta-global-header [data-testid="stPopover"] button > * {{
    display: none !important;
}}
.tta-global-header-region {{
    color: var(--wn-navy);
    font-size: clamp(0.78rem, 1vw, 0.9rem);
    font-weight: 700;
    text-align: center;
}}
.tta-global-header-page {{
    color: var(--wn-muted);
    font-size: clamp(0.78rem, 1vw, 0.88rem);
    font-weight: 600;
    text-align: right;
}}
.tta-global-header-pill {{
    display: inline-flex;
    align-items: center;
    padding: 5px 13px;
    border-radius: 999px;
    font-size: 12.5px;
    font-weight: 700;
    white-space: nowrap;
}}
.tta-global-header-pill-region {{
    background: var(--wn-light-aqua);
    color: var(--wn-navy);
    border: 1px solid rgba(67, 168, 164, 0.32);
}}
.tta-global-header-pill-page {{
    background: var(--wn-teal);
    color: #FFFFFF;
}}
.tta-evolution-summary-card {{
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 4px 2px;
}}
.tta-evolution-metric-label {{
    font-size: 11px;
    font-weight: 600;
    color: var(--wn-muted);
    white-space: nowrap;
    margin-bottom: 2px;
}}
.tta-evolution-metric-value {{
    font-size: 20px;
    font-weight: 800;
    color: var(--wn-navy);
    line-height: 1.15;
    letter-spacing: -0.02em;
    white-space: nowrap;
}}

.tta-header {{
    display: flex;
    align-items: center;
    gap: 14px;
    background: var(--wn-surface);
    border: 1px solid var(--wn-border);
    border-radius: 16px;
    padding: 16px 20px;
    margin-bottom: 14px;
    box-shadow: var(--wn-shadow);
}}
.tta-header-icon {{
    display: inline-flex;
    flex: 0 0 44px;
    width: 44px;
    height: 44px;
    align-items: center;
    justify-content: center;
    border-radius: 12px;
    background: var(--wn-light-aqua);
    color: var(--wn-navy);
}}
.tta-header-icon svg {{
    stroke: var(--wn-navy) !important;
}}
.tta-header-content h1 {{
    color: var(--wn-text) !important;
    font-size: 22px;
    font-weight: 700;
    line-height: 1.25;
    margin: 0 0 3px;
}}
.tta-header-content p {{
    color: var(--wn-muted);
    font-size: 13px;
    font-weight: 500;
    margin: 0;
}}
.tta-header-update {{
    color: var(--wn-muted);
    font-size: 11px;
    margin-top: 5px;
}}

/* ---------------- Cartes & Conteneurs (12px radius, ombre douce) ---------------- */
.tta-card,
.wellnest-card,
[data-testid="stVerticalBlockBorderWrapper"] {{
    background: var(--wn-surface) !important;
    border: 1px solid var(--wn-border) !important;
    border-radius: 12px !important;
    box-shadow: var(--wn-shadow) !important;
}}
[data-testid="stVerticalBlockBorderWrapper"] > div {{
    padding: 14px 16px !important;
}}
.tta-card {{
    padding: 14px 16px;
}}
.tta-card-title {{
    color: var(--wn-text);
    font-size: 14px;
    font-weight: 700;
    line-height: 1.35;
    margin-bottom: 10px;
}}

/* ---------------- Cartes KPI Wellnest ---------------- */
.tta-kpi {{
    min-height: 92px;
    padding: 12px 14px;
    background: var(--wn-surface);
    border: 1px solid var(--wn-border);
    border-radius: 12px;
    box-shadow: var(--wn-shadow);
}}
.tta-kpi-heading {{
    display: flex;
    align-items: center;
    gap: 9px;
    margin-bottom: 6px;
}}
.tta-kpi-icon {{
    display: inline-flex;
    flex: 0 0 30px;
    width: 30px;
    height: 30px;
    align-items: center;
    justify-content: center;
    border-radius: 9px;
    background: var(--wn-light-aqua);
    color: var(--wn-navy);
    font-size: 15px;
}}
.tta-kpi-label {{
    color: var(--wn-muted);
    font-size: 12px;
    font-weight: 600;
    line-height: 1.25;
}}
.tta-kpi-value {{
    color: var(--wn-navy);
    font-size: 22px;
    font-weight: 800;
    line-height: 1.15;
    margin: 2px 0 4px;
    letter-spacing: -0.02em;
}}
.tta-kpi-unit {{
    color: var(--wn-muted);
    font-size: 12px;
    font-weight: 500;
    margin-left: 5px;
}}
.tta-kpi-badge-green {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: #D9F5F3;
    color: #15803D;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 10.5px;
}}
.tta-kpi-description {{
    color: var(--wn-muted);
    font-size: 11px;
    line-height: 1.35;
    min-height: 14px;
}}
.tta-kpi-source {{
    color: var(--wn-muted);
    font-size: 10px;
    margin-top: 4px;
}}

/* ---------------- Boutons, Champs, Filtres ---------------- */
button[kind="secondary"],
button[kind="secondaryFormSubmit"],
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-secondaryFormSubmit"],
.stButton > button:not([kind="primary"]):not([kind="primaryFormSubmit"]),
[data-testid="stDownloadButton"] button {{
    background-color: #FFFFFF !important;
    color: #0B2235 !important;
    border: 1px solid #CBD5E1 !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
}}
button[kind="secondary"]:hover,
button[kind="secondaryFormSubmit"]:hover,
[data-testid="stBaseButton-secondary"]:hover,
[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
.stButton > button:not([kind="primary"]):not([kind="primaryFormSubmit"]):hover,
[data-testid="stDownloadButton"] button:hover {{
    background-color: #F1F5F9 !important;
    border-color: #94A3B8 !important;
    color: #0B2235 !important;
}}
button[kind="primary"],
button[kind="primaryFormSubmit"],
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primaryFormSubmit"] {{
    background: var(--wn-teal) !important;
    color: #FFFFFF !important;
    border: 1px solid var(--wn-teal) !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 13px !important;
}}
button[kind="primary"]:hover,
button[kind="primaryFormSubmit"]:hover,
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
    background: #0B4A5F !important;
    border-color: #0B4A5F !important;
}}

[data-baseweb="select"] > div,
[data-baseweb="input"] > div,
[data-baseweb="base-input"],
textarea {{
    background: var(--wn-input-bg) !important;
    border: 1px solid var(--wn-border) !important;
    border-radius: 10px !important;
    color: var(--wn-text) !important;
}}
[data-baseweb="select"] > div:focus-within,
[data-baseweb="input"] > div:focus-within,
[data-baseweb="base-input"]:focus-within,
textarea:focus {{
    border-color: var(--wn-aqua) !important;
    box-shadow: 0 0 0 2px rgba(139, 227, 224, 0.35) !important;
}}

/* ---------------- Onglets & Contrôles segmentés ---------------- */
[data-baseweb="tab-list"] {{
    background: var(--wn-bg) !important;
    border: 1px solid var(--wn-border) !important;
    border-radius: 12px !important;
    padding: 4px !important;
    gap: 4px !important;
    width: fit-content !important;
    margin-bottom: 10px !important;
}}
[data-baseweb="tab"] {{
    background: transparent !important;
    color: var(--wn-muted) !important;
    border-radius: 9px !important;
    padding: 7px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    border: none !important;
}}
[data-baseweb="tab"][aria-selected="true"] {{
    background: var(--wn-surface) !important;
    color: var(--wn-navy) !important;
    font-weight: 700 !important;
    box-shadow: 0 2px 8px rgba(30, 58, 82, 0.08) !important;
}}
[data-baseweb="tab-highlight"],
[data-baseweb="tab-border"] {{
    display: none !important;
}}

[data-testid="stMain"] [data-testid="stRadio"] > div[role="radiogroup"] {{
    background: var(--wn-bg);
    border: 1px solid var(--wn-border);
    border-radius: 12px;
    padding: 4px;
    gap: 4px;
    width: fit-content;
    flex-wrap: wrap;
}}
[data-testid="stMain"] [data-testid="stRadio"] > div[role="radiogroup"] label {{
    background: transparent !important;
    border: none !important;
    border-radius: 9px !important;
    padding: 6px 13px !important;
    margin: 0 !important;
    color: var(--wn-muted) !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    cursor: pointer !important;
}}
[data-testid="stMain"] [data-testid="stRadio"] > div[role="radiogroup"] label > div:first-child,
[data-testid="stMain"] [data-testid="stRadio"] > div[role="radiogroup"] input[type="radio"] {{
    display: none !important;
}}
[data-testid="stMain"] [data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) {{
    background: var(--wn-surface) !important;
    color: var(--wn-navy) !important;
    font-weight: 700 !important;
    box-shadow: 0 2px 8px rgba(30, 58, 82, 0.08) !important;
}}

/* ---------------- Expanders, Métriques, DataFrames, Alertes ---------------- */
[data-testid="stExpander"] {{
    background: var(--wn-surface) !important;
    border: 1px solid var(--wn-border) !important;
    border-radius: 14px !important;
    box-shadow: var(--wn-shadow-sm);
    overflow: hidden;
}}
[data-testid="stMetric"] {{
    background: var(--wn-surface);
    border: 1px solid var(--wn-border);
    border-radius: 14px;
    padding: 12px 14px;
    box-shadow: var(--wn-shadow-sm);
}}
[data-testid="stMetricLabel"] {{
    color: var(--wn-muted) !important;
    font-size: 12px !important;
    font-weight: 600 !important;
}}
[data-testid="stMetricValue"] {{
    color: var(--wn-navy) !important;
    font-weight: 800 !important;
}}
[data-testid="stDataFrame"] {{
    overflow: hidden;
    border: 1px solid var(--wn-border) !important;
    border-radius: 12px !important;
}}
[data-testid="stCustomComponentV1"] iframe {{
    border: 1px solid var(--wn-border) !important;
    border-radius: 14px !important;
}}
[data-testid="stPlotlyChart"] {{
    overflow: hidden;
    background: var(--wn-surface);
    border-radius: 12px;
}}

.tta-source {{
    display: flex;
    align-items: flex-start;
    gap: 9px;
    color: var(--wn-muted);
    background: var(--wn-light-aqua);
    border: 1px solid rgba(139, 227, 224, 0.7);
    border-radius: 12px;
    font-size: 11px;
    line-height: 1.45;
    margin: 10px 0 14px;
    padding: 10px 12px;
}}
.tta-source-icon {{
    display: inline-flex;
    flex: 0 0 26px;
    width: 26px;
    height: 26px;
    align-items: center;
    justify-content: center;
    border-radius: 8px;
    background: #EAF1F7;
    color: var(--wn-navy);
}}
.tta-empty {{
    background: var(--wn-surface);
    border: 1px dashed var(--wn-border);
    border-radius: 14px;
    color: var(--wn-muted);
    padding: 20px;
    text-align: center;
}}
.tta-empty-title {{
    color: var(--wn-text);
    font-weight: 700;
    margin-bottom: 5px;
}}
.tta-table-empty {{
    color: var(--wn-muted);
    padding: 14px 4px;
    font-size: 12px;
}}

/* ---------------- Badges, Calendrier & Blocs Événement ---------------- */
.wellnest-badge {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    line-height: 1.3;
}}
.wellnest-date-pill {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 5px 12px;
    border-radius: 999px;
    background: var(--wn-navy);
    color: #FFFFFF;
    font-size: 12px;
    font-weight: 700;
}}
.wellnest-event-block {{
    background: var(--wn-light-aqua);
    border-left: 4px solid var(--wn-aqua);
    border-radius: 10px;
    padding: 9px 12px;
    color: var(--wn-text);
    font-size: 12px;
    margin-bottom: 8px;
}}
.wellnest-compact-header {{
    background: var(--wn-surface);
    border: 1px solid var(--wn-border);
    border-radius: 16px;
    padding: 12px 18px;
    min-height: 68px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    box-shadow: var(--wn-shadow-sm);
    margin-bottom: 12px;
}}
.wellnest-compact-title {{
    margin: 0;
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--wn-text);
    line-height: 1.2;
}}
.wellnest-compact-sub {{
    margin: 2px 0 0;
    font-size: 0.78rem;
    color: var(--wn-muted);
    font-weight: 500;
}}

@media (max-width: 900px) {{
    [data-testid="stHorizontalBlock"] {{
        flex-wrap: wrap !important;
    }}
    [data-testid="stHorizontalBlock"] > [data-testid="column"] {{
        min-width: 100% !important;
    }}
}}
</style>
"""


def inject_wellnest_theme() -> None:
    """Injecte le CSS global Wellnest une fois par rendu."""
    st.markdown(WELLNEST_CSS, unsafe_allow_html=True)


def wellnest_badge(label: str, variant: str = "pending") -> str:
    """Retourne un badge HTML compact avec couleurs sémantiques pastel."""
    bg, fg, border = STATUS_BADGE_STYLES.get(variant, STATUS_BADGE_STYLES["pending"])
    return (
        f"<span class='wellnest-badge' style='background:{bg};color:{fg};"
        f"border:1px solid {border};'>{html.escape(str(label))}</span>"
    )


def wellnest_event_block(title: str, subtitle: str = "") -> str:
    """Bloc d'événement compact aqua clair avec bordure gauche aqua."""
    sub_html = (
        f"<div style='font-size:11px;color:{WELLNEST_PALETTE['text_muted']};margin-top:2px;'>"
        f"{html.escape(subtitle)}</div>"
        if subtitle
        else ""
    )
    return (
        f"<div class='wellnest-event-block'>"
        f"<div style='font-weight:700;color:{WELLNEST_PALETTE['navy']};'>{html.escape(title)}</div>"
        f"{sub_html}</div>"
    )


def apply_wellnest_plotly_layout(
    fig: go.Figure,
    *,
    title: str | None = None,
    height: int = 270,
    showlegend: bool = False,
) -> go.Figure:
    """Applique la charte Plotly Wellnest (navy, aqua, grille discrète, Plus Jakarta Sans)."""
    layout_kwargs: dict[str, Any] = {
        "height": height,
        "paper_bgcolor": WELLNEST_PALETTE["surface"],
        "plot_bgcolor": WELLNEST_PALETTE["surface"],
        "font": {
            "family": WELLNEST_FONT_STACK,
            "color": WELLNEST_PALETTE["text"],
            "size": 11,
        },
        "colorway": [
            WELLNEST_PALETTE["navy"],
            WELLNEST_PALETTE["aqua"],
            WELLNEST_PALETTE["aqua_deep"],
            WELLNEST_PALETTE["navy_soft"],
            "#B8ECEA",
        ],
        "showlegend": showlegend,
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "x": 0,
            "font": {"size": 10, "color": WELLNEST_PALETTE["text_muted"]},
            "itemsizing": "constant",
        },
    }
    if title is not None:
        layout_kwargs["title"] = {
            "text": title,
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 13, "color": WELLNEST_PALETTE["text"]},
        }
    fig.update_layout(**layout_kwargs)
    fig.update_xaxes(
        gridcolor=WELLNEST_PALETTE["border"],
        zeroline=False,
        tickfont={"size": 10, "color": WELLNEST_PALETTE["text_muted"]},
        title_font={"size": 10, "color": WELLNEST_PALETTE["text_muted"]},
    )
    fig.update_yaxes(
        gridcolor=WELLNEST_PALETTE["border"],
        zeroline=False,
        tickfont={"size": 10, "color": WELLNEST_PALETTE["text_muted"]},
        title_font={"size": 10, "color": WELLNEST_PALETTE["text_muted"]},
    )
    return fig
