"""Module SIG Météo & Vulnérabilité — GeoVulnera TTA.

Réorganisation harmonisée Wellnest :
- Barre de contrôle compacte en haut (type de carte, commune, réinitialisation)
- Bandeau KPI sobre (affiche « — » en gris sans message d'erreur lorsque vide)
- Trois onglets : « Vue cartographique », « Vue analytique », « Alertes »
- Vue cartographique : accordéon de couches replié par défaut (1 section ouverte à la fois,
  couches sans données grisées/désactivées), carte centrale (~50% largeur) avec légende
  unique intégrée en bas à droite, alertes et « Risque combiné et population » à droite.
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
from components.icons import lucide_svg, title_with_icon
from components.perf import rerun_app, rerun_fragment, run_fragment
from components.states import empty_state
from components.table_card import table_card
from jinja2 import Template
from map_utils import BASE_MAP_CONFIGS, geojson_bounds, render_map
from weather_analytics import (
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
from wellnest_theme import WELLNEST_FONT_STACK, WELLNEST_PALETTE

WEATHER_VIEWS = [
    ("rain", "Carte Pluie"),
    ("temperature", "Carte Température"),
    ("combined", "Carte Risque Combiné"),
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


def _custom_icon_tile(
    icon_name: str,
    *,
    bg_hex: str,
    fg_hex: str,
    size: int = 18,
    tile_size: int = 34,
    radius: int = 10,
) -> str:
    svg = lucide_svg(icon_name, size=size, color=fg_hex)
    return (
        f"<div style='width:{tile_size}px;height:{tile_size}px;border-radius:{radius}px;"
        f"background:{bg_hex};display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;'>"
        f"{svg}</div>"
    )


def _severity_pill_style(raw_value: Any) -> tuple[str, str]:
    txt = str(raw_value or "").strip().lower()
    if "rouge" in txt or "crit" in txt or "p90" in txt or "maximale" in txt:
        return "#FEF2F2", "#991B1B"
    if "orange" in txt or "élev" in txt or "elev" in txt or "renforc" in txt or "p80" in txt:
        return "#FFF7ED", "#9A3412"
    if "jaune" in txt or "modér" in txt or "moder" in txt or "vigil" in txt or "p65" in txt or "insufficient" in txt:
        return "#FFFBEB", "#92400E"
    if "vert" in txt or "faible" in txt or "normal" in txt or "available" in txt:
        return "#ECFDF5", "#065F46"
    return "#F1F5F9", "#334155"


def _style_weather_dataframe(df: pd.DataFrame):
    """Applique des badges pastel sémantiques sur les colonnes statut/niveau sans bloquer l'affichage."""
    if df is None or df.empty:
        return df

    def _cell_css(val: Any) -> str:
        bg, fg = _severity_pill_style(val)
        return f"background-color: {bg}; color: {fg}; font-weight: 700;"

    target_cols = [
        c
        for c in ("niveau", "niveau_risque", "niveau_alerte", "data_status")
        if c in df.columns
    ]
    styler = df.style
    if target_cols:
        styler = styler.map(_cell_css, subset=target_cols)
    return styler


def build_dark_legend_html(legend_info: dict[str, Any]) -> str:
    """Construit la légende unique intégrée bas-droite de la carte météo."""
    title = html.escape(str(legend_info.get("title") or "Couche Météo"))
    unit = html.escape(str(legend_info.get("unit") or ""))
    palette = legend_info.get("palette") or list(RAIN_RISK_PALETTE)
    mode = legend_info.get("mode", "none")
    layer_id = legend_info.get("layer_id")
    vmin = float(legend_info.get("vmin", 0.0) or 0.0)
    vmax = float(legend_info.get("vmax", 0.0) or 0.0)
    counts = legend_info.get("counts") or {}
    unavail_count = int(counts.get("unavailable", 0)) + int(counts.get("insufficient", 0))

    if layer_id == "rain_precip":
        accent_border = "rgba(56,189,248,0.55)"
        pill_txt = "#E0F2FE"
    elif layer_id in {"temp_max", "temp_heat", "temp_delta_24h"}:
        accent_border = "rgba(251,146,60,0.55)"
        pill_txt = "#FFEDD5"
    else:
        accent_border = "rgba(139,227,224,0.38)"
        pill_txt = "#D9F5F3"

    grad = ", ".join(palette)
    if mode == "discrete" and layer_id in {"combined_risk", "operational_alert"}:
        if legend_info.get("score_scale") == "0-100":
            ticks_html = (
                "<span>&lt;25 (Vert)</span><span>25–50 (Jaune)</span>"
                "<span>50–85 (Orange)</span><span>≥85 (Rouge)</span>"
            )
        else:
            ticks_html = (
                "<span>0 (Vert)</span><span>1–2 (Jaune)</span>"
                "<span>3–4 (Orange)</span><span>6–9 (Rouge)</span>"
            )
    elif mode == "discrete" and layer_id == "temp_heat":
        ticks_html = "<span>0 (&lt;P65)</span><span>1 (≥P65)</span><span>2 (≥P80)</span><span>3 (≥P90)</span>"
    elif mode == "discrete":
        ticks_html = "<span>0 (&lt;P65)</span><span>1 (≥P65)</span><span>2 (≥P80)</span><span>3 (≥P90)</span>"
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
        "<div class='tta-wx-dark-legend' style='background:#0B2235;color:#FFFFFF;"
        "padding:10px 14px;border-radius:14px;min-width:255px;max-width:320px;"
        f"border:1px solid {accent_border};box-shadow:0 8px 22px rgba(15,23,42,0.28);"
        f"font-family:{WELLNEST_FONT_STACK};'>"
        "<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;'>"
        f"<span style='font-size:11px;font-weight:700;letter-spacing:0.2px;'>{title}</span>"
        "<span style='width:8px;height:8px;border-radius:999px;background:#1E3A52;display:inline-block;'></span>"
        "</div>"
        f"<div style='height:9px;border-radius:999px;background:linear-gradient(to right,{grad});margin-bottom:5px;'></div>"
        f"<div style='display:flex;justify-content:space-between;gap:8px;font-size:10px;color:{pill_txt};margin-bottom:6px;'>{ticks_html}</div>"
        "<div style='display:flex;align-items:center;justify-content:space-between;font-size:10px;color:#CBD5E1;"
        "border-top:1px solid rgba(255,255,255,0.16);padding-top:5px;'>"
        f"<span><i style='display:inline-block;width:9px;height:9px;border-radius:2px;background:{UNAVAILABLE_COLOR};"
        "margin-right:5px;vertical-align:middle;'></i>En attente / Insuffisant</span>"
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
        "#27966F"
        if status == "DATA_AVAILABLE"
        else "#E5A13A"
        if status == "DATA_INSUFFICIENT"
        else UNAVAILABLE_COLOR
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

    r_st = props.get("rain_status")
    h_st = props.get("heat_status")
    r_dng = props.get("rain_danger_score") if r_st == "DATA_AVAILABLE" else (None if r_st is not None else props.get("rain_level"))
    h_dng = props.get("heat_danger_score") if h_st == "DATA_AVAILABLE" else (None if h_st is not None else props.get("heat_level"))
    if r_dng is not None or h_dng is not None:
        r_part = f"{r_dng}/3" if r_dng is not None else "Indisp."
        h_part = f"{h_dng}/3" if h_dng is not None else "Indisp."
        danger_txt = f"Pluie {r_part} · Chaleur {h_part}"
    else:
        danger = props.get("danger")
        danger_txt = f"{danger}/3" if danger is not None else "Indisponible"
    from score_provider import libelle_score

    score_txt = libelle_score(props) if props else "Indisponible"
    raison_txt = _safe_text(props.get("raison")) if props.get("raison") else "Indisponible"
    temps_txt = _fmt_num(props.get("temps_min"), 1, "min")
    classe_txt = f"Classe {props.get('classe_trajet')}" if props.get("classe_trajet") is not None else "Indisponible"

    return (
        f"<div style='font-family:{WELLNEST_FONT_STACK};min-width:270px;color:#1B2B3A;'>"
        "<div style='display:flex;justify-content:space-between;align-items:flex-start;gap:8px;"
        "border-bottom:1px solid #E6EBEF;padding-bottom:6px;margin-bottom:6px;'>"
        f"<div><div style='font-weight:700;font-size:13px;'>{name}</div>"
        f"<div style='font-size:11px;color:#7C8B99;'>{code} · {province} ({milieu})</div></div>"
        f"<span style='background:{status_badge_color};color:#FFF;padding:2px 8px;border-radius:999px;"
        f"font-size:10px;font-weight:700;white-space:nowrap;'>{status}</span></div>"
        f"<div style='font-size:11px;color:#7C8B99;margin-bottom:6px;'>"
        f"<b>Date prévue :</b> {target_date} · <b>Émise :</b> {issued_on}</div>"
        "<table style='width:100%;font-size:11.5px;border-collapse:collapse;'>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'>Pluie prévue</td><td style='text-align:right;font-weight:600;'>{precip_txt}</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'>Seuils pluie (P65/80/90)</td><td style='text-align:right;'>{rain_thr_txt}</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'>Tmax prévue (Δ24h)</td><td style='text-align:right;font-weight:600;'>{tmax_txt} ({delta_txt})</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'>Seuils chaleur (P65/80/90)</td><td style='text-align:right;'>{heat_thr_txt}</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:4px 0 2px;border-top:1px dotted #E6EBEF;'><b>Danger météo</b></td>"
        f"<td style='text-align:right;font-weight:700;padding-top:4px;border-top:1px dotted #E6EBEF;'>{danger_txt}</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'><b>Score global (Météo×Trajet)</b></td>"
        f"<td style='text-align:right;font-weight:700;'>{score_txt}</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'>Accessibilité ORS v2</td><td style='text-align:right;'>{temps_txt} ({classe_txt})</td></tr>"
        f"<tr><td style='color:#7C8B99;padding:2px 0;'>Raison dominante (D-018)</td><td style='text-align:right;'>{raison_txt}</td></tr>"
        "</table></div>"
    )


