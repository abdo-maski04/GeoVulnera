"""Shared application header and page title."""

from __future__ import annotations

import base64
import functools
import html
from pathlib import Path

import streamlit as st
from config.settings import REGION_NAME

from components.sidebar import DASHBOARDS, NAVIGATION_ICON_SVGS

HEADER_ICONS = {
    **NAVIGATION_ICON_SVGS,
}

HEADER_TITLES = {
    "Overview Dashboard": "Vue d’ensemble",
    "Interactive Risk Map": "Carte des risques",
    "Commune Ranking": "Classement communal",
    "Commune Details": "Détail communal",
    "Trends & Historical Analysis": "Tendances historiques",
    "Alerts & Priority Areas": "Alertes et priorités",
    "System Monitoring": "Monitoring système",
}

LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "geovulnera_tta_logo.png"


@functools.lru_cache(maxsize=1)
def _header_logo_data_uri() -> str:
    if not LOGO_PATH.is_file():
        return ""
    return "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")


def _global_header(title: str) -> None:
    with st.container(key="tta-global-header"):
        menu_col, logo_col, region_col, page_col = st.columns(
            [0.24, 1.35, 1.15, 0.85],
            vertical_alignment="center",
            gap="small",
        )
        with menu_col:
            with st.popover(
                " ",
                help="Navigation rapide des 7 dashboards",
            ):
                st.markdown("##### Navigation")
                current_page = st.session_state.get(
                    "selected_page",
                    "Overview Dashboard",
                )
                for key, label in DASHBOARDS:
                    is_current = current_page == key
                    if st.button(
                        label,
                        key=f"hdr_nav_{key}",
                        type="primary" if is_current else "secondary",
                        use_container_width=True,
                    ):
                        st.session_state["pending_navigation_page"] = key
                        st.session_state["selected_page"] = key
                        st.rerun()
                st.divider()
                st.markdown(
                    """
                    <button onclick="
                        const doc = window.parent.document;
                        const btn = doc.querySelector('[data-testid=\\'stSidebarCollapseButton\\'] button, [data-testid=\\'stExpandSidebarButton\\'] button, button[aria-label*=\\'sidebar\\' i]');
                        if (btn) btn.click();
                    " style="
                        width: 100%;
                        padding: 7px 10px;
                        background: #0D5C75;
                        color: #FFFFFF;
                        border: none;
                        border-radius: 10px;
                        font-weight: 600;
                        cursor: pointer;
                        font-size: 12px;
                    ">Volet latéral</button>
                    """,
                    unsafe_allow_html=True,
                )
        logo_uri = _header_logo_data_uri()
        subview_label = "Vue Globale"
        if title == "Carte des risques":
            active_selector = st.session_state.get("geovulnera_active_map_selector")
            subview_map = {
                "Carte des risques globaux": "Vue Globale",
                "Carte Sanitaire & Démographique": "Carte Sanitaire",
                "Itinéraires vers les Hôpitaux": "Itinéraires Hôpitaux",
                "Carte Météo & Vulnérabilité": "Météo & Vulnérabilité",
            }
            subview_label = subview_map.get(str(active_selector or ""), "Vue Globale")
            breadcrumb_html = (
                "<span>Accueil</span> <span>/</span> <span>Carte des Risques</span> "
                f"<span>/</span> <strong>{html.escape(subview_label)}</strong>"
            )
        else:
            breadcrumb_html = f"<span>Accueil</span> <span>/</span> <strong>{html.escape(title)}</strong>"
        logo_img_html = (
            f"<img src='{logo_uri}' alt='GeoVulnera TTA' "
            "style='max-height:2.2rem;width:auto;object-fit:contain;display:block;'/>"
            if logo_uri
            else "<strong style='color:#0B2235;'>GeoVulnera TTA</strong>"
        )
        logo_col.markdown(
            f"<div class='tta-header-brand-logo'>{logo_img_html}</div>"
            f"<div class='tta-header-breadcrumb'>{breadcrumb_html}</div>",
            unsafe_allow_html=True,
        )
        territory = st.session_state.get("overview_territory", "Région TTA")
        risk_province = st.session_state.get(
            "risk_province_filter",
            "Toutes les provinces",
        )
        if risk_province != "Toutes les provinces":
            territory = risk_province
        if territory == "Région TTA":
            territory = REGION_NAME
        region_col.markdown(
            "<div class='tta-global-header-region'>"
            "<span class='tta-global-header-pill tta-global-header-pill-region'>"
            f"{html.escape(str(territory))}</span></div>",
            unsafe_allow_html=True,
        )
        page_col.markdown(
            "<div class='tta-global-header-page'>"
            "<span class='tta-global-header-pill tta-global-header-pill-page'>"
            f"{html.escape(title)}</span></div>",
            unsafe_allow_html=True,
        )


def page_header(
    title: str,
    description: str,
    update_label: str | None = None,
    *,
    include_topbar: bool = True,
    compact: bool = False,
) -> None:
    icon = HEADER_ICONS.get(title, HEADER_ICONS["Overview Dashboard"])
    display_title = HEADER_TITLES.get(title, title)
    if include_topbar:
        _global_header(display_title)
    if compact:
        return

    update = ""
    if update_label:
        update = (
            "<div class='tta-header-update'>"
            f"Dernière actualisation : {html.escape(update_label)}"
            "</div>"
        )
    st.markdown(
        "<div class='tta-header'>"
        + f"<div class='tta-header-icon' aria-hidden='true'>{icon}</div>"
        + "<div class='tta-header-content'>"
        + f"<h1>{html.escape(display_title)}</h1>"
        + f"<p>{html.escape(description)}</p>"
        + f"{update}</div></div>",
        unsafe_allow_html=True,
    )
