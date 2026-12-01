"""Module SIG Météo & Vulnérabilité — GeoVulnera TTA.

Trois vues thématiques (Carte Pluie, Carte Température, Carte Risque Combiné),
tiroir gauche 280px à accordéons, actions haut-droite, contrôles blancs bas-gauche,
timeline flottante bas-centre et légende sombre bas-droite (#0F172A).
"""

from __future__ import annotations

import html
from datetime import date
from typing import Any

import folium
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from branca.element import MacroElement
from components.kpi_card import kpi_row
from components.states import empty_state
from components.table_card import table_card
from jinja2 import Template
from map_utils import BASE_MAP_CONFIGS, geojson_bounds, render_map
from weather_analytics import (
    ANALYSIS_MODE_KEYS,
    ANALYSIS_MODE_LABELS,
    ANALYSIS_MODES,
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
from weather_data_loader import (
    DISABLED_LAYER_TOOLTIP,
    LAYER_SPEC_BY_ID,
    LAYER_SPECS,
    RAIN_RISK_PALETTE,
    TEMP_WIND_PALETTE,
    UNAVAILABLE_COLOR,
    get_weather_gis_dataset,
    join_weather_to_geojson,
)
from weather_pdf_report import generate_weather_pdf_report

WEATHER_VIEWS = [
    ("rain", "🌧️ Carte Pluie"),
    ("temperature", "🌡️ Carte Température"),
    ("combined", "⚠️ Carte Risque Combiné"),
]

CATEGORY_ORDER = (
    ("Précipitations & Pluie", 3),
    ("Température & Chaleur", 3),
    ("Vent & Conditions", 2),
    ("Vulnérabilité Combinée TTA", 2),
)

DEFAULT_LAYER_BY_VIEW = {
    "rain": "rain_precip",
    "temperature": "temp_max",
    "combined": "combined_risk",
}

VIEW_OPTION_TO_KEY = {label: key for key, label in WEATHER_VIEWS}
VIEW_KEY_TO_LABEL = dict(WEATHER_VIEWS)


def _safe_text(value: Any, fallback: str = "Non disponible") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    if not text or text.lower() in {"none", "nan", "null", "<na>"}:
        return fallback
    return html.escape(text).replace("`", "&#96;").replace("${", "&#36;{")


def _fmt_num(value: Any, decimals: int = 1, unit: str = "") -> str:
    if value is None or isinstance(value, bool):
        return "Indisponible"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return "Indisponible"
    suffix = f" {unit}" if unit else ""
    return f"{num:.{decimals}f}{suffix}"


def build_dark_legend_html(legend_info: dict[str, Any]) -> str:
    """Construit le HTML de la légende horizontale sombre (#0F172A) pour le bas-droite."""
    title = html.escape(str(legend_info.get("title") or "Couche Météo"))
    unit = html.escape(str(legend_info.get("unit") or ""))
    palette = legend_info.get("palette") or list(RAIN_RISK_PALETTE)
    mode = legend_info.get("mode", "none")
    layer_id = legend_info.get("layer_id")
    vmin = float(legend_info.get("vmin", 0.0) or 0.0)
    vmax = float(legend_info.get("vmax", 0.0) or 0.0)
    counts = legend_info.get("counts") or {}
    unavail_count = int(counts.get("unavailable", 0)) + int(counts.get("insufficient", 0))

    grad = ", ".join(palette)
    if mode == "discrete" and layer_id in {"combined_risk", "operational_alert"}:
        ticks_html = (
            "<span>0 (Vert)</span><span>1–2 (Jaune)</span>"
            "<span>3–4 (Orange)</span><span>6–9 (Rouge)</span>"
        )
    elif mode == "discrete":
        ticks_html = "<span>0 (Sous P65)</span><span>1 (≥ P65)</span><span>2 (≥ P80)</span><span>3 (≥ P90)</span>"
    elif mode == "continuous" and layer_id is not None:
        mid = (vmin + vmax) / 2.0
        ticks_html = (
            f"<span>{vmin:.1f} {unit}</span>"
            f"<span>{mid:.1f} {unit}</span>"
            f"<span>{vmax:.1f} {unit}</span>"
        )
    else:
        ticks_html = "<span>Aucune couche active</span>"

    return (
        "<div class='tta-wx-dark-legend' style='background:#0F172A;color:#F8FAFC;"
        "padding:10px 14px;border-radius:10px;min-width:255px;max-width:320px;"
        "border:1px solid rgba(148,163,184,0.28);box-shadow:0 8px 22px rgba(15,23,42,0.35);"
        "font-family:Inter,Segoe UI,sans-serif;'>"
        f"<div style='font-size:11px;font-weight:700;letter-spacing:0.2px;margin-bottom:6px;'>{title}</div>"
        f"<div style='height:9px;border-radius:999px;background:linear-gradient(to right,{grad});margin-bottom:5px;'></div>"
        f"<div style='display:flex;justify-content:space-between;gap:8px;font-size:10px;color:#CBD5E1;margin-bottom:6px;'>{ticks_html}</div>"
        "<div style='display:flex;align-items:center;justify-content:space-between;font-size:10px;color:#94A3B8;"
        "border-top:1px solid rgba(148,163,184,0.2);padding-top:5px;'>"
        f"<span><i style='display:inline-block;width:9px;height:9px;border-radius:2px;background:{UNAVAILABLE_COLOR};"
        "margin-right:5px;vertical-align:middle;'></i>Indisponible / Insuffisant</span>"
        f"<span>{unavail_count} / 146</span>"
        "</div></div>"
    )


def _commune_popup_html(props: dict[str, Any]) -> str:
    name = _safe_text(props.get("name_fr"))
    code = _safe_text(props.get("commune_code"))
    province = _safe_text(props.get("province"))
    milieu = _safe_text(props.get("milieu"))
    target_date = _safe_text(props.get("target_date"))
    issued_on = _safe_text(props.get("forecast_issued_on"))
    status = _safe_text(props.get("data_status"), "DATA_UNAVAILABLE")

    status_badge_color = (
        "#16A34A" if status == "DATA_AVAILABLE"
        else "#D97706" if status == "DATA_INSUFFICIENT"
        else "#64748B"
    )

    precip_txt = _fmt_num(props.get("precip_mm"), 1, "mm")
    tmax_txt = _fmt_num(props.get("tmax_c"), 1, "°C")
    delta_txt = _fmt_num(props.get("delta_tmax_24h"), 1, "°C")
    rain_thr_txt = (
        f"{_fmt_num(props.get('rain_p65'), 1)} / "
        f"{_fmt_num(props.get('rain_p80'), 1)} / "
        f"{_fmt_num(props.get('rain_p90'), 1)} mm"
        if props.get("rain_p65") is not None
        else "Non mesurable (&lt;20 j)"
    )
    heat_thr_txt = (
        f"{_fmt_num(props.get('heat_p65'), 1)} / "
        f"{_fmt_num(props.get('heat_p80'), 1)} / "
        f"{_fmt_num(props.get('heat_p90'), 1)} °C"
        if props.get("heat_p65") is not None
        else "Indisponible"
    )

    danger = props.get("danger")
    danger_txt = f"{danger}/3" if danger is not None else "Indisponible"
    score = props.get("score")
    niveau = _safe_text(props.get("niveau")) if props.get("niveau") else None
    score_txt = f"{score}/9 ({niveau})" if (score is not None and niveau) else "Indisponible"
    raison_txt = _safe_text(props.get("raison")) if props.get("raison") else "Indisponible"
    temps_txt = _fmt_num(props.get("temps_min"), 1, "min")
    classe_txt = f"Classe {props.get('classe_trajet')}" if props.get("classe_trajet") is not None else "Indisponible"

    return (
        "<div style='font-family:Inter,Segoe UI,sans-serif;min-width:270px;color:#0F172A;'>"
        "<div style='display:flex;justify-content:space-between;align-items:flex-start;gap:8px;"
        "border-bottom:1px solid #E2E8F0;padding-bottom:6px;margin-bottom:6px;'>"
        f"<div><div style='font-weight:750;font-size:13px;'>{name}</div>"
        f"<div style='font-size:11px;color:#64748B;'>{code} · {province} ({milieu})</div></div>"
        f"<span style='background:{status_badge_color};color:#FFF;padding:2px 7px;border-radius:999px;"
        f"font-size:10px;font-weight:700;white-space:nowrap;'>{status}</span></div>"
        f"<div style='font-size:11px;color:#475569;margin-bottom:6px;'>"
        f"<b>Date prévue :</b> {target_date} · <b>Émise :</b> {issued_on}</div>"
        "<table style='width:100%;font-size:11.5px;border-collapse:collapse;'>"
        f"<tr><td style='color:#64748B;padding:2px 0;'>Pluie prévue</td><td style='text-align:right;font-weight:600;'>{precip_txt}</td></tr>"
        f"<tr><td style='color:#64748B;padding:2px 0;'>Seuils pluie (P65/80/90)</td><td style='text-align:right;'>{rain_thr_txt}</td></tr>"
        f"<tr><td style='color:#64748B;padding:2px 0;'>Tmax prévue (Δ24h)</td><td style='text-align:right;font-weight:600;'>{tmax_txt} ({delta_txt})</td></tr>"
        f"<tr><td style='color:#64748B;padding:2px 0;'>Seuils chaleur (P65/80/90)</td><td style='text-align:right;'>{heat_thr_txt}</td></tr>"
        f"<tr><td style='color:#64748B;padding:4px 0 2px;border-top:1px dotted #E2E8F0;'><b>Danger météo</b></td>"
        f"<td style='text-align:right;font-weight:700;padding-top:4px;border-top:1px dotted #E2E8F0;'>{danger_txt}</td></tr>"
        f"<tr><td style='color:#64748B;padding:2px 0;'><b>Score global (Météo×Trajet)</b></td>"
        f"<td style='text-align:right;font-weight:700;'>{score_txt}</td></tr>"
        f"<tr><td style='color:#64748B;padding:2px 0;'>Accessibilité ORS v2</td><td style='text-align:right;'>{temps_txt} ({classe_txt})</td></tr>"
        f"<tr><td style='color:#64748B;padding:2px 0;'>Raison dominante (D-018)</td><td style='text-align:right;'>{raison_txt}</td></tr>"
        "</table></div>"
    )


def _add_weather_map_hud(
    folium_map: folium.Map,
    legend_info: dict[str, Any],
    full_bounds: list[list[float]],
    base_layers: dict[str, Any],
) -> None:
    """Ajoute les contrôles blancs (bas-gauche) et la légende sombre (bas-droite)."""
    legend_html = build_dark_legend_html(legend_info)
    map_var = folium_map.get_name()
    light_var = base_layers["light"].get_name() if "light" in base_layers else ""
    sat_var = base_layers["satellite"].get_name() if "satellite" in base_layers else ""
    dark_var = base_layers["dark"].get_name() if "dark" in base_layers else ""
    terrain_var = base_layers["terrain"].get_name() if "terrain" in base_layers else ""
    sw_lat, sw_lon = full_bounds[0]
    ne_lat, ne_lon = full_bounds[1]

    class WeatherHudElement(MacroElement):
        def __init__(self):
            super().__init__()
            self._template = Template(
                f"""
                {{% macro html(this, kwargs) %}}
                <style>
                .tta-wx-ctrl-stack {{
                    position: fixed;
                    bottom: 22px;
                    left: 16px;
                    z-index: 9999;
                    display: flex;
                    flex-direction: column;
                    gap: 6px;
                }}
                .tta-wx-ctrl-btn {{
                    width: 34px;
                    height: 34px;
                    background: #FFFFFF;
                    color: #1E293B;
                    border: 1px solid #CBD5E1;
                    border-radius: 8px;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    font-size: 15px;
                    font-weight: 700;
                    cursor: pointer;
                    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.14);
                }}
                .tta-wx-ctrl-btn:hover {{
                    background: #F8FAFC;
                    color: #0284C7;
                }}
                .tta-wx-legend-wrap {{
                    position: fixed;
                    bottom: 22px;
                    right: 16px;
                    z-index: 9999;
                }}
                </style>
                <div class="tta-wx-ctrl-stack">
                    <button type="button" class="tta-wx-ctrl-btn" title="Changer le fond de carte" onclick="ttaWxCycleBasemap()">🗂️</button>
                    <button type="button" class="tta-wx-ctrl-btn" title="Réinitialiser l'emprise TTA" onclick="ttaWxResetExtent()">⌖</button>
                    <button type="button" id="tta-wx-locate-btn" class="tta-wx-ctrl-btn" title="Ma position (si disponible)" style="display:none;" onclick="ttaWxLocate()">◎</button>
                    <button type="button" class="tta-wx-ctrl-btn" title="Zoom avant" onclick="{map_var}.zoomIn()">+</button>
                    <button type="button" class="tta-wx-ctrl-btn" title="Zoom arrière" onclick="{map_var}.zoomOut()">−</button>
                </div>
                <div class="tta-wx-legend-wrap">
                    {legend_html}
                </div>
                {{% endmacro %}}
                {{% macro script(this, kwargs) %}}
                (function() {{
                    var locateBtn = document.getElementById('tta-wx-locate-btn');
                    if (locateBtn && typeof navigator !== 'undefined' && navigator.geolocation && window.isSecureContext) {{
                        locateBtn.style.display = 'flex';
                    }}
                }})();
                var _ttaWxBaseKeys = ['light', 'satellite', 'dark', 'terrain'];
                var _ttaWxBaseIdx = 0;
                function ttaWxCycleBasemap() {{
                    var m = {map_var};
                    var refs = {{
                        'light': {light_var or 'null'},
                        'satellite': {sat_var or 'null'},
                        'dark': {dark_var or 'null'},
                        'terrain': {terrain_var or 'null'}
                    }};
                    _ttaWxBaseKeys.forEach(function(k) {{
                        if (refs[k] && m.hasLayer(refs[k])) m.removeLayer(refs[k]);
                    }});
                    _ttaWxBaseIdx = (_ttaWxBaseIdx + 1) % _ttaWxBaseKeys.length;
                    var nextLayer = refs[_ttaWxBaseKeys[_ttaWxBaseIdx]];
                    if (nextLayer) nextLayer.addTo(m);
                }}
                function ttaWxResetExtent() {{
                    {map_var}.fitBounds([[{sw_lat}, {sw_lon}], [{ne_lat}, {ne_lon}]], {{padding: [20, 20]}});
                }}
                function ttaWxLocate() {{
                    if (!navigator.geolocation) return;
                    navigator.geolocation.getCurrentPosition(function(pos) {{
                        {map_var}.setView([pos.coords.latitude, pos.coords.longitude], 11);
                    }});
                }}
                {{% endmacro %}}
                """
            )

    folium_map.add_child(WeatherHudElement())


def build_weather_folium_map(
    enriched_geojson: dict[str, Any],
    legend_info: dict[str, Any],
    *,
    aux_layers: dict[str, Any] | None = None,
    show_flood_overlay: bool = False,
    target_commune_code: str | None = None,
    basemap_key: str = "light",
) -> folium.Map:
    """Construit la carte Folium Météo & Vulnérabilité pour les 146 communes."""
    folium_map = folium.Map(
        location=[35.25, -5.25],
        zoom_start=8,
        tiles=None,
        zoom_control=False,
        control_scale=True,
    )

    base_layers: dict[str, Any] = {}
    for key in ("light", "satellite", "dark", "terrain"):
        cfg = BASE_MAP_CONFIGS[key]
        layer = folium.TileLayer(
            tiles=str(cfg["tiles"]),
            attr=str(cfg["attr"]),
            name=str(cfg["name"]),
            subdomains=str(cfg.get("subdomains", "abc")),
            max_zoom=int(cfg.get("max_zoom", 19)),
            show=(key == basemap_key),
            overlay=False,
        )
        layer.add_to(folium_map)
        base_layers[key] = layer

    # Préparer popup HTML et style par entité
    for feature in enriched_geojson.get("features", []):
        props = feature["properties"]
        props["_popup_html"] = _commune_popup_html(props)

    border_color = "#FFFFFF" if basemap_key in {"satellite", "dark"} else "#334155"

    def style_fn(feature: dict[str, Any]) -> dict[str, Any]:
        props = feature.get("properties") or {}
        is_target = target_commune_code and props.get("commune_code") == target_commune_code
        return {
            "fillColor": props.get("_fill_color", UNAVAILABLE_COLOR),
            "fillOpacity": 0.72,
            "color": "#0B2235" if is_target else border_color,
            "weight": 2.6 if is_target else 1.25,
            "opacity": 0.95,
        }

    def highlight_fn(_feature: dict[str, Any]) -> dict[str, Any]:
        return {
            "weight": 2.4,
            "color": "#0B2235",
            "fillOpacity": 0.84,
        }

    folium.GeoJson(
        enriched_geojson,
        name="Communes TTA (146)",
        style_function=style_fn,
        highlight_function=highlight_fn,
        tooltip=folium.GeoJsonTooltip(
            fields=["name_fr", "commune_code", "province", "_display_val", "data_status"],
            aliases=["Commune :", "Code :", "Province :", "Indicateur :", "Statut :"],
            sticky=True,
        ),
        popup=folium.GeoJsonPopup(
            fields=["_popup_html"],
            labels=False,
            max_width=340,
        ),
    ).add_to(folium_map)

    # Couche réelle d'aléa inondation ABHL / réseau hydrographique si activée
    if show_flood_overlay and aux_layers:
        hydro_gj = aux_layers.get("hydro_rivers_geojson")
        if hydro_gj and hydro_gj.get("features"):
            folium.GeoJson(
                hydro_gj,
                name="Réseau hydrographique TTA",
                style_function=lambda _f: {
                    "color": "#0284C7",
                    "weight": 1.6,
                    "opacity": 0.75,
                },
            ).add_to(folium_map)

        flood_gj = aux_layers.get("flood_geojson")
        if flood_gj and flood_gj.get("features"):
            def flood_style(feat: dict[str, Any]) -> dict[str, Any]:
                lvl = str((feat.get("properties") or {}).get("niveau", "")).lower()
                c = "#DC2626" if "élevé" in lvl or "eleve" in lvl else "#F97316"
                return {
                    "fillColor": c,
                    "color": c,
                    "weight": 2.0,
                    "fillOpacity": 0.35,
                    "dashArray": "5, 4",
                }

            folium.GeoJson(
                flood_gj,
                name="Zones inondables ABHL",
                style_function=flood_style,
                tooltip=folium.GeoJsonTooltip(
                    fields=["nom", "type_alea", "niveau", "organisme_source"],
                    aliases=["Zone :", "Aléa :", "Niveau :", "Source :"],
                ),
            ).add_to(folium_map)

    full_bounds = geojson_bounds(enriched_geojson)
    focus_bounds = full_bounds
    if target_commune_code:
        target_feats = [
            f
            for f in enriched_geojson.get("features", [])
            if (f.get("properties") or {}).get("commune_code") == target_commune_code
        ]
        if target_feats:
            focus_bounds = geojson_bounds({"type": "FeatureCollection", "features": target_feats})

    folium_map.fit_bounds(focus_bounds, padding=(22, 22), max_zoom=12 if target_commune_code else 9)
    _add_weather_map_hud(folium_map, legend_info, full_bounds, base_layers)
    return folium_map


def _init_weather_session_state(dataset: dict[str, Any]) -> None:
    availability = dataset["layer_availability"]
    pending_target = st.session_state.pop("wm_pending_target_commune", None)
    if pending_target is not None:
        st.session_state["wm_target_commune"] = pending_target

    pending_mode = st.session_state.pop("wm_pending_analysis_mode", None)
    if pending_mode in ANALYSIS_MODE_LABELS:
        st.session_state["wm_analysis_mode"] = pending_mode

    st.session_state.setdefault("wm_view", "rain")
    st.session_state.setdefault("wm_analysis_mode", "operational")
    st.session_state.setdefault("wm_layer_search", "")
    st.session_state.setdefault("wm_drawer_tab", "Couches Météo")
    st.session_state.setdefault("wm_target_commune", "Toutes les communes")
    st.session_state.setdefault("wm_basemap", "light")
    st.session_state.setdefault("wm_playing", False)

    dates = dataset.get("dates", [])
    pending_date = st.session_state.pop("wm_pending_date", None)
    if dates:
        if pending_date in dates:
            st.session_state["wm_selected_date"] = pending_date
            st.session_state["wm_date_slider"] = pending_date
        elif st.session_state.get("wm_date_slider") in dates:
            st.session_state["wm_selected_date"] = st.session_state["wm_date_slider"]
        elif st.session_state.get("wm_selected_date") not in dates:
            st.session_state["wm_selected_date"] = dates[0]
            st.session_state["wm_date_slider"] = dates[0]
    else:
        st.session_state["wm_selected_date"] = None

    # Initialiser l'état des cases selon la disponibilité réelle
    for spec in LAYER_SPECS:
        key = f"wm_chk_{spec.layer_id}"
        is_enabled = availability[spec.layer_id]["enabled"]
        if key not in st.session_state:
            st.session_state[key] = (
                is_enabled and spec.layer_id in {"rain_precip", "rain_flood"}
            )
        elif not is_enabled:
            st.session_state[key] = False


def _clear_weather_layers() -> None:
    for spec in LAYER_SPECS:
        st.session_state[f"wm_chk_{spec.layer_id}"] = False


def _apply_view_default_layers(view_id: str, availability: dict[str, dict[str, Any]]) -> None:
    for spec in LAYER_SPECS:
        st.session_state[f"wm_chk_{spec.layer_id}"] = False
    primary = DEFAULT_LAYER_BY_VIEW.get(view_id)
    if primary and availability.get(primary, {}).get("enabled"):
        st.session_state[f"wm_chk_{primary}"] = True
    if view_id == "rain" and availability.get("rain_flood", {}).get("enabled"):
        st.session_state["wm_chk_rain_flood"] = True


def _pick_active_commune_layer(view_id: str, availability: dict[str, dict[str, Any]]) -> str | None:
    # Préférer la couche active correspondant à la vue courante, sinon toute couche communale cochée
    view_priority = [s.layer_id for s in LAYER_SPECS if s.view_id == view_id and s.mode != "overlay"]
    other_layers = [s.layer_id for s in LAYER_SPECS if s.view_id != view_id and s.mode != "overlay"]
    for layer_id in [*view_priority, *other_layers]:
        if availability.get(layer_id, {}).get("enabled") and st.session_state.get(f"wm_chk_{layer_id}"):
            return layer_id
    return None


def _forecast_horizon_label(selected_date: str | None, issued_on: str | None) -> str:
    if not selected_date:
        return "Aucune date disponible"
    if not issued_on:
        return f"Date prévue : {selected_date}"
    try:
        delta = (date.fromisoformat(selected_date) - date.fromisoformat(issued_on)).days
        horizon = f"J+{delta}" if delta > 0 else ("J" if delta == 0 else f"J{delta}")
    except ValueError:
        horizon = "Prévision"
    return f"{selected_date} ({horizon} · émise le {issued_on})"


def render_weather_vulnerability_map(
    communes: list[dict[str, Any]] | None = None,
    commune_geojson: dict[str, Any] | None = None,
    facilities: list[dict[str, Any]] | None = None,
    *,
    dataset: dict[str, Any] | None = None,
) -> None:
    """Rend la section complète Weather & Vulnerability dans le dashboard GeoVulnera TTA."""
    del facilities  # Non requis sur la vue météo
    if dataset is None:
        dataset = get_weather_gis_dataset()

    _init_weather_session_state(dataset)
    availability = dataset["layer_availability"]

    # Styles locaux préservant la charte GeoVulnera TTA
    st.markdown(
        """
        <style>
        .st-key-wm_left_drawer {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 14px;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
            min-width: 265px;
            max-width: 295px;
        }
        .wm-drawer-title {
            font-size: 12px;
            font-weight: 800;
            letter-spacing: 0.5px;
            color: #0F172A;
            margin-bottom: 8px;
        }
        .wm-counter-pill {
            display: inline-block;
            background: #EFF6FF;
            color: #0D5C75;
            border: 1px solid #BFDBFE;
            border-radius: 999px;
            padding: 2px 9px;
            font-size: 11px;
            font-weight: 700;
            margin: 6px 0 8px;
        }
        .st-key-wm_timeline_card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 999px;
            padding: 6px 16px;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.08);
            margin-top: 6px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # 1. Barre supérieure : 3 vues météo + actions flottantes haut-droite
    col_views, col_vues, col_clear, col_target = st.columns([2.2, 1.0, 0.55, 1.35], vertical_alignment="center")

    with col_views:
        current_view_label = VIEW_KEY_TO_LABEL[st.session_state["wm_view"]]
        picked_view_label = st.radio(
            "Vue Météo :",
            [label for _, label in WEATHER_VIEWS],
            index=[label for _, label in WEATHER_VIEWS].index(current_view_label),
            horizontal=True,
            label_visibility="collapsed",
            key="wm_view_radio",
        )
        picked_view = VIEW_OPTION_TO_KEY[picked_view_label]
        if picked_view != st.session_state["wm_view"]:
            st.session_state["wm_view"] = picked_view
            _apply_view_default_layers(picked_view, availability)
            st.rerun()

    with col_vues:
        vue_choice = st.selectbox(
            "Vues",
            ["Carte Météo", "Carte Sanitaire", "Carte Risques"],
            index=0,
            label_visibility="collapsed",
            key="wm_top_vues_select",
        )
        if vue_choice == "Carte Sanitaire":
            st.session_state["geovulnera_active_map_selector"] = (
                "🏥 Carte 1 : Sanitaire & Démographique (RSC-TTA)"
            )
            st.rerun()
        elif vue_choice == "Carte Risques":
            st.session_state["geovulnera_active_map_selector"] = (
                "⚠️ Carte 2 : Risque & Vulnérabilité Territoriale"
            )
            st.rerun()

    with col_clear:
        st.button(
            "Effacer",
            key="wm_btn_clear",
            on_click=_clear_weather_layers,
            use_container_width=True,
            help="Réinitialiser les couches météo actives",
        )

    commune_list = communes or dataset["communes"]
    commune_choices = ["Toutes les communes"] + [
        f"{c['name_fr']} ({c['province']}) — {c['commune_code']}"
        for c in sorted(commune_list, key=lambda x: str(x.get("name_fr", "")))
    ]
    with col_target:
        selected_target = st.selectbox(
            "+ Cibler une commune",
            commune_choices,
            index=commune_choices.index(st.session_state["wm_target_commune"])
            if st.session_state["wm_target_commune"] in commune_choices
            else 0,
            label_visibility="collapsed",
            key="wm_target_commune",
        )
    target_code = (
        selected_target.split("—")[-1].strip()
        if selected_target != "Toutes les communes"
        else None
    )

    # 2. Alerte transparente si PostgreSQL vide ou inaccessible
    src_status = dataset["source_status"]
    if src_status == "DB_UNAVAILABLE":
        st.info(
            "⏳ **Données météorologiques en attente (PostgreSQL non connecté) :** "
            "les 146 communes sont affichées en gris neutre et les couches Open-Meteo dynamiques "
            "sont désactivées. Les couches statiques documentées (aléa inondation ABHL / hydrographie) "
            "restent consultables sans fabrication de prévisions."
        )
    elif src_status == "EMPTY":
        st.info(
            "⏳ **Aucune prévision ni score quotidien enregistré dans PostgreSQL :** "
            "exécutez le pipeline Open-Meteo / Airflow (`forecast_loader` + `run_risk_daily`) "
            "pour activer les cartes dynamiques J à J+2."
        )

    # Calcul analytique unifié pour la date active (jamais de valeurs simulées ni NULL -> 0)
    selected_date = st.session_state.get("wm_selected_date")
    df_date = build_date_commune_dataframe(dataset, selected_date)
    kpis = compute_weather_kpis(dataset, df_date, selected_date)
    distributions = compute_distributions_and_top10(df_date)
    spatial_summary = compute_spatial_hotspots_and_territorial_summary(df_date)
    alerts_df = build_alert_center_rows(df_date, selected_date)
    quality = compute_data_quality_summary(dataset, df_date, selected_date)

    # Sélecteur des 3 modes d'analyse
    col_mode, col_meta = st.columns([2.2, 1.5], vertical_alignment="center")
    with col_mode:
        current_mode = st.session_state.get("wm_analysis_mode", "operational")
        current_mode_label = ANALYSIS_MODE_LABELS.get(current_mode, ANALYSIS_MODES[0][1])
        picked_mode_label = st.radio(
            "Mode d'analyse :",
            [label for _, label in ANALYSIS_MODES],
            index=[label for _, label in ANALYSIS_MODES].index(current_mode_label),
            horizontal=True,
            label_visibility="collapsed",
            key="wm_analysis_mode_radio",
        )
        picked_mode = ANALYSIS_MODE_KEYS[picked_mode_label]
        if picked_mode != current_mode:
            st.session_state["wm_analysis_mode"] = picked_mode
            st.rerun()
    with col_meta:
        horizon_text = _forecast_horizon_label(selected_date, dataset.get("forecast_issued_on"))
        st.markdown(
            f"<div style='text-align:right;font-size:12px;color:#475569;font-weight:600;'>"
            f"Source : Prévisions Open-Meteo · {html.escape(horizon_text)}</div>",
            unsafe_allow_html=True,
        )

    _render_weather_kpi_strip(kpis, quality)

    active_mode = st.session_state.get("wm_analysis_mode", "operational")
    if active_mode == "analytical":
        _render_compact_date_bar(dataset, selected_date)
        _render_analytical_mode(
            dataset=dataset,
            df_date=df_date,
            kpis=kpis,
            distributions=distributions,
            spatial_summary=spatial_summary,
            alerts_df=alerts_df,
            selected_date=selected_date,
        )
        return

    if active_mode == "detailed":
        _render_compact_date_bar(dataset, selected_date)
        _render_detailed_mode(
            dataset=dataset,
            df_date=df_date,
            kpis=kpis,
            distributions=distributions,
            spatial_summary=spatial_summary,
            quality=quality,
            selected_date=selected_date,
            commune_choices=commune_choices,
        )
        return

    # 3. Mode Opérationnel : Tiroir gauche 280px + Carte interactive + Timeline
    col_drawer, col_workspace = st.columns([0.92, 2.78], gap="medium")

    with col_drawer:
        with st.container(key="wm_left_drawer"):
            st.markdown(
                "<div class='wm-drawer-title'>COUCHES MÉTÉO & TERRITOIRE</div>",
                unsafe_allow_html=True,
            )
            search_query = st.text_input(
                "Rechercher",
                placeholder="Rechercher une couche météo...",
                label_visibility="collapsed",
                key="wm_layer_search",
            ).strip().casefold()

            drawer_tab = st.radio(
                "Onglet tiroir",
                ["Couches Météo", "Communes (146)"],
                horizontal=True,
                label_visibility="collapsed",
                key="wm_drawer_tab",
            )

            active_count = sum(
                1
                for spec in LAYER_SPECS
                if availability[spec.layer_id]["enabled"]
                and st.session_state.get(f"wm_chk_{spec.layer_id}")
            )
            st.markdown(
                f"<div class='wm-counter-pill'>{active_count} couche(s) active(s)</div>",
                unsafe_allow_html=True,
            )

            if drawer_tab == "Couches Météo":
                for cat_name, cat_count in CATEGORY_ORDER:
                    specs_in_cat = [
                        s
                        for s in LAYER_SPECS
                        if s.category == cat_name
                        and (not search_query or search_query in s.label.casefold() or search_query in cat_name.casefold())
                    ]
                    if search_query and not specs_in_cat:
                        continue
                    with st.expander(f"{cat_name} ({cat_count})", expanded=True):
                        for spec in specs_in_cat:
                            avail = availability[spec.layer_id]
                            st.checkbox(
                                spec.label,
                                key=f"wm_chk_{spec.layer_id}",
                                disabled=not avail["enabled"],
                                help=spec.description if avail["enabled"] else DISABLED_LAYER_TOOLTIP,
                            )
            else:
                date_records = dataset["records_by_date"].get(st.session_state.get("wm_selected_date") or "", {})
                matching = [
                    c
                    for c in sorted(commune_list, key=lambda x: str(x.get("name_fr", "")))
                    if not search_query
                    or search_query in str(c.get("name_fr", "")).casefold()
                    or search_query in str(c.get("commune_code", "")).casefold()
                    or search_query in str(c.get("province", "")).casefold()
                ]
                st.caption(f"{len(matching)} / 146 communes affichées")
                if matching:
                    pick_labels = [
                        f"{c['name_fr']} ({c['commune_code']}) — "
                        f"{(date_records.get(c['commune_code']) or {}).get('data_status', 'INDISPONIBLE')}"
                        for c in matching[:40]
                    ]
                    chosen = st.selectbox(
                        "Sélectionner une commune :",
                        pick_labels,
                        key="wm_drawer_commune_pick",
                    )
                    if st.button("Zoomer sur la commune", key="wm_btn_zoom_commune", use_container_width=True):
                        chosen_code = chosen.split("(")[-1].split(")")[0].strip()
                        match_opt = next((opt for opt in commune_choices if opt.endswith(chosen_code)), None)
                        if match_opt:
                            st.session_state["wm_pending_target_commune"] = match_opt
                            st.rerun()

    # 4. Préparation et rendu de la carte + timeline flottante
    active_view = st.session_state["wm_view"]
    active_commune_layer = _pick_active_commune_layer(active_view, availability)
    show_flood_overlay = bool(
        availability["rain_flood"]["enabled"] and st.session_state.get("wm_chk_rain_flood")
    )
    selected_date = st.session_state.get("wm_selected_date")

    enriched_geojson, legend_info = join_weather_to_geojson(
        dataset,
        selected_date,
        active_commune_layer,
    )
    # Si seule la couche inondation est cochée, titrer la légende en conséquence
    if active_commune_layer is None and show_flood_overlay:
        flood_spec = LAYER_SPEC_BY_ID["rain_flood"]
        legend_info = {
            **legend_info,
            "layer_id": "rain_flood",
            "title": flood_spec.label,
            "unit": flood_spec.unit,
            "palette": list(RAIN_RISK_PALETTE),
            "mode": "discrete",
        }

    with col_workspace:
        folium_map = build_weather_folium_map(
            enriched_geojson,
            legend_info,
            aux_layers=dataset["aux_layers"],
            show_flood_overlay=show_flood_overlay,
            target_commune_code=target_code,
            basemap_key=st.session_state["wm_basemap"],
        )
        render_map(
            folium_map,
            height=585,
            key="weather_vulnerability_folium_map",
            returned_objects=[],
        )

        # Timeline flottante bas-centre limitée aux dates réellement chargées
        with st.container(key="wm_timeline_card"):
            dates = dataset.get("dates", [])
            if dates:
                cur_idx = dates.index(selected_date) if selected_date in dates else 0
                c_prev, c_play, c_next, c_slider, c_badge = st.columns(
                    [0.45, 0.5, 0.45, 2.2, 1.8], vertical_alignment="center"
                )
                with c_prev:
                    if st.button("◀", key="wm_tl_prev", disabled=(cur_idx == 0), use_container_width=True):
                        st.session_state["wm_pending_date"] = dates[max(0, cur_idx - 1)]
                        st.rerun()
                with c_play:
                    play_lbl = "⏸" if st.session_state["wm_playing"] else "▶"
                    if st.button(
                        play_lbl,
                        key="wm_tl_play",
                        disabled=(len(dates) < 2),
                        use_container_width=True,
                        help="Lire / mettre en pause la séquence des dates disponibles",
                    ):
                        st.session_state["wm_playing"] = not st.session_state["wm_playing"]
                        if st.session_state["wm_playing"] and len(dates) >= 2:
                            st.session_state["wm_pending_date"] = dates[(cur_idx + 1) % len(dates)]
                        st.rerun()
                with c_next:
                    if st.button(
                        "▶|",
                        key="wm_tl_next",
                        disabled=(cur_idx >= len(dates) - 1),
                        use_container_width=True,
                    ):
                        st.session_state["wm_pending_date"] = dates[min(len(dates) - 1, cur_idx + 1)]
                        st.rerun()
                with c_slider:
                    picked_date = st.select_slider(
                        "Date prévue",
                        options=dates,
                        value=dates[cur_idx],
                        label_visibility="collapsed",
                        key="wm_date_slider",
                    )
                    if picked_date != selected_date:
                        st.session_state["wm_selected_date"] = picked_date
                        st.rerun()
                with c_badge:
                    st.markdown(
                        f"<div style='font-size:12px;font-weight:700;color:#0F172A;text-align:right;'>"
                        f"{html.escape(_forecast_horizon_label(selected_date, dataset.get('forecast_issued_on')))}</div>",
                        unsafe_allow_html=True,
                    )
            else:
                st.caption(
                    "⏱️ Timeline en attente : aucune date de prévision disponible dans PostgreSQL."
                )

    # 5. Synthèse temporelle Plotly uniquement si >= 2 dates réelles existent
    dates = dataset.get("dates", [])
    if len(dates) >= 2 and dataset["records"]:
        _render_temporal_summary_chart(dataset, active_view)

    # 6. Centre d'alertes actives et synthèse du risque combiné (Vue Opérationnelle)
    _render_operational_bottom_panels(alerts_df, distributions, kpis)


def _render_weather_kpi_strip(kpis: dict[str, Any], quality: dict[str, Any]) -> None:
    """Affiche la rangée de KPI dynamiques liés à la date sélectionnée."""
    avg_rain = kpis.get("avg_precip_mm")
    avg_tmax = kpis.get("avg_tmax_c")
    alerted = kpis.get("alerted_communes")
    pop_rouge = kpis.get("exposed_population_rouge")

    cov_val = f"{kpis['available_communes']} / {kpis['total_communes']}"
    cov_desc = (
        f"Insuffisantes : {kpis['insufficient_communes']} · "
        f"Indisp. : {kpis['unavailable_communes']}"
    )

    items = [
        {
            "label": "Pluie moyenne prévue",
            "value": f"{avg_rain:.1f}" if avg_rain is not None else None,
            "unit": "mm",
            "description": f"{kpis['precip_valid_count']} / {kpis['total_communes']} communes mesurées",
            "source": f"Prévision Open-Meteo · {quality.get('source_status', 'EMPTY')}",
            "icon": "🌧️",
        },
        {
            "label": "Tmax moyenne prévue",
            "value": f"{avg_tmax:.1f}" if avg_tmax is not None else None,
            "unit": "°C",
            "description": f"{kpis['tmax_valid_count']} / {kpis['total_communes']} communes mesurées",
            "source": "Prévision Open-Meteo (non historique)",
            "icon": "🌡️",
        },
        {
            "label": "Alertes & seuils P65/P80/P90",
            "value": str(alerted) if alerted is not None else None,
            "unit": "communes" if alerted is not None else "",
            "description": (
                f"Dépassements P65: {kpis['p65_exceedances']} · "
                f"P80: {kpis['p80_exceedances']} · P90: {kpis['p90_exceedances']}"
            ),
            "source": "Score ≥ 3 (DATA_AVAILABLE) & seuils clim.",
            "icon": "⚠️",
        },
        {
            "label": "Couverture & population rouge",
            "value": cov_val,
            "description": (
                f"Pop. rouge exposée : {pop_rouge:,} hab.".replace(",", " ")
                if pop_rouge is not None
                else cov_desc
            ),
            "source": cov_desc,
            "icon": "🛡️",
        },
    ]
    kpi_row(items, columns=4)


def _render_compact_date_bar(dataset: dict[str, Any], selected_date: str | None) -> None:
    """Sélecteur de date partagé pour les vues Analytique et Détaillée."""
    dates = dataset.get("dates") or []
    if len(dates) < 2:
        return
    cur_idx = dates.index(selected_date) if selected_date in dates else 0
    col_lbl, col_sel, col_info = st.columns([1.0, 1.4, 2.0], vertical_alignment="center")
    with col_lbl:
        st.markdown(
            "<div style='font-size:12px;font-weight:700;color:#0F172A;'>Date analysée (J / J+1 / J+2) :</div>",
            unsafe_allow_html=True,
        )
    with col_sel:
        picked = st.selectbox(
            "Date analysée",
            options=dates,
            index=cur_idx,
            label_visibility="collapsed",
            key="wm_mode_date_select",
        )
        if picked != selected_date:
            st.session_state["wm_pending_date"] = picked
            st.rerun()
    with col_info:
        st.caption(_forecast_horizon_label(selected_date, dataset.get("forecast_issued_on")))


def _render_operational_bottom_panels(
    alerts_df: pd.DataFrame,
    distributions: dict[str, Any],
    kpis: dict[str, Any],
) -> None:
    """Affiche le centre d'alertes actives et la répartition du risque combiné."""
    col_alert, col_risk = st.columns([1.45, 1.0], gap="medium")
    with col_alert:
        if alerts_df is not None and not alerts_df.empty:
            show_cols = [
                "commune",
                "province",
                "phénomène",
                "valeur_prévue",
                "seuil_référence",
                "date_cible",
                "niveau_alerte",
            ]
            rows = alerts_df[[c for c in show_cols if c in alerts_df.columns]].to_dict("records")
            table_card(
                f"Centre d'alertes actives ({len(rows)})",
                rows,
                height=250,
                action_label="Date active uniquement",
            )
        else:
            empty_state(
                "Centre d'alertes actives",
                "Aucun dépassement de seuil (P65/P80/P90) ni alerte score ≥ 3 détecté pour cette date.",
            )

    with col_risk:
        risk_rows = [
            {
                "Niveau / Statut": r["label"],
                "Communes": r["communes"],
                "Population 2024": f"{r['population_2024']:,}".replace(",", " "),
            }
            for r in (distributions.get("risk_level_summary") or [])
        ]
        table_card(
            f"Risque combiné & population ({kpis.get('available_communes', 0)}/146 valides)",
            risk_rows,
            height=250,
            action_label="Score stocké PostgreSQL",
        )


def _render_analytical_mode(
    *,
    dataset: dict[str, Any],
    df_date: pd.DataFrame,
    kpis: dict[str, Any],
    distributions: dict[str, Any],
    spatial_summary: dict[str, Any],
    alerts_df: pd.DataFrame,
    selected_date: str | None,
) -> None:
    """Mode Analytique : graphiques, distributions, seuils, risque combiné, spatial et comparateur."""
    if dataset.get("source_status") != "CONNECTED" or not dataset.get("records"):
        empty_state(
            "Analyses dynamiques en attente de données PostgreSQL",
            "Aucune prévision météo ou score quotidien n'est disponible. Seule l'analyse "
            "spatiale statique (zones inondables ABHL & réseau hydrographique) reste consultable ci-dessous.",
        )
    else:
        col_ts, col_sc = st.columns(2, gap="medium")
        with col_ts:
            fig_ts = build_weather_timeseries_figure(dataset)
            if fig_ts is not None:
                st.plotly_chart(fig_ts, use_container_width=True)
            else:
                empty_state("Série temporelle", "Données insuffisantes sur la période.")
        with col_sc:
            fig_sc = build_combined_score_distribution_figure(distributions)
            if fig_sc is not None:
                st.plotly_chart(fig_sc, use_container_width=True)
            else:
                empty_state("Distribution des scores (0–9)", "Aucun score DATA_AVAILABLE pour cette date.")

        fig_rain, fig_temp = build_rain_and_temp_distribution_figures(distributions)
        col_r, col_t = st.columns(2, gap="medium")
        with col_r:
            if fig_rain is not None:
                st.plotly_chart(fig_rain, use_container_width=True)
        with col_t:
            if fig_temp is not None:
                st.plotly_chart(fig_temp, use_container_width=True)

        col_thr, col_top = st.columns(2, gap="medium")
        with col_thr:
            fig_thr = build_threshold_comparison_figure(distributions)
            if fig_thr is not None:
                st.plotly_chart(fig_thr, use_container_width=True)
            else:
                empty_state("Seuils historiques P65 / P80 / P90", "Seuils climatiques non disponibles.")
            thr_rows = distributions.get("threshold_comparison") or []
            if thr_rows:
                table_card("Dépassements des seuils historiques", thr_rows, height=160)
        with col_top:
            fig_top = build_top10_exposed_figure(distributions.get("top10_exposed"))
            if fig_top is not None:
                st.plotly_chart(fig_top, use_container_width=True)
            else:
                empty_state("Top 10 des communes exposées", "Aucune commune mesurable pour cette date.")

        # Focus Risque Combiné & Communes à données insuffisantes
        insuff_df = distributions.get("insufficient_communes")
        col_rlvl, col_insuff = st.columns(2, gap="medium")
        with col_rlvl:
            risk_rows = [
                {
                    "Niveau": r["label"],
                    "Communes": r["communes"],
                    "Population 2024": f"{r['population_2024']:,}".replace(",", " "),
                }
                for r in (distributions.get("risk_level_summary") or [])
            ]
            table_card("Synthèse par niveau de risque & population", risk_rows, height=230)
        with col_insuff:
            insuff_rows = insuff_df.to_dict("records") if insuff_df is not None and not insuff_df.empty else []
            if insuff_rows:
                table_card(f"Communes DATA_INSUFFICIENT ({len(insuff_rows)})", insuff_rows, height=230)
            else:
                empty_state(
                    "Communes DATA_INSUFFICIENT",
                    f"Aucune commune DATA_INSUFFICIENT pour {selected_date or 'cette date'}.",
                )

    # Analyse spatiale (toujours disponible sur les 146 communes + couches ABHL/Hydro)
    st.markdown("### 🗺️ Analyse spatiale, points chauds & recoupement ABHL")
    c_sp1, c_sp2, c_sp3 = st.columns(3)
    c_sp1.metric("Communes en zone inondable ABHL", spatial_summary.get("flood_overlap_count", 0))
    c_sp2.metric("Communes traversées par cours d'eau", spatial_summary.get("hydro_overlap_count", 0))
    c_sp3.metric("Zones ABHL × alerte/pluie active", spatial_summary.get("flood_rain_alert_count", 0))

    col_prov, col_hot = st.columns(2, gap="medium")
    with col_prov:
        prov_df = spatial_summary.get("by_province")
        prov_rows = prov_df.to_dict("records") if prov_df is not None and not prov_df.empty else []
        table_card("Comparaison territoriale par province", prov_rows, height=260)
    with col_hot:
        hot_df = spatial_summary.get("hotspots")
        if hot_df is not None and not hot_df.empty:
            hot_cols = ["name_fr", "province", "precip_mm", "tmax_c", "score", "niveau", "flood_zone_overlap"]
            table_card(
                f"Points chauds détectés ({len(hot_df)})",
                hot_df[[c for c in hot_cols if c in hot_df.columns]].to_dict("records"),
                height=260,
            )
        else:
            empty_state(
                "Points chauds détectés",
                "Aucun point chaud détecté sur les critères actifs pour cette date.",
            )

    milieu_df = spatial_summary.get("by_milieu")
    if milieu_df is not None and not milieu_df.empty:
        table_card("Comparaison par milieu territorial (Urbaine / Mixte / Rurale)", milieu_df.to_dict("records"), height=180)

    # Comparateur de 2 à 5 communes
    st.markdown("### ⚖️ Comparateur multi-communes (2 à 5 communes)")
    commune_opts = [
        f"{row['name_fr']} ({row['province']}) — {row['commune_code']}"
        for _, row in df_date.sort_values("name_fr").iterrows()
    ]
    default_picks = commune_opts[:3] if len(commune_opts) >= 3 else commune_opts
    picked_labels = st.multiselect(
        "Sélectionner entre 2 et 5 communes à comparer :",
        options=commune_opts,
        default=default_picks,
        max_selections=5,
        key="wm_commune_comparator_select",
    )
    picked_codes = [lbl.split("—")[-1].strip() for lbl in picked_labels]
    if len(picked_codes) < 2:
        st.caption("Sélectionnez au moins 2 communes (jusqu'à 5) pour afficher la comparaison.")
    else:
        comp_df = build_commune_comparison_table(df_date, picked_codes)
        table_card("Comparaison météo, seuils climatiques et scores de risque", comp_df.to_dict("records"), height=240)
        fig_comp = build_commune_comparison_figure(comp_df)
        if fig_comp is not None:
            st.plotly_chart(fig_comp, use_container_width=True)

    if alerts_df is not None and not alerts_df.empty:
        table_card(f"Journal des alertes actives ({len(alerts_df)})", alerts_df.to_dict("records"), height=220)


def _render_detailed_mode(
    *,
    dataset: dict[str, Any],
    df_date: pd.DataFrame,
    kpis: dict[str, Any],
    distributions: dict[str, Any],
    spatial_summary: dict[str, Any],
    quality: dict[str, Any],
    selected_date: str | None,
    commune_choices: list[str],
) -> None:
    """Mode Détaillé : monitoring qualité, tableau 146 communes, sélection carte et exports CSV/PDF."""
    # 1. Monitoring qualité des données
    st.markdown("### 🧪 Monitoring qualité & fraîcheur des données")
    q1, q2, q3, q4 = st.columns(4)
    q1.metric("Statut PostgreSQL", str(quality.get("source_status", "EMPTY")))
    q2.metric("Couverture communes", f"{quality.get('covered_communes', 0)} / {quality.get('total_communes', 146)}")
    q3.metric("NULL pluie / Tmax", f"{quality.get('null_precip_count', 0)} / {quality.get('null_tmax_count', 0)}")
    q4.metric("Seuils manquants (Pluie/Chaleur)", f"{quality.get('missing_rain_thresholds', 0)} / {quality.get('missing_heat_thresholds', 0)}")
    st.caption(
        f"Émission prévision : {quality.get('forecast_issued_on') or 'Non disponible'} · "
        f"Fraîcheur : {quality.get('freshness_label')} · "
        f"DATA_AVAILABLE : {quality.get('data_available', 0)} · "
        f"DATA_INSUFFICIENT : {quality.get('data_insufficient', 0)} · "
        f"DATA_UNAVAILABLE : {quality.get('data_unavailable', 0)}"
    )
    if quality.get("error_detail"):
        st.warning(f"Détail connexion PostgreSQL : {quality['error_detail']}")

    # 2. Filtres & tri du tableau des 146 communes
    st.markdown("### 📋 Tableau analytique complet (146 communes)")
    provinces = ["Toutes"] + sorted({str(p) for p in df_date["province"].dropna().tolist()}) if not df_date.empty else ["Toutes"]
    milieux = ["Tous"] + sorted({str(m) for m in df_date["milieu"].dropna().tolist()}) if not df_date.empty else ["Tous"]
    statuses = ["Tous", "DATA_AVAILABLE", "DATA_INSUFFICIENT", "DATA_UNAVAILABLE"]
    levels = ["Tous", "rouge", "orange", "jaune", "vert"]
    sort_options = {
        "Score décroissant": "score_desc",
        "Pluie décroissante (mm)": "precip_desc",
        "Tmax décroissante (°C)": "tmax_desc",
        "Temps de trajet décroissant": "temps_desc",
        "Nom commune (A → Z)": "name_asc",
    }

    f1, f2, f3, f4, f5, f6 = st.columns([1.4, 1.0, 0.9, 1.0, 0.9, 1.1])
    search_txt = f1.text_input("Recherche commune / code", key="wm_tbl_search")
    prov_pick = f2.selectbox("Province", provinces, key="wm_tbl_province")
    mil_pick = f3.selectbox("Milieu", milieux, key="wm_tbl_milieu")
    stat_pick = f4.selectbox("Statut qualité", statuses, key="wm_tbl_status")
    lvl_pick = f5.selectbox("Niveau risque", levels, key="wm_tbl_level")
    sort_pick = f6.selectbox("Trier par", list(sort_options.keys()), key="wm_tbl_sort")
    abhl_pick = st.selectbox("Filtre territorial ABHL", ["Toutes les communes", "Zones inondables ABHL uniquement"], key="wm_tbl_abhl")

    df_filtered = filter_and_sort_communes_df(
        df_date,
        search_text=search_txt,
        province=prov_pick,
        milieu=mil_pick,
        data_status=stat_pick,
        risk_level=lvl_pick,
        abhl_only=(abhl_pick == "Zones inondables ABHL uniquement"),
        sort_by=sort_options[sort_pick],
    )

    # Exports CSV & PDF + ciblage carte
    csv_bytes = commune_dataframe_to_csv_bytes(df_filtered)
    pdf_bytes = generate_weather_pdf_report(
        dataset=dataset,
        df_date=df_date,
        kpis=kpis,
        distributions=distributions,
        spatial_summary=spatial_summary,
        quality=quality,
        selected_date=selected_date,
    )
    date_slug = (selected_date or "sans_date").replace("-", "")
    col_dl1, col_dl2, col_focus, col_btn = st.columns([1.0, 1.1, 1.6, 0.9], vertical_alignment="bottom")
    with col_dl1:
        st.download_button(
            "⬇️ Exporter CSV",
            data=csv_bytes,
            file_name=f"geovulnera_meteo_communes_{date_slug}.csv",
            mime="text/csv",
            key="wm_btn_export_csv",
            use_container_width=True,
        )
    with col_dl2:
        st.download_button(
            "📄 Rapport Analytique PDF",
            data=pdf_bytes,
            file_name=f"geovulnera_rapport_meteo_{date_slug}.pdf",
            mime="application/pdf",
            key="wm_btn_export_pdf",
            use_container_width=True,
        )

    filtered_opts = [
        f"{row['name_fr']} ({row['province']}) — {row['commune_code']}"
        for _, row in df_filtered.iterrows()
    ]
    with col_focus:
        focus_pick = st.selectbox(
            "Sélection pour ciblage carte :",
            options=filtered_opts or ["Aucune commune filtrée"],
            key="wm_tbl_focus_pick",
        )
    with col_btn:
        if st.button("📍 Voir sur carte", key="wm_btn_focus_from_table", disabled=not filtered_opts, use_container_width=True):
            chosen_code = focus_pick.split("—")[-1].strip()
            match_opt = next((opt for opt in commune_choices if opt.endswith(chosen_code)), None)
            if match_opt:
                st.session_state["wm_pending_target_commune"] = match_opt
                st.session_state["wm_pending_analysis_mode"] = "operational"
                st.rerun()

    display_cols = [
        "commune_code",
        "name_fr",
        "province",
        "milieu",
        "population_2024",
        "precip_mm",
        "rain_p65",
        "rain_p80",
        "rain_p90",
        "tmax_c",
        "delta_tmax_24h",
        "danger",
        "temps_min",
        "classe_trajet",
        "score",
        "niveau",
        "raison",
        "data_status",
        "flood_zone_overlap",
        "hydro_river_overlap",
    ]
    shown = df_filtered[[c for c in display_cols if c in df_filtered.columns]]
    st.dataframe(shown, use_container_width=True, hide_index=True, height=460)
    st.caption(f"{len(df_filtered)} / {len(df_date)} communes affichées pour la date {selected_date or 'non sélectionnée'}.")


def _render_temporal_summary_chart(dataset: dict[str, Any], active_view: str) -> None:
    dates = dataset["dates"]
    by_date = dataset["records_by_date"]

    if active_view == "temperature":
        palette = TEMP_WIND_PALETTE
        y_vals = []
        for d in dates:
            vals = [r["tmax_c"] for r in by_date[d].values() if r.get("tmax_c") is not None]
            y_vals.append(round(sum(vals) / len(vals), 2) if vals else None)
        title, y_title, color = "Évolution de la température maximale moyenne prévue (°C)", "°C", palette[2]
    elif active_view == "combined":
        palette = RAIN_RISK_PALETTE
        y_vals = []
        for d in dates:
            alerts = [
                1
                for r in by_date[d].values()
                if r.get("data_status") == "DATA_AVAILABLE" and (r.get("score") or 0) >= 3
            ]
            y_vals.append(len(alerts))
        title, y_title, color = "Communes en alerte opérationnelle (score ≥ 3, données disponibles)", "Communes", palette[2]
    else:
        palette = RAIN_RISK_PALETTE
        y_vals = []
        for d in dates:
            vals = [r["precip_mm"] for r in by_date[d].values() if r.get("precip_mm") is not None]
            y_vals.append(round(sum(vals) / len(vals), 2) if vals else None)
        title, y_title, color = "Évolution du cumul moyen de pluie prévu (mm)", "mm", palette[1]

    if all(v is None for v in y_vals):
        return

    fig = go.Figure(
        go.Scatter(
            x=dates,
            y=y_vals,
            mode="lines+markers",
            line={"color": color, "width": 2.5},
            marker={"size": 8, "color": color},
        )
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 13, "color": "#0F172A"}},
        height=210,
        margin={"l": 36, "r": 20, "t": 34, "b": 24},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#F8FAFC",
        yaxis_title=y_title,
    )
    st.plotly_chart(fig, use_container_width=True)
