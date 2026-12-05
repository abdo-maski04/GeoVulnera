"""Primary navigation and current territory status."""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

import streamlit as st
from config.settings import APP_VERSION, REGION_NAME
from data_loader import COMMUNES_CSV, COMMUNES_GEOJSON, FACILITIES_CSV

from components.icons import icon_data_uri, lucide_svg  # noqa: E402

LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "geovulnera_tta_logo.png"

DASHBOARDS = [
    ("Overview Dashboard", "Vue d'ensemble"),
    ("Interactive Risk Map", "Carte des Risques"),
    ("Commune Ranking", "Classement Communes"),
    ("Commune Details", "Détails Commune"),
    ("Trends & Historical Analysis", "Tendances Historiques"),
    ("Alerts & Priority Areas", "Alertes & Priorités"),
    ("System Monitoring", "Monitoring Système"),
]

NAVIGATION_ICON_NAMES = {
    "Overview Dashboard": "layout-dashboard",
    "Interactive Risk Map": "map",
    "Commune Ranking": "chart-no-axes-combined",
    "Commune Details": "map-pin",
    "Trends & Historical Analysis": "activity",
    "Alerts & Priority Areas": "bell",
    "System Monitoring": "settings",
}

NAVIGATION_ICON_SVGS = {
    key: lucide_svg(icon_name, size=18, color="currentColor", stroke_width=1.75)
    for key, icon_name in NAVIGATION_ICON_NAMES.items()
}


def _navigation_icon_label(dashboard: str) -> str:
    title = next(label for key, label in DASHBOARDS if key == dashboard)
    uri = icon_data_uri(NAVIGATION_ICON_NAMES[dashboard], size=18, color="#7C8B99")
    return f"![{html.escape(title)}]({uri})"


NAVIGATION_ICONS = {
    dashboard: _navigation_icon_label(dashboard)
    for dashboard, _ in DASHBOARDS
}


def render_sidebar() -> str:
    labels = [f"{NAVIGATION_ICONS[key]}  {label}" for key, label in DASHBOARDS]
    requested_page = st.session_state.pop("pending_navigation_page", None)
    if requested_page in {dashboard for dashboard, _ in DASHBOARDS}:
        requested_index = next(
            index
            for index, (dashboard, _) in enumerate(DASHBOARDS)
            if dashboard == requested_page
        )
        st.session_state["sidebar_navigation_radio"] = labels[requested_index]
    current_page = st.session_state.get("selected_page", "Overview Dashboard")
    default_index = next(
        (
            index
            for index, (dashboard, _) in enumerate(DASHBOARDS)
            if dashboard == current_page
        ),
        0,
    )
    with st.sidebar.container(key="tta-sidebar-brand"):
        st.image(str(LOGO_PATH), width=185)
    st.sidebar.markdown("<div class='tta-sidebar-divider'></div>", unsafe_allow_html=True)
    selected_label = st.sidebar.radio(
        "Navigation",
        labels,
        index=(
            None
            if "sidebar_navigation_radio" in st.session_state
            else default_index
        ),
        label_visibility="collapsed",
        key="sidebar_navigation_radio",
    )
    if selected_label not in labels:
        selected_label = labels[default_index]
    selected_page = DASHBOARDS[labels.index(selected_label)][0]
    st.session_state["selected_page"] = selected_page

    map_province = st.session_state.get("map_province_select", "All Provinces")
    territory = st.session_state.get("overview_territory", "Région TTA")
    if map_province != "All Provinces":
        territory = map_province
    territory_label = REGION_NAME if territory == "Région TTA" else territory

    source_files = (COMMUNES_CSV, COMMUNES_GEOJSON, FACILITIES_CSV)
    timestamps = [path.stat().st_mtime for path in source_files if path.is_file()]
    last_updated = (
        datetime.fromtimestamp(max(timestamps)).strftime("%d/%m/%Y · %H:%M")
        if timestamps
        else "Non disponible"
    )
    sources_available = all(path.is_file() for path in source_files)
    source_status = (
        "Système opérationnel"
        if sources_available
        else "Sources de données incomplètes"
    )
    status_bg = "#D1FAE5" if sources_available else "#FEE2E2"
    status_fg = "#065F46" if sources_available else "#B91C1C"
    st.sidebar.markdown(
        f"""
        <div class='tta-sidebar-navy-card'>
            <div class='tta-sidebar-navy-label'>Territoire actif</div>
            <div class='tta-sidebar-navy-value'>{html.escape(str(territory_label))}</div>
            <div class='tta-sidebar-navy-meta'>Mise à jour · {html.escape(last_updated)}</div>
            <div style='display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:999px;background:{status_bg};color:{status_fg};font-size:10.5px;font-weight:700;'>
                <span style='width:6px;height:6px;border-radius:50%;background:{status_fg};display:inline-block;'></span>
                {html.escape(source_status)}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.sidebar.button(
        "Monitoring système →",
        key="sidebar_navy_action",
        use_container_width=True,
    ):
        st.session_state["pending_navigation_page"] = "System Monitoring"
        st.session_state["selected_page"] = "System Monitoring"
        st.rerun()

    st.sidebar.markdown(
        f"""
        <div class='tta-sidebar-bottom-footer'>
            <span class='tta-settings-icon' aria-hidden='true'>
                {NAVIGATION_ICON_SVGS["System Monitoring"]}
            </span>
            <span class='tta-version-text'>GeoVulnera v{html.escape(APP_VERSION)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    return selected_page