def _add_weather_map_hud(
    folium_map: folium.Map,
    legend_info: dict[str, Any],
    full_bounds: list[list[float]],
    base_layers: dict[str, Any],
) -> None:
    """Ajoute les contrôles blancs (bas-gauche) et la légende unique intégrée (bas-droite)."""
    legend_html = build_dark_legend_html(legend_info)
    map_var = folium_map.get_name()
    std_var = base_layers["standard"].get_name() if "standard" in base_layers else ""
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
                    bottom: 18px;
                    left: 14px;
                    z-index: 9999;
                    display: flex;
                    flex-direction: column;
                    gap: 6px;
                }}
                .tta-wx-ctrl-btn {{
                    width: 34px;
                    height: 34px;
                    background: #FFFFFF;
                    color: #1E3A52;
                    border: 1px solid #E6EBEF;
                    border-radius: 10px;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    font-size: 15px;
                    font-weight: 700;
                    cursor: pointer;
                    box-shadow: 0 2px 8px rgba(30, 58, 82, 0.14);
                }}
                .tta-wx-ctrl-btn:hover {{
                    background: #D9F5F3;
                    color: #1E3A52;
                }}
                .tta-wx-legend-wrap {{
                    position: fixed;
                    bottom: 18px;
                    right: 14px;
                    z-index: 9999;
                }}
                </style>
                <div class="tta-wx-ctrl-stack">
                    <button type="button" class="tta-wx-ctrl-btn" title="Changer le fond de carte" onclick="ttaWxCycleBasemap()">{lucide_svg("layers", size=15, color="#1E3A52")}</button>
                    <button type="button" class="tta-wx-ctrl-btn" title="Réinitialiser l'emprise TTA" onclick="ttaWxResetExtent()">{lucide_svg("compass", size=15, color="#1E3A52")}</button>
                    <button type="button" class="tta-wx-ctrl-btn" title="Zoom avant" onclick="{map_var}.zoomIn()">+</button>
                    <button type="button" class="tta-wx-ctrl-btn" title="Zoom arrière" onclick="{map_var}.zoomOut()">−</button>
                </div>
                <div class="tta-wx-legend-wrap">
                    {legend_html}
                </div>
                {{% endmacro %}}
                {{% macro script(this, kwargs) %}}
                var _ttaWxBaseKeys = ['standard', 'satellite', 'dark', 'terrain'];
                var _ttaWxBaseIdx = 0;
                function ttaWxCycleBasemap() {{
                    var m = {map_var};
                    var refs = {{
                        'standard': {std_var or 'null'},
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
                {{% endmacro %}}
                """
            )

    folium_map.add_child(WeatherHudElement())


@st.cache_data(show_spinner=False)
def _cached_simplified_geometries_by_code(
    geojson: dict[str, Any],
    feature_count: int,
) -> dict[str, Any]:
    del feature_count
    try:
        from shapely import coverage_simplify
        from shapely.geometry import mapping, shape

        feats = geojson.get("features") or []
        geoms = [shape(f["geometry"]) for f in feats if f.get("geometry")]
        codes = [str((f.get("properties") or {}).get("commune_code") or "") for f in feats if f.get("geometry")]
        if not geoms:
            return {}
        simplified = coverage_simplify(geoms, 0.0015, simplify_boundary=True)
        return {code: mapping(geom) for code, geom in zip(codes, simplified)}
    except Exception:
        return {}


def build_weather_folium_map(
    enriched_geojson: dict[str, Any],
    legend_info: dict[str, Any],
    *,
    aux_layers: dict[str, Any] | None = None,
    show_flood_overlay: bool = False,
    target_commune_code: str | None = None,
    basemap_key: str = "standard",
) -> folium.Map:
    """Construit la carte Folium Météo & Vulnérabilité pour les 146 communes."""
    folium_map = folium.Map(
        location=[35.25, -5.25],
        zoom_start=8,
        tiles=None,
        zoom_control=False,
        control_scale=False,
    )

    base_layers: dict[str, Any] = {}
    for key in ("standard", "satellite", "dark", "terrain"):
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

    raw_features = enriched_geojson.get("features", [])
    geom_by_code = (
        _cached_simplified_geometries_by_code(enriched_geojson, len(raw_features))
        if len(raw_features) >= 50
        else {}
    )
    display_features = []
    for feature in raw_features:
        props = dict(feature.get("properties") or {})
        props["_popup_html"] = _commune_popup_html(props)
        code = str(props.get("commune_code") or "")
        display_features.append(
            {
                "type": "Feature",
                "properties": props,
                "geometry": geom_by_code.get(code) or feature.get("geometry"),
            }
        )
    display_geojson = {"type": "FeatureCollection", "features": display_features}

    border_color = "#FFFFFF" if basemap_key in {"satellite", "dark"} else "#334155"

    def style_fn(feature: dict[str, Any]) -> dict[str, Any]:
        props = feature.get("properties") or {}
        is_target = target_commune_code and props.get("commune_code") == target_commune_code
        return {
            "fillColor": props.get("_fill_color", UNAVAILABLE_COLOR),
            "fillOpacity": 0.76,
            "color": WELLNEST_PALETTE["navy"] if is_target else border_color,
            "weight": 2.8 if is_target else 1.0,
            "lineJoin": "round",
            "lineCap": "round",
            "opacity": 0.95,
        }

    def highlight_fn(_feature: dict[str, Any]) -> dict[str, Any]:
        return {
            "weight": 2.4,
            "color": WELLNEST_PALETTE["navy"],
            "fillOpacity": 0.86,
        }

    folium.GeoJson(
        display_geojson,
        name="Communes TTA (146)",
        smooth_factor=0,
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

    st.session_state.setdefault("wm_view", "rain")
    st.session_state.setdefault("wm_layer_search", "")
    st.session_state.setdefault("wm_open_accordion", None)  # Replié par défaut, 1 seule section ouverte
    st.session_state.setdefault("wm_target_commune", "Toutes les communes")
    st.session_state.setdefault("wm_basemap", "standard")
    if st.session_state.get("wm_basemap") == "light":
        st.session_state["wm_basemap"] = "standard"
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

    for spec in LAYER_SPECS:
        key = f"wm_chk_{spec.layer_id}"
        is_enabled = availability[spec.layer_id]["enabled"]
        if key not in st.session_state:
            st.session_state[key] = (
                is_enabled and spec.layer_id in {"rain_precip", "rain_flood"}
            )
        elif not is_enabled:
            st.session_state[key] = False


def _reset_weather_controls() -> None:
    for spec in LAYER_SPECS:
        st.session_state[f"wm_chk_{spec.layer_id}"] = False
    st.session_state["wm_target_commune"] = "Toutes les communes"
    st.session_state["wm_layer_search"] = ""
    st.session_state["wm_open_accordion"] = None


def _apply_view_default_layers(view_id: str, availability: dict[str, dict[str, Any]]) -> None:
    for spec in LAYER_SPECS:
        st.session_state[f"wm_chk_{spec.layer_id}"] = False
    primary = DEFAULT_LAYER_BY_VIEW.get(view_id)
    if primary and availability.get(primary, {}).get("enabled"):
        st.session_state[f"wm_chk_{primary}"] = True
    if view_id == "rain" and availability.get("rain_flood", {}).get("enabled"):
        st.session_state["wm_chk_rain_flood"] = True


def _pick_active_commune_layer(view_id: str, availability: dict[str, dict[str, Any]]) -> str | None:
    view_priority = [s.layer_id for s in LAYER_SPECS if s.view_id == view_id and s.mode != "overlay"]
    other_layers = [s.layer_id for s in LAYER_SPECS if s.view_id != view_id and s.mode != "overlay"]
    for layer_id in [*view_priority, *other_layers]:
        if availability.get(layer_id, {}).get("enabled") and st.session_state.get(f"wm_chk_{layer_id}"):
            return layer_id
    return None


def _forecast_horizon_label(selected_date: str | None, issued_on: str | None) -> str:
    if not selected_date:
        return "Aucune date active"
    if not issued_on:
        return f"Date : {selected_date}"
    try:
        delta = (date.fromisoformat(selected_date) - date.fromisoformat(issued_on)).days
        horizon = f"J+{delta}" if delta > 0 else ("J" if delta == 0 else f"J{delta}")
    except ValueError:
        horizon = "Prévision"
    return f"{selected_date} ({horizon})"


def _render_weather_kpi_strip(kpis: dict[str, Any], quality: dict[str, Any]) -> None:
    """KPI météo thématiques avec bordure d'accent supérieure et badges icône dédiés."""
    avg_rain = kpis.get("avg_precip_mm")
    avg_tmax = kpis.get("avg_tmax_c")
    alerted = kpis.get("alerted_communes")
    pop_rouge = kpis.get("exposed_population_rouge")
    has_avail = kpis.get("available_communes", 0) > 0

    cards = [
        (
            "cloud-rain",
            "#0284C7",
            "#E0F2FE",
            "Pluie moyenne prévue",
            f"{avg_rain:.1f} mm" if avg_rain is not None else "—",
            avg_rain is not None,
            f"{kpis['precip_valid_count']} / {kpis['total_communes']} communes mesurées"
            if kpis.get("precip_valid_count", 0) > 0
            else "En attente de prévisions Open-Meteo",
        ),
        (
            "thermometer",
            "#EA580C",
            "#FFEDD5",
            "Tmax moyenne prévue",
            f"{avg_tmax:.1f} °C" if avg_tmax is not None else "—",
            avg_tmax is not None,
            f"{kpis['tmax_valid_count']} / {kpis['total_communes']} communes mesurées"
            if kpis.get("tmax_valid_count", 0) > 0
            else "En attente de prévisions Open-Meteo",
        ),
        (
            "bell",
            "#DC2626",
            "#FEE2E2",
            "Communes alertées (Score ≥ 3)",
            f"{alerted}" if alerted is not None else "—",
            alerted is not None,
            f"P65: {kpis['p65_exceedances']} · P80: {kpis['p80_exceedances']} · P90: {kpis['p90_exceedances']}"
            if has_avail
            else "Aucun dépassement mesuré",
        ),
        (
            "shield-alert",
            "#0D5C75",
            "#CCFBF1",
            "Couverture & population rouge",
            f"{kpis['available_communes']} / {kpis['total_communes']}" if has_avail else "—",
            has_avail,
            f"Pop. rouge : {pop_rouge:,} hab.".replace(",", " ")
            if pop_rouge is not None
            else f"Statut PostgreSQL : {quality.get('source_status', 'EMPTY')}",
        ),
    ]

    cols = st.columns(4, gap="medium")
    for col, (icon_name, accent_hex, badge_bg, lbl, val, is_valid, sub) in zip(cols, cards, strict=True):
        val_col = accent_hex if is_valid else "#64748B"
        tile = _custom_icon_tile(icon_name, bg_hex=badge_bg, fg_hex=accent_hex, size=18, tile_size=34, radius=10)
        with col:
            st.markdown(
                f"""
                <div class="tta-kpi" style="border-top:3px solid {accent_hex};">
                    <div class="tta-kpi-heading">
                        {tile}
                        <div class="tta-kpi-label">{html.escape(lbl)}</div>
                    </div>
                    <div class="tta-kpi-value" style="color:{val_col};">{html.escape(val)}</div>
                    <div class="tta-kpi-description">{html.escape(sub)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_compact_date_bar(dataset: dict[str, Any], selected_date: str | None) -> None:
    dates = dataset.get("dates") or []
    if len(dates) < 2:
        return
    cur_idx = dates.index(selected_date) if selected_date in dates else 0
    col_lbl, col_sel, col_info = st.columns([1.0, 1.3, 2.0], vertical_alignment="center")
    with col_lbl:
        st.markdown(
            "<div style='font-size:12px;font-weight:700;color:#1B2B3A;'>Date analysée (J / J+1 / J+2) :</div>",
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
        st.markdown(
            f"<span class='wellnest-date-pill'>{html.escape(_forecast_horizon_label(selected_date, dataset.get('forecast_issued_on')))}</span>",
            unsafe_allow_html=True,
        )


def _render_single_open_accordion(
    availability: dict[str, dict[str, Any]],
) -> None:
    """Accordéon de couches replié par défaut : une seule section ouverte à la fois."""
    search_query = st.text_input(
        "Rechercher",
        placeholder="Rechercher une couche...",
        label_visibility="collapsed",
        key="wm_layer_search",
    ).strip().casefold()

    active_count = sum(
        1
        for spec in LAYER_SPECS
        if availability[spec.layer_id]["enabled"]
        and st.session_state.get(f"wm_chk_{spec.layer_id}")
    )
    st.markdown(
        f"<div style='display:inline-block;background:#D9F5F3;color:#1E3A52;border-radius:999px;"
        f"padding:3px 10px;font-size:11px;font-weight:700;margin:4px 0 8px;'>{active_count} couche(s) active(s)</div>",
        unsafe_allow_html=True,
    )

    open_cat = st.session_state.get("wm_open_accordion")

    for cat_name, cat_count in CATEGORY_ORDER:
        specs_in_cat = [
            s
            for s in LAYER_SPECS
            if s.category == cat_name
            and (
                not search_query
                or search_query in s.label.casefold()
                or search_query in cat_name.casefold()
            )
        ]
        if search_query and not specs_in_cat:
            continue

        is_open = (open_cat == cat_name) or bool(search_query)
        enabled_in_cat = sum(1 for s in specs_in_cat if availability[s.layer_id]["enabled"])
        arrow = "−" if is_open else "+"
        btn_lbl = f"{arrow} {cat_name} ({enabled_in_cat}/{cat_count})"

        if st.button(
            btn_lbl,
            key=f"wm_acc_btn_{cat_name}",
            use_container_width=True,
            type="secondary",
        ):
            st.session_state["wm_open_accordion"] = None if open_cat == cat_name else cat_name
            rerun_fragment()

        if is_open:
            with st.container():
                for spec in specs_in_cat:
                    avail = availability[spec.layer_id]
                    is_disabled = not avail["enabled"]
                    st.checkbox(
                        spec.label,
                        key=f"wm_chk_{spec.layer_id}",
                        disabled=is_disabled,
                        help=spec.description if not is_disabled else DISABLED_LAYER_TOOLTIP,
                    )
                    if is_disabled:
                        st.markdown(
                            "<div style='font-size:10px;color:#94A3B8;margin:-6px 0 6px 24px;'>"
                            "Indisponible (sans données)</div>",
                            unsafe_allow_html=True,
                        )


def render_weather_vulnerability_map(
    communes: list[dict[str, Any]] | None = None,
    commune_geojson: dict[str, Any] | None = None,
    facilities: list[dict[str, Any]] | None = None,
    *,
    dataset: dict[str, Any] | None = None,
) -> None:
    """Rend la page Carte Météo & Vulnérabilité (3 onglets : Carte, Analytique, Alertes)."""
    del facilities
    if dataset is None:
        dataset = get_weather_gis_dataset()

    _init_weather_session_state(dataset)
    availability = dataset["layer_availability"]

    st.markdown(
        """
        <style>
        .st-key-wm_top_control_bar [role="radiogroup"] {
            gap: 8px !important;
            flex-wrap: wrap;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label {
            border: 1px solid #E2E8F0 !important;
            border-radius: 999px !important;
            padding: 6px 14px !important;
            margin: 0 !important;
            background: #F8FAFC !important;
            font-size: 12.5px !important;
            font-weight: 600 !important;
            color: #334155 !important;
            transition: all 140ms ease;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label > div:first-child,
        .st-key-wm_top_control_bar [role="radiogroup"] input[type="radio"] {
            display: none !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:nth-child(1):hover {
            background: #F0F9FF !important;
            border-color: #BAE6FD !important;
            color: #0284C7 !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:nth-child(1):has(input:checked) {
            background: #0284C7 !important;
            border-color: #0284C7 !important;
            color: #FFFFFF !important;
            box-shadow: 0 3px 10px rgba(2, 132, 199, 0.24) !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:nth-child(2):hover {
            background: #FFF7ED !important;
            border-color: #FED7AA !important;
            color: #EA580C !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:nth-child(2):has(input:checked) {
            background: #EA580C !important;
            border-color: #EA580C !important;
            color: #FFFFFF !important;
            box-shadow: 0 3px 10px rgba(234, 88, 12, 0.24) !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:nth-child(3):hover {
            background: #FEF2F2 !important;
            border-color: #FECACA !important;
            color: #DC2626 !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:nth-child(3):has(input:checked) {
            background: linear-gradient(135deg, #DC2626 0%, #0D5C75 100%) !important;
            border-color: #0D5C75 !important;
            color: #FFFFFF !important;
            box-shadow: 0 3px 10px rgba(13, 92, 117, 0.26) !important;
        }
        .st-key-wm_top_control_bar [role="radiogroup"] label:has(input:checked) :is(span, p, div) {
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }
        .st-key-wm_left_drawer [data-testid="stCheckbox"]:has(input:disabled) {
            opacity: 0.55;
            cursor: not-allowed;
        }
        .st-key-wm_left_drawer button[kind="secondary"] {
            justify-content: flex-start !important;
            text-align: left !important;
            background: #F8FAFC !important;
            border: 1px solid #E2E8F0 !important;
            color: #0B2235 !important;
            font-size: 12px !important;
            font-weight: 700 !important;
            margin-bottom: 4px !important;
        }
        .st-key-wm_alerts_severity_filter [role="radiogroup"] {
            gap: 6px !important;
            flex-wrap: wrap;
        }
        .st-key-wm_alerts_severity_filter [role="radiogroup"] label {
            border: 1px solid #E2E8F0 !important;
            border-radius: 999px !important;
            padding: 4px 12px !important;
            margin: 0 !important;
            background: #F8FAFC !important;
            font-size: 12px !important;
            font-weight: 600 !important;
            color: #334155 !important;
        }
        .st-key-wm_alerts_severity_filter [role="radiogroup"] label > div:first-child,
        .st-key-wm_alerts_severity_filter [role="radiogroup"] input[type="radio"] {
            display: none !important;
        }
        .st-key-wm_alerts_severity_filter [role="radiogroup"] label:has(input:checked) {
            background: #0D5C75 !important;
            border-color: #0D5C75 !important;
            color: #FFFFFF !important;
        }
        .st-key-wm_alerts_severity_filter [role="radiogroup"] label:has(input:checked) :is(span, p, div) {
            color: #FFFFFF !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    commune_list = communes or dataset["communes"]
    commune_choices = ["Toutes les communes"] + [
        f"{c['name_fr']} ({c['province']}) — {c['commune_code']}"
        for c in sorted(commune_list, key=lambda x: str(x.get("name_fr", "")))
    ]

    # 1. Barre de contrôle compacte en haut : type de carte, commune et réinitialisation
    with st.container(border=True, key="wm_top_control_bar"):
        col_views, col_target, col_reset = st.columns(
            [2.05, 1.35, 0.7],
            vertical_alignment="center",
        )
        with col_views:
            current_view_label = VIEW_KEY_TO_LABEL[st.session_state["wm_view"]]
            picked_view_label = st.radio(
                "Type de carte météo :",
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

        with col_target:
            selected_target = st.selectbox(
                "Commune ciblée",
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

        with col_reset:
            st.button(
                "Réinitialiser",
                icon=":material/restart_alt:",
                key="wm_btn_clear",
                on_click=_reset_weather_controls,
                use_container_width=True,
                help="Réinitialiser les couches, filtres et accordéons",
            )

    # Calcul unifié sur la date active
    selected_date = st.session_state.get("wm_selected_date")
    df_date = build_date_commune_dataframe(dataset, selected_date)
    kpis = compute_weather_kpis(dataset, df_date, selected_date)
    distributions = compute_distributions_and_top10(df_date)
    spatial_summary = compute_spatial_hotspots_and_territorial_summary(df_date)
    alerts_df = build_alert_center_rows(df_date, selected_date)
    quality = compute_data_quality_summary(dataset, df_date, selected_date)

    # 2. KPI compacts (« — » en gris si sans données, jamais de grands bandeaux d'erreur)
    _render_weather_kpi_strip(kpis, quality)

    # 3. Trois onglets : Vue cartographique | Vue analytique | Alertes
    tab_map, tab_analytical, tab_alerts = st.tabs(
        ["Vue cartographique", "Vue analytique", "Alertes"]
    )

    def _render_weather_map_tab() -> None:
        col_drawer, col_map_center, col_right_panels = st.columns(
            [0.85, 2.0, 1.15],
            gap="medium",
        )

        with col_drawer:
            with st.container(border=True, key="wm_left_drawer"):
                st.markdown(title_with_icon("layers", "Couches Météo", tone="blue", size=17, tile_size=30), unsafe_allow_html=True)
                _render_single_open_accordion(availability)

        active_view = st.session_state["wm_view"]
        active_commune_layer = _pick_active_commune_layer(active_view, availability)
        show_flood_overlay = bool(
            availability["rain_flood"]["enabled"] and st.session_state.get("wm_chk_rain_flood")
        )
        enriched_geojson, legend_info = join_weather_to_geojson(
            dataset,
            selected_date,
            active_commune_layer,
        )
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

        with col_map_center:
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
                height=540,
                key="weather_vulnerability_folium_map",
                returned_objects=[],
            )

            # Timeline compacte bas-centre
            dates = dataset.get("dates", [])
            if dates:
                with st.container(border=True, key="wm_timeline_card"):
                    cur_idx = dates.index(selected_date) if selected_date in dates else 0
                    c_prev, c_next, c_slider, c_badge = st.columns(
                        [0.45, 0.45, 2.2, 1.5], vertical_alignment="center"
                    )
                    with c_prev:
                        if st.button("Préc.", key="wm_tl_prev", disabled=(cur_idx == 0), use_container_width=True):
                            st.session_state["wm_pending_date"] = dates[max(0, cur_idx - 1)]
                            rerun_app()
                    with c_next:
                        if st.button(
                            "Suiv.",
                            key="wm_tl_next",
                            disabled=(cur_idx >= len(dates) - 1),
                            use_container_width=True,
                        ):
                            st.session_state["wm_pending_date"] = dates[min(len(dates) - 1, cur_idx + 1)]
                            rerun_app()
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
                            rerun_app()
                    with c_badge:
                        st.markdown(
                            f"<div style='text-align:right;'><span class='wellnest-date-pill'>"
                            f"{html.escape(_forecast_horizon_label(selected_date, dataset.get('forecast_issued_on')))}</span></div>",
                            unsafe_allow_html=True,
                        )
            else:
                st.caption("Horizon temporel : aucune prévision active — couches statiques ABHL consultables.")

        with col_right_panels:
            # 1. Card Alertes actives avec badge crimson dédié
            alert_rows_list = (
                alerts_df.to_dict("records")
                if alerts_df is not None and not alerts_df.empty
                else []
            )
            with st.container(border=True, key="wm_right_alerts_card"):
                if alert_rows_list:
                    hdr_badge = (
                        "<span style='background:#FEF2F2;color:#DC2626;border:1px solid #FECACA;"
                        "border-radius:999px;padding:3px 10px;font-size:11px;font-weight:700;'>"
                        f"{len(alert_rows_list)} active(s)</span>"
                    )
                    hdr_tile = _custom_icon_tile("bell", bg_hex="#FEE2E2", fg_hex="#DC2626", size=16, tile_size=30, radius=9)
                else:
                    hdr_badge = (
                        "<span style='background:#ECFDF5;color:#065F46;border:1px solid #A7F3D0;"
                        "border-radius:999px;padding:3px 10px;font-size:11px;font-weight:700;'>RAS</span>"
                    )
                    hdr_tile = _custom_icon_tile("bell", bg_hex="#FEF2F2", fg_hex="#DC2626", size=16, tile_size=30, radius=9)

                st.markdown(
                    f"<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;'>"
                    f"<div style='display:flex;align-items:center;gap:9px;font-weight:700;font-size:13.5px;color:#0B2235;'>"
                    f"{hdr_tile}<span>Alertes actives ({len(alert_rows_list)})</span></div>{hdr_badge}</div>",
                    unsafe_allow_html=True,
                )

                if alert_rows_list:
                    rows_html = ""
                    for item in alert_rows_list[:6]:
                        sev_bg, sev_fg = _severity_pill_style(item.get("niveau_alerte"))
                        phenom = str(item.get("phénomène") or "Météo")
                        ph_bg, ph_fg = (
                            ("#F0F9FF", "#0284C7")
                            if "Pluie" in phenom
                            else ("#FFF7ED", "#EA580C")
                            if "Chaleur" in phenom
                            else ("#FEF2F2", "#DC2626")
                        )
                        rows_html += (
                            "<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;"
                            "padding:7px 9px;margin-bottom:6px;border-radius:9px;background:#F8FAFC;border:1px solid #E2E8F0;'>"
                            "<div style='min-width:0;'>"
                            f"<div style='font-size:12px;font-weight:700;color:#0B2235;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;'>"
                            f"{_safe_text(item.get('commune'))}</div>"
                            "<div style='display:flex;align-items:center;gap:5px;margin-top:2px;'>"
                            f"<span style='background:{ph_bg};color:{ph_fg};border-radius:999px;padding:1px 7px;font-size:10px;font-weight:700;'>{_safe_text(phenom)}</span>"
                            f"<span style='font-size:10.5px;color:#475569;font-weight:600;'>{_safe_text(item.get('valeur_prévue'))}</span>"
                            "</div></div>"
                            f"<span style='background:{sev_bg};color:{sev_fg};border-radius:999px;padding:2px 8px;font-size:10px;font-weight:700;white-space:nowrap;'>"
                            f"{_safe_text(item.get('niveau_alerte'))}</span></div>"
                        )
                    st.markdown(f"<div style='max-height:220px;overflow-y:auto;'>{rows_html}</div>", unsafe_allow_html=True)
                else:
                    st.markdown(
                        "<div style='background:#F8FAFC;border:1px dashed #CBD5E1;border-radius:10px;"
                        "padding:12px;font-size:12px;color:#475569;line-height:1.45;'>"
                        "Aucune alerte météorologique active sur la date affichée (prévisions en attente ou seuils P65/P80/P90 non franchis)."
                        "</div>",
                        unsafe_allow_html=True,
                    )

            # 2. Card « Risque combiné et population » avec pastilles colorées sémantiques
            with st.container(border=True, key="wm_right_risk_pop_card"):
                rp_tile = _custom_icon_tile("users", bg_hex="#CCFBF1", fg_hex="#0D5C75", size=16, tile_size=30, radius=9)
                avail_cnt = int(kpis.get("available_communes", 0) or 0)
                st.markdown(
                    f"<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;'>"
                    f"<div style='display:flex;align-items:center;gap:9px;font-weight:700;font-size:13.5px;color:#0B2235;'>"
                    f"{rp_tile}<span>Risque combiné et population</span></div>"
                    f"<span style='background:#F0FDFA;color:#0D5C75;border:1px solid #99F6E4;border-radius:999px;padding:3px 10px;font-size:11px;font-weight:700;'>"
                    f"{avail_cnt}/146 valides</span></div>",
                    unsafe_allow_html=True,
                )

                tier_styles = {
                    "rouge": ("#FEF2F2", "#FEE2E2", "#991B1B", "#DC2626"),
                    "orange": ("#FFF7ED", "#FFEDD5", "#9A3412", "#F97316"),
                    "jaune": ("#FFFBEB", "#FEF3C7", "#92400E", "#F59E0B"),
                    "vert": ("#ECFDF5", "#D1FAE5", "#065F46", "#10B981"),
                }
                summary_rows = distributions.get("risk_level_summary") or []
                if summary_rows:
                    tier_html = ""
                    for r in summary_rows:
                        niv = str(r.get("niveau") or "")
                        row_bg, pill_bg, pill_fg, dot_hex = tier_styles.get(
                            niv, ("#F8FAFC", "#F1F5F9", "#334155", "#64748B")
                        )
                        pop_str = f"{int(r.get('population_2024') or 0):,}".replace(",", " ")
                        tier_html += (
                            f"<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;"
                            f"padding:6px 10px;margin-bottom:5px;border-radius:9px;background:{row_bg};border:1px solid #E2E8F0;'>"
                            f"<span style='display:inline-flex;align-items:center;gap:6px;background:{pill_bg};color:{pill_fg};"
                            f"border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700;'>"
                            f"<i style='width:7px;height:7px;border-radius:999px;background:{dot_hex};display:inline-block;'></i>"
                            f"{_safe_text(r.get('label'))}</span>"
                            "<span style='text-align:right;font-size:11px;color:#0B2235;'>"
                            f"<b>{int(r.get('communes') or 0)}</b> com. · <span style='color:#475569;'>{pop_str} hab.</span>"
                            "</span></div>"
                        )
                    st.markdown(tier_html, unsafe_allow_html=True)
                else:
                    st.caption("Résumé indisponible.")

    with tab_map:
        run_fragment(_render_weather_map_tab)

    with tab_analytical:
        _render_compact_date_bar(dataset, selected_date)
        _render_analytical_mode(
            dataset=dataset,
            df_date=df_date,
            kpis=kpis,
            distributions=distributions,
            spatial_summary=spatial_summary,
            quality=quality,
            selected_date=selected_date,
            commune_choices=commune_choices,
        )

    with tab_alerts:
        _render_alerts_tab(alerts_df, df_date, selected_date, kpis=kpis, quality=quality)


def _render_analytical_mode(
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
    """Onglet Vue analytique : séries, distributions, province, milieu, points chauds et exports."""
    if dataset.get("source_status") == "CONNECTED" and dataset.get("records"):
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
            thr_rows = distributions.get("threshold_comparison") or []
            if thr_rows:
                table_card("Dépassements des seuils historiques", thr_rows, height=160)
        with col_top:
            fig_top = build_top10_exposed_figure(distributions.get("top10_exposed"))
            if fig_top is not None:
                st.plotly_chart(fig_top, use_container_width=True)

        insuff_df = distributions.get("insufficient_communes")
        insuff_rows = insuff_df.to_dict("records") if insuff_df is not None and not insuff_df.empty else []
        if insuff_rows:
            table_card(f"Communes DATA_INSUFFICIENT ({len(insuff_rows)})", insuff_rows, height=210)
    else:
        st.caption(
            "Prévisions PostgreSQL en attente : les comparaisons spatiales et couches statiques "
            "ABHL / hydrographie ci-dessous restent disponibles."
        )

    # Tableaux déplacés dans Vue analytique : par province, par milieu et points chauds
    st.markdown("### Analyse territoriale : province, milieu et points chauds")
    spatial_cards = [
        ("Zones inondables ABHL", spatial_summary.get("flood_overlap_count", 0), "#0284C7", "#E0F2FE", "waves"),
        ("Communes traversées par oueds", spatial_summary.get("hydro_overlap_count", 0), "#0D5C75", "#CCFBF1", "map-pin"),
        ("Zones ABHL × alerte pluie", spatial_summary.get("flood_rain_alert_count", 0), "#DC2626", "#FEE2E2", "shield-alert"),
    ]
    sp_cols = st.columns(3, gap="medium")
    for col, (lbl, val, accent_hex, badge_bg, ic_name) in zip(sp_cols, spatial_cards, strict=True):
        tile = _custom_icon_tile(ic_name if ic_name != "waves" else "cloud-rain", bg_hex=badge_bg, fg_hex=accent_hex, size=17, tile_size=32, radius=9)
        with col:
            st.markdown(
                f"<div style='background:#FFFFFF;border:1px solid #E2E8F0;border-top:3px solid {accent_hex};"
                "border-radius:12px;padding:12px 14px;box-shadow:0 2px 8px rgba(15,23,42,0.04);'>"
                f"<div style='display:flex;align-items:center;gap:9px;margin-bottom:6px;'>{tile}"
                f"<span style='font-size:12px;font-weight:700;color:#334155;'>{html.escape(lbl)}</span></div>"
                f"<div style='font-size:22px;font-weight:800;color:#0B2235;'>{int(val)}</div>"
                "</div>",
                unsafe_allow_html=True,
            )

    col_prov, col_hot = st.columns(2, gap="medium")
    with col_prov:
        prov_df = spatial_summary.get("by_province")
        prov_rows = prov_df.to_dict("records") if prov_df is not None and not prov_df.empty else []
        table_card("Tableau par province", prov_rows, height=250)
    with col_hot:
        hot_df = spatial_summary.get("hotspots")
        if hot_df is not None and not hot_df.empty:
            hot_cols = ["name_fr", "province", "precip_mm", "tmax_c", "score", "niveau", "flood_zone_overlap"]
            table_card(
                f"Points chauds détectés ({len(hot_df)})",
                hot_df[[c for c in hot_cols if c in hot_df.columns]].to_dict("records"),
                height=250,
            )
        else:
            table_card("Points chauds détectés (0)", [], height=150)

    milieu_df = spatial_summary.get("by_milieu")
    if milieu_df is not None and not milieu_df.empty:
        table_card("Tableau par milieu territorial", milieu_df.to_dict("records"), height=180)

    # Comparateur multi-communes
    with st.expander("Comparateur multi-communes (2 à 5 communes)", expanded=False):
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
        if len(picked_codes) >= 2:
            comp_df = build_commune_comparison_table(df_date, picked_codes)
            table_card("Comparaison météo, seuils et scores", comp_df.to_dict("records"), height=220)
            fig_comp = build_commune_comparison_figure(comp_df)
            if fig_comp is not None:
                st.plotly_chart(fig_comp, use_container_width=True)
        else:
            st.caption("Sélectionnez au moins 2 communes (jusqu'à 5).")

    # Tableau complet des 146 communes, qualité PostgreSQL et exports CSV/PDF (repliable)
    with st.expander("Données détaillées des 146 communes, qualité PostgreSQL & exports CSV/PDF", expanded=False):
        q1, q2, q3, q4 = st.columns(4)
        q1.metric("Statut PostgreSQL", str(quality.get("source_status", "EMPTY")))
        q2.metric("Couverture communes", f"{quality.get('covered_communes', 0)} / {quality.get('total_communes', 146)}")
        q3.metric("NULL pluie / Tmax", f"{quality.get('null_precip_count', 0)} / {quality.get('null_tmax_count', 0)}")
        q4.metric("Seuils manquants", f"{quality.get('missing_rain_thresholds', 0)} / {quality.get('missing_heat_thresholds', 0)}")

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

        f1, f2, f3, f4, f5 = st.columns(5)
        search_txt = f1.text_input("Recherche commune", key="wm_tbl_search")
        prov_pick = f2.selectbox("Province", provinces, key="wm_tbl_province")
        mil_pick = f3.selectbox("Milieu", milieux, key="wm_tbl_milieu")
        stat_pick = f4.selectbox("Statut", statuses, key="wm_tbl_status")
        lvl_pick = f5.selectbox("Niveau risque", levels, key="wm_tbl_level")
        sort_pick = st.selectbox("Trier par", list(sort_options.keys()), key="wm_tbl_sort")

        df_filtered = filter_and_sort_communes_df(
            df_date,
            search_text=search_txt,
            province=prov_pick,
            milieu=mil_pick,
            data_status=stat_pick,
            risk_level=lvl_pick,
            sort_by=sort_options[sort_pick],
        )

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
        dl1, dl2, focus_col, focus_btn = st.columns([1.0, 1.1, 1.5, 0.9], vertical_alignment="bottom")
        with dl1:
            st.download_button(
                "Exporter CSV",
                icon=":material/download:",
                data=csv_bytes,
                file_name=f"geovulnera_meteo_communes_{date_slug}.csv",
                mime="text/csv",
                key="wm_btn_export_csv",
                use_container_width=True,
            )
        with dl2:
            st.download_button(
                "Rapport PDF",
                icon=":material/picture_as_pdf:",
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
        with focus_col:
            focus_pick = st.selectbox(
                "Cibler sur la carte :",
                options=filtered_opts or ["Aucune commune"],
                key="wm_tbl_focus_pick",
            )
        with focus_btn:
            if st.button("Voir carte",
                icon=":material/my_location:", key="wm_btn_focus_from_table", disabled=not filtered_opts, use_container_width=True):
                chosen_code = focus_pick.split("—")[-1].strip()
                match_opt = next((opt for opt in commune_choices if opt.endswith(chosen_code)), None)
                if match_opt:
                    st.session_state["wm_pending_target_commune"] = match_opt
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
            "rain_danger_score",
            "tmax_c",
            "heat_danger_score",
            "temps_min",
            "classe_trajet",
            "score_global",
            "niveau_global",
            "population_exposee",
            "score",
            "niveau",
            "raison",
            "data_status",
            "flood_zone_overlap",
        ]
        display_df = df_filtered[[c for c in display_cols if c in df_filtered.columns]]
        st.dataframe(
            _style_weather_dataframe(display_df),
            use_container_width=True,
            hide_index=True,
            height=340,
        )


def _render_alerts_tab(
    alerts_df: pd.DataFrame,
    df_date: pd.DataFrame,
    selected_date: str | None,
    *,
    kpis: dict[str, Any] | None = None,
    quality: dict[str, Any] | None = None,
) -> None:
    """Onglet Alertes : vue 2 niveaux (3 cartes seuils P65/P80/P90 + journal filtrable)."""
    del df_date
    st.markdown(
        f"<div style='display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:10px;'>"
        f"<h3 style='margin:0;color:#0B2235;'>Centre d'Alertes Météorologiques & Territoriales</h3>"
        f"<span class='wellnest-date-pill'>Date analysée : {html.escape(selected_date or 'En attente de prévision')}</span>"
        "</div>",
        unsafe_allow_html=True,
    )

    k = kpis or {}
    q = quality or {}
    has_avail = int(k.get("available_communes", 0) or 0) > 0
    threshold_cards = [
        (
            "Seuil P65 — Vigilance",
            k.get("p65_exceedances", 0) if has_avail else 0,
            "#F59E0B",
            "#FFFBEB",
            "#92400E",
            "Pluie ou Tmax ≥ 65e percentile historique mensuel (Danger niveau 1).",
        ),
        (
            "Seuil P80 — Alerte Renforcée",
            k.get("p80_exceedances", 0) if has_avail else 0,
            "#F97316",
            "#FFF7ED",
            "#9A3412",
            "Pluie ou Tmax ≥ 80e percentile historique mensuel (Danger niveau 2).",
        ),
        (
            "Seuil P90 — Alerte Critique",
            k.get("p90_exceedances", 0) if has_avail else 0,
            "#DC2626",
            "#FEF2F2",
            "#991B1B",
            "Pluie ou Tmax ≥ 90e percentile historique mensuel (Danger niveau 3).",
        ),
    ]
    thr_cols = st.columns(3, gap="medium")
    for col, (title_txt, cnt, accent_hex, pill_bg, pill_fg, desc_txt) in zip(thr_cols, threshold_cards, strict=True):
        tile = _custom_icon_tile("shield-alert", bg_hex=pill_bg, fg_hex=accent_hex, size=17, tile_size=32, radius=9)
        cnt_lbl = f"{int(cnt)} commune(s)" if has_avail else "0 · En attente"
        with col:
            st.markdown(
                f"<div style='background:#FFFFFF;border:1px solid #E2E8F0;border-top:3px solid {accent_hex};"
                "border-radius:12px;padding:13px 15px;box-shadow:0 2px 8px rgba(15,23,42,0.04);margin-bottom:12px;'>"
                f"<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;'>"
                f"<div style='display:flex;align-items:center;gap:8px;font-weight:700;font-size:13px;color:#0B2235;'>{tile}"
                f"<span>{html.escape(title_txt)}</span></div>"
                f"<span style='background:{pill_bg};color:{pill_fg};border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700;'>"
                f"{html.escape(cnt_lbl)}</span></div>"
                f"<div style='font-size:11.5px;color:#475569;line-height:1.4;'>{html.escape(desc_txt)}</div>"
                "</div>",
                unsafe_allow_html=True,
            )

    with st.container(border=True, key="wm_alerts_feed_card"):
        feed_tile = _custom_icon_tile("bell", bg_hex="#FEE2E2", fg_hex="#DC2626", size=17, tile_size=32, radius=9)
        total_alerts = len(alerts_df) if alerts_df is not None else 0
        st.markdown(
            f"<div style='display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:10px;'>"
            f"<div style='display:flex;align-items:center;gap:9px;font-weight:700;font-size:14px;color:#0B2235;'>"
            f"{feed_tile}<span>Journal des alertes actives ({total_alerts})</span></div>"
            f"<span style='background:#F1F5F9;color:#334155;border-radius:999px;padding:3px 10px;font-size:11px;font-weight:700;'>"
            f"Source : {html.escape(str(q.get('source_status') or 'PostgreSQL'))}</span></div>",
            unsafe_allow_html=True,
        )

        col_sev, col_ph = st.columns([1.8, 1.0], vertical_alignment="center")
        with col_sev:
            with st.container(key="wm_alerts_severity_filter"):
                sev_pick = st.radio(
                    "Sévérité",
                    ["Toutes", "Critique", "Élevé", "Modéré"],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="wm_alerts_severity_radio",
                )
        with col_ph:
            phenoms = (
                ["Tous"] + sorted(alerts_df["phénomène"].dropna().astype(str).unique().tolist())
                if (alerts_df is not None and not alerts_df.empty and "phénomène" in alerts_df.columns)
                else ["Tous"]
            )
            picked_ph = st.selectbox(
                "Phénomène :",
                phenoms,
                label_visibility="collapsed",
                key="wm_alerts_tab_filter",
            )

        if alerts_df is None or alerts_df.empty:
            empty_tile = _custom_icon_tile("shield-alert", bg_hex="#FEF2F2", fg_hex="#DC2626", size=22, tile_size=44, radius=12)
            st.markdown(
                "<div style='background:#F8FAFC;border:1px dashed #CBD5E1;border-radius:12px;"
                "padding:24px 18px;text-align:center;margin-top:6px;'>"
                f"<div style='margin-bottom:8px;'>{empty_tile}</div>"
                "<div style='font-size:13.5px;font-weight:700;color:#0B2235;margin-bottom:4px;'>"
                "Aucune alerte active justifiée pour la période sélectionnée</div>"
                "<div style='font-size:12px;color:#475569;max-width:520px;margin:0 auto;line-height:1.45;'>"
                "Les alertes apparaissent automatiquement dès qu'une commune dépasse les seuils historiques P65/P80/P90 "
                "ou atteint un score global ≥ 3 dans <code>weather.risk_daily</code>."
                "</div></div>",
                unsafe_allow_html=True,
            )
            return

        shown_alerts = alerts_df.copy()
        if picked_ph != "Tous" and "phénomène" in shown_alerts.columns:
            shown_alerts = shown_alerts[shown_alerts["phénomène"].astype(str) == picked_ph]
        if sev_pick != "Toutes" and "niveau_alerte" in shown_alerts.columns:
            sev_txt = shown_alerts["niveau_alerte"].astype(str).str.lower()
            risk_txt = (
                shown_alerts["niveau_risque"].astype(str).str.lower()
                if "niveau_risque" in shown_alerts.columns
                else pd.Series("", index=shown_alerts.index)
            )
            if sev_pick == "Critique":
                shown_alerts = shown_alerts[sev_txt.str.contains("p90|max|crit") | risk_txt.str.contains("rouge")]
            elif sev_pick == "Élevé":
                shown_alerts = shown_alerts[sev_txt.str.contains("p80|renforc|élev|elev") | risk_txt.str.contains("orange")]
            elif sev_pick == "Modéré":
                shown_alerts = shown_alerts[sev_txt.str.contains("p65|vigil") | risk_txt.str.contains("jaune")]

        if shown_alerts.empty:
            st.info("Aucune alerte ne correspond aux filtres de sévérité et phénomène choisis.")
        else:
            st.dataframe(
                _style_weather_dataframe(shown_alerts),
                use_container_width=True,
                hide_index=True,
                height=340,
            )
            st.download_button(
                "Exporter les alertes (CSV)",
                icon=":material/download:",
                data=shown_alerts.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"geovulnera_alertes_meteo_{(selected_date or 'sans_date').replace('-', '')}.csv",
                mime="text/csv",
                key="wm_btn_export_alerts_csv",
            )


def _render_temporal_summary_chart(dataset: dict[str, Any], active_view: str) -> None:
    dates = dataset["dates"]
    by_date = dataset["records_by_date"]

    if active_view == "temperature":
        palette = TEMP_WIND_PALETTE
        y_vals = []
        for d in dates:
            vals = [r["tmax_c"] for r in by_date[d].values() if r.get("tmax_c") is not None]
            y_vals.append(round(sum(vals) / len(vals), 2) if vals else None)
        title, y_title, color = "Évolution Tmax moyenne prévue (°C)", "°C", palette[2]
    elif active_view == "combined":
        palette = RAIN_RISK_PALETTE
        has_v3_chart = any(
            r.get("score_global") is not None
            for d in dates
            for r in by_date[d].values()
        )
        y_vals = []
        for d in dates:
            if has_v3_chart:
                alerts = [
                    1
                    for r in by_date[d].values()
                    if r.get("score_global") is not None and float(r["score_global"]) >= 25.0
                ]
            else:
                alerts = [
                    1
                    for r in by_date[d].values()
                    if r.get("data_status") == "DATA_AVAILABLE" and (r.get("score") or 0) >= 3
                ]
            y_vals.append(len(alerts))
        title = "Communes en alerte (score global ≥ 25)" if has_v3_chart else "Communes en alerte (score ≥ 3)"
        y_title, color = "Communes", palette[2]
    else:
        palette = RAIN_RISK_PALETTE
        y_vals = []
        for d in dates:
            vals = [r["precip_mm"] for r in by_date[d].values() if r.get("precip_mm") is not None]
            y_vals.append(round(sum(vals) / len(vals), 2) if vals else None)
        title, y_title, color = "Évolution pluie moyenne prévue (mm)", "mm", palette[1]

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
        title={"text": title, "font": {"size": 13, "color": WELLNEST_PALETTE["text"]}},
        height=210,
        margin={"l": 36, "r": 20, "t": 34, "b": 24},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"]},
        yaxis_title=y_title,
    )
    fig.update_xaxes(gridcolor=WELLNEST_PALETTE["border"])
    fig.update_yaxes(gridcolor=WELLNEST_PALETTE["border"])
    st.plotly_chart(fig, use_container_width=True)
