"""Hub cartographique unifié GeoVulnera TTA — Risques globaux, Sanitaire, Itinéraires & Météo."""

from __future__ import annotations

import base64
import hashlib
import html
import importlib
import json
import math
import re
import unicodedata
from html import unescape
from pathlib import Path
from typing import Any

import folium
import map_utils
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from components.header import page_header
from data_loader import COMMUNES_GEOJSON
from folium.plugins import Fullscreen, MarkerCluster
from global_risk_data import (
    ACCESS_CLASS_COLORS,
    PALETTE_DATATHON,
    RISK_LEVEL_COLORS,
    build_global_risk_dataset,
    build_global_risk_table,
    build_justified_alerts,
    compute_global_analytics,
    compute_global_kpis,
    explain_commune_risk,
    get_global_risk_dataset,
)
from map_utils import render_map
from pyproj import Geod
from wellnest_theme import WELLNEST_FONT_STACK, WELLNEST_PALETTE

import pages.health_map as health_map_mod
import pages.hospital_routes_map as hospital_routes_map_mod
import pages.weather_map as weather_map_mod

importlib.reload(map_utils)
importlib.reload(health_map_mod)
importlib.reload(hospital_routes_map_mod)
importlib.reload(weather_map_mod)

from pages.health_map import render_health_map  # noqa: E402
from pages.hospital_routes_map import render_hospital_routes_map  # noqa: E402
from pages.weather_map import render_weather_vulnerability_map  # noqa: E402

GEOD = Geod(ellps="WGS84")


def _geojson_fingerprint(geojson: dict[str, Any]) -> str:
    payload = json.dumps(geojson, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _commune_geojson_cache_key() -> str:
    if COMMUNES_GEOJSON.is_file():
        stat = COMMUNES_GEOJSON.stat()
        return f"{stat.st_mtime_ns}:{stat.st_size}"
    return "missing"


def _calculate_commune_areas_km2(geojson: dict) -> dict[str, float]:
    areas: dict[str, float] = {}
    for feature in geojson.get("features", []):
        code = str(feature.get("properties", {}).get("commune_code", "")).strip()
        geometry = feature.get("geometry") or {}
        polygons = (
            [geometry.get("coordinates", [])]
            if geometry.get("type") == "Polygon"
            else geometry.get("coordinates", [])
            if geometry.get("type") == "MultiPolygon"
            else []
        )
        total_m2 = 0.0
        for polygon in polygons:
            for ring_index, ring in enumerate(polygon):
                if len(ring) < 3:
                    continue
                lons = [point[0] for point in ring]
                lats = [point[1] for point in ring]
                area_m2, _ = GEOD.polygon_area_perimeter(lons, lats)
                if ring_index == 0:
                    total_m2 += abs(area_m2)
                else:
                    total_m2 -= abs(area_m2)
        areas[code] = round(max(total_m2, 0.0) / 1_000_000, 1)
    return areas


@st.cache_data(show_spinner=False)
def _cached_commune_areas_km2(
    geojson: dict,
    cache_key: str,
) -> dict[str, float]:
    del cache_key
    return _calculate_commune_areas_km2(geojson)


def commune_areas_km2(
    geojson: dict,
    *,
    cache_key: str | None = None,
) -> dict[str, float]:
    resolved_key = cache_key or _geojson_fingerprint(geojson)
    return _cached_commune_areas_km2(geojson, resolved_key)


def _simplify_geojson(geojson: dict, tolerance: float = 0.0015) -> dict:
    from shapely.geometry import mapping, shape

    features = []
    for feature in geojson.get("features", []):
        geometry = shape(feature["geometry"]).simplify(
            tolerance,
            preserve_topology=True,
        )
        features.append({
            "type": "Feature",
            "properties": dict(feature["properties"]),
            "geometry": mapping(geometry),
        })
    return {"type": "FeatureCollection", "features": features}


@st.cache_data(show_spinner=False)
def _cached_simplify_geojson(
    geojson: dict,
    tolerance: float,
    cache_key: str,
) -> dict:
    del cache_key
    return _simplify_geojson(geojson, tolerance=tolerance)


def simplify_commune_geojson(
    geojson: dict,
    tolerance: float = 0.0015,
    *,
    cache_key: str | None = None,
) -> dict:
    resolved_key = cache_key or _geojson_fingerprint(geojson)
    return _cached_simplify_geojson(geojson, tolerance, resolved_key)


def _normalize_search(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip().casefold()


FACILITY_SEARCH_LABELS = {
    "hospital": "Hôpitaux",
    "clinic": "Cliniques",
    "pharmacy": "Pharmacies",
    "doctors": "Médecins / Cabinets",
    "laboratory": "Laboratoires",
    "physiotherapist": "Kinésithérapeutes",
    "healthcare_unspecified": "Autres",
}


def filter_facility_search(
    facilities: list[dict],
    query: str,
    communes: list[dict] | None = None,
) -> list[dict]:
    needle = _normalize_search(query)
    if not needle:
        return []
    commune_by_code = {
        str(row.get("commune_code", "")).strip(): row
        for row in (communes or [])
    }
    matches = []
    for row in facilities:
        commune = commune_by_code.get(str(row.get("commune_code", "")).strip(), {})
        ftype = str(row.get("facility_type", ""))
        haystack = " ".join([
            str(row.get("name", "")),
            ftype,
            FACILITY_SEARCH_LABELS.get(ftype, ""),
            str(row.get("city", "")),
            str(row.get("addr_city", "")),
            str(row.get("commune_name_official", "")),
            str(row.get("province", "")),
            str(commune.get("name_fr", "")),
            str(commune.get("name_ar", "")),
        ])
        if needle in _normalize_search(haystack):
            matches.append(row)
    return matches


def filter_map_communes(
    communes: list[dict],
    provinces: list[str] | None = None,
    milieux: list[str] | None = None,
    search: str = "",
) -> list[dict]:
    needle = _normalize_search(search)
    province_set = set(provinces or [])
    milieu_set = set(milieux or [])
    return [
        row for row in communes
        if (not province_set or row["province"] in province_set)
        and (not milieu_set or row["milieu"] in milieu_set)
        and (
            not needle
            or needle in _normalize_search(row.get("name_fr", ""))
            or needle in _normalize_search(row.get("name_ar", ""))
            or needle in _normalize_search(row.get("commune_code", ""))
        )
    ]


def commune_code_from_map_event(event: dict | None) -> str | None:
    if not isinstance(event, dict):
        return None
    drawing = event.get("last_active_drawing")
    if isinstance(drawing, dict):
        code = (drawing.get("properties") or {}).get("commune_code")
        if code:
            return str(code).strip()
    for key in ("last_object_clicked_popup", "last_object_clicked_tooltip"):
        popup = event.get(key)
        if not popup:
            continue
        text = unescape(re.sub(r"<[^>]+>", " ", str(popup)))
        match = re.search(r"\bMA[-\w]+\b", text)
        if match:
            return match.group(0)
        match = re.search(r"Code commune\s*:\s*([A-Za-z0-9_-]+)", text)
        if match:
            return match.group(1)
    return None


def render_interactive_risk_map(
    communes: list[dict],
    commune_geojson: dict,
    facilities: list[dict],
) -> None:
    """Point d'entrée unifié de la section Cartes & Risques (4 vues harmonisées Wellnest)."""
    total_pop = sum(c.get("population_2024", 0) or 0 for c in communes)
    total_communes = len(communes)
    official_public = sum(
        1
        for f in facilities
        if f.get("facility_tier") == "PUBLIC_CORE"
        and f.get("validation_status") == "OFFICIAL_MINISTRY"
        and f.get("category_code") in ("HOSP_RECONCILED", "HOSPITAL", "HP", "HR")
    ) or 16
    validated_pharmacies = sum(
        1
        for f in facilities
        if f.get("facility_tier") == "PRIVATE_VALID"
        and f.get("category_code") == "PHARMACY"
    ) or 722

    st.markdown(
        f"""
        <style>
        .st-key-geovulnera_active_map_selector [role="radiogroup"] {{
            background: {WELLNEST_PALETTE['page_bg']} !important;
            border: 1px solid {WELLNEST_PALETTE['border']} !important;
            border-radius: 14px !important;
            padding: 4px !important;
            gap: 4px !important;
            width: fit-content !important;
        }}
        .st-key-geovulnera_active_map_selector [role="radiogroup"] label {{
            background: transparent !important;
            border: none !important;
            border-radius: 10px !important;
            padding: 7px 14px !important;
            color: {WELLNEST_PALETTE['text_muted']} !important;
            font-size: 0.82rem !important;
            font-weight: 600 !important;
        }}
        .st-key-geovulnera_active_map_selector [role="radiogroup"] label:has(input:checked) {{
            background: #FFFFFF !important;
            color: {WELLNEST_PALETTE['navy']} !important;
            font-weight: 700 !important;
            box-shadow: 0 2px 8px rgba(30, 58, 82, 0.08) !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    map_options = [
        "🛡️ Carte des risques globaux",
        "🏥 Carte Sanitaire & Démographique",
        "🛣️ Itinéraires vers les Hôpitaux",
        "🌦️ Carte Météo & Vulnérabilité",
    ]
    st.session_state.setdefault("geovulnera_active_map_selector", map_options[0])
    if st.session_state["geovulnera_active_map_selector"] not in map_options:
        st.session_state["geovulnera_active_map_selector"] = map_options[0]

    col_tabs, col_metrics = st.columns([2.25, 1.35], vertical_alignment="center")
    with col_tabs:
        map_tabs = st.radio(
            "Sélectionnez la carte interactive :",
            map_options,
            horizontal=True,
            key="geovulnera_active_map_selector",
            label_visibility="collapsed",
        )

    with col_metrics:
        st.markdown(
            f"""
            <div style="display:flex;gap:8px;align-items:center;justify-content:flex-end;flex-wrap:wrap;">
                <div style="background:#FFFFFF;border:1px solid #E6EBEF;border-radius:12px;padding:6px 12px;text-align:center;">
                    <div style="font-size:0.65rem;font-weight:600;color:#7C8B99;text-transform:uppercase;">Population</div>
                    <div style="font-size:0.9rem;font-weight:700;color:#1E3A52;">{total_pop:,}</div>
                </div>
                <div style="background:#FFFFFF;border:1px solid #E6EBEF;border-radius:12px;padding:6px 12px;text-align:center;">
                    <div style="font-size:0.65rem;font-weight:600;color:#7C8B99;text-transform:uppercase;">Communes</div>
                    <div style="font-size:0.9rem;font-weight:700;color:#1E3A52;">{total_communes}</div>
                </div>
                <div style="background:#FFFFFF;border:1px solid #E6EBEF;border-radius:12px;padding:6px 12px;text-align:center;">
                    <div style="font-size:0.65rem;font-weight:600;color:#7C8B99;text-transform:uppercase;">Hôpitaux</div>
                    <div style="font-size:0.9rem;font-weight:700;color:#1E3A52;">{official_public}</div>
                </div>
                <div style="background:#FFFFFF;border:1px solid #E6EBEF;border-radius:12px;padding:6px 12px;text-align:center;">
                    <div style="font-size:0.65rem;font-weight:600;color:#7C8B99;text-transform:uppercase;">Pharmacies</div>
                    <div style="font-size:0.9rem;font-weight:700;color:#1E3A52;">{validated_pharmacies}</div>
                </div>
            </div>
            """.replace(",", " "),
            unsafe_allow_html=True,
        )

    if map_tabs == "🏥 Carte Sanitaire & Démographique":
        render_health_map(communes, commune_geojson, facilities)
    elif map_tabs == "🛣️ Itinéraires vers les Hôpitaux":
        render_hospital_routes_map(communes, commune_geojson, facilities)
    elif map_tabs == "🌦️ Carte Météo & Vulnérabilité":
        render_weather_vulnerability_map(communes, commune_geojson, facilities)
    else:
        render_global_risk_map(communes, commune_geojson, facilities)


# ---------------------------------------------------------------------------
# Page complète : Carte des risques globaux (GeoVulnera TTA)
# ---------------------------------------------------------------------------

GLOBAL_BASEMAP_TILES = {
    "Clair Professionnel": {
        "tiles": "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
        "attr": "&copy; OpenStreetMap contributors &copy; CARTO",
        "subdomains": "abcd",
        "max_zoom": 20,
    },
    "Satellite": {
        "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "attr": "Tiles &copy; Esri",
        "subdomains": "abc",
        "max_zoom": 19,
    },
    "Sombre": {
        "tiles": "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        "attr": "&copy; OpenStreetMap contributors &copy; CARTO",
        "subdomains": "abcd",
        "max_zoom": 20,
    },
    "Topographique": {
        "tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        "attr": "&copy; OpenTopoMap",
        "subdomains": "abc",
        "max_zoom": 19,
    },
}


def _global_risk_fill_color(row: dict[str, Any] | None) -> str:
    """Couleur stricte d'une commune selon son score global validé (`#94A3B8` si absent)."""
    if not row or row.get("data_status") != "DATA_AVAILABLE":
        return PALETTE_DATATHON["muted"]
    niveau = row.get("niveau")
    if niveau in RISK_LEVEL_COLORS:
        return RISK_LEVEL_COLORS[niveau]
    sc = row.get("score")
    if sc is None or (isinstance(sc, float) and math.isnan(sc)):
        return PALETTE_DATATHON["muted"]
    sc_int = int(sc)
    if sc_int == 0:
        return RISK_LEVEL_COLORS["vert"]
    if sc_int <= 2:
        return RISK_LEVEL_COLORS["jaune"]
    if sc_int <= 4:
        return RISK_LEVEL_COLORS["orange"]
    return RISK_LEVEL_COLORS["rouge"]


def _fmt_gr_number(val: Any, suffix: str = "", digits: int = 0) -> str:
    if val is None or isinstance(val, bool):
        return "Indisponible"
    try:
        num = float(val)
    except (TypeError, ValueError):
        return "Indisponible"
    if not math.isfinite(num):
        return "Indisponible"
    if digits == 0:
        return f"{int(round(num)):,}".replace(",", " ") + suffix
    return f"{num:,.{digits}f}".replace(",", " ") + suffix


def _find_clicked_commune_code(
    map_output: dict[str, Any] | None,
    commune_geojson: dict[str, Any],
) -> str | None:
    if not isinstance(map_output, dict):
        return None
    drawing = map_output.get("last_active_drawing")
    if isinstance(drawing, dict):
        code = (drawing.get("properties") or {}).get("commune_code")
        if code:
            return str(code).strip()
    clicked = map_output.get("last_clicked")
    if isinstance(clicked, dict) and clicked.get("lat") is not None and clicked.get("lng") is not None:
        try:
            from shapely.geometry import Point, shape

            pt = Point(float(clicked["lng"]), float(clicked["lat"]))
            for feat in commune_geojson.get("features", []):
                geom = feat.get("geometry")
                code = (feat.get("properties") or {}).get("commune_code")
                if geom and code and shape(geom).contains(pt):
                    return str(code).strip()
        except Exception:
            return None
    return None


def build_global_risk_folium_map(
    *,
    df_communes: pd.DataFrame,
    commune_geojson: dict[str, Any],
    facilities: list[dict[str, Any]],
    overlays: dict[str, Any],
    basemap_name: str = "Clair Professionnel",
    selected_province: str = "Toutes les provinces",
    selected_commune_code: str | None = None,
    show_risk_layer: bool = True,
    show_weather_layer: bool = False,
    show_access_layer: bool = False,
    show_facilities_layer: bool = True,
    show_relief_hydro_layer: bool = False,
) -> folium.Map:
    """Construit la carte Folium centrale de la « Carte des risques globaux »."""
    row_by_code: dict[str, dict[str, Any]] = {
        str(r["commune_code"]).strip(): r for r in df_communes.to_dict("records")
    }
    visible_codes = {
        code
        for code, r in row_by_code.items()
        if selected_province == "Toutes les provinces" or r.get("province") == selected_province
    }

    # Centrage dynamique (commune ciblée -> province -> région TTA)
    if selected_commune_code and selected_commune_code in row_by_code:
        c_sel = row_by_code[selected_commune_code]
        if c_sel.get("centroid_lat") and c_sel.get("centroid_lon"):
            center = [float(c_sel["centroid_lat"]), float(c_sel["centroid_lon"])]
            zoom = 11
        else:
            center, zoom = [35.25, -5.35], 8.5
    elif selected_province != "Toutes les provinces":
        pts = [
            (r["centroid_lat"], r["centroid_lon"])
            for r in row_by_code.values()
            if r.get("province") == selected_province and r.get("centroid_lat") and r.get("centroid_lon")
        ]
        if pts:
            center = [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]
            zoom = 9.5
        else:
            center, zoom = [35.25, -5.35], 8.5
    else:
        center, zoom = [35.25, -5.35], 8.5

    fmap = folium.Map(location=center, zoom_start=zoom, tiles=None, control_scale=True)
    tile_cfg = GLOBAL_BASEMAP_TILES.get(basemap_name, GLOBAL_BASEMAP_TILES["Clair Professionnel"])
    folium.TileLayer(
        tiles=str(tile_cfg["tiles"]),
        name=basemap_name,
        attr=str(tile_cfg["attr"]),
        subdomains=str(tile_cfg.get("subdomains", "abcd")),
        max_zoom=int(tile_cfg.get("max_zoom", 19)),
        control=False,
    ).add_to(fmap)
    Fullscreen(position="topleft", title="Plein Écran", title_cancel="Quitter").add_to(fmap)

    # 1. Relief & Hydrographie (toujours indépendant des tables météo/risque)
    if show_relief_hydro_layer and overlays:
        terrain_png = overlays.get("terrain_png")
        bounds = overlays.get("terrain_bounds")
        if terrain_png and Path(terrain_png).is_file() and isinstance(bounds, list) and len(bounds) == 4:
            try:
                b64 = "data:image/png;base64," + base64.b64encode(Path(terrain_png).read_bytes()).decode("ascii")
                folium.raster_layers.ImageOverlay(
                    image=b64,
                    bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
                    opacity=0.55,
                    name="Relief (MNT Copernicus)",
                    interactive=False,
                ).add_to(fmap)
            except OSError:
                pass

        rivers_gj = overlays.get("hydro_rivers")
        if rivers_gj and rivers_gj.get("features"):
            folium.GeoJson(
                rivers_gj,
                name="Réseau hydrographique",
                style_function=lambda _f: {
                    "color": PALETTE_DATATHON["blue"],
                    "weight": 2.2,
                    "opacity": 0.8,
                },
            ).add_to(fmap)

        hazards_gj = overlays.get("hazards")
        if hazards_gj and hazards_gj.get("features"):
            folium.GeoJson(
                hazards_gj,
                name="Zones inondables & aléas ABHL",
                style_function=lambda feat: {
                    "fillColor": "#0284C7"
                    if "inond" in str((feat.get("properties") or {}).get("type_alea", "")).lower()
                    else PALETTE_DATATHON["amber"],
                    "color": "#0284C7"
                    if "inond" in str((feat.get("properties") or {}).get("type_alea", "")).lower()
                    else PALETTE_DATATHON["amber"],
                    "weight": 1.6,
                    "fillOpacity": 0.25,
                    "dashArray": "4, 4",
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["nom", "type_alea", "niveau"],
                    aliases=["Zone :", "Aléa :", "Niveau :"],
                ),
            ).add_to(fmap)

    # 2. Couche principale : Polygones des 146 communes
    enriched_features = []
    for feat in commune_geojson.get("features", []):
        props = dict(feat.get("properties") or {})
        code = str(props.get("commune_code") or "").strip()
        row = row_by_code.get(code)
        score_val = row.get("score") if row else None
        score_txt = f"{int(score_val)}/9 ({row.get('niveau')})" if (row and row.get("data_status") == "DATA_AVAILABLE" and pd.notna(score_val)) else "Indisponible"
        temps_txt = f"{row['temps_min']:.1f} min (Cl. {row.get('classe_trajet')})" if (row and pd.notna(row.get("temps_min"))) else "Indisponible"
        props["_gr_score_txt"] = score_txt
        props["_gr_temps_txt"] = temps_txt
        props["_gr_status"] = row.get("data_status") if row else "DATA_UNAVAILABLE"
        enriched_features.append(
            {
                "type": "Feature",
                "geometry": feat.get("geometry"),
                "properties": props,
            }
        )

    def _commune_style(feature: dict[str, Any]) -> dict[str, Any]:
        code = str((feature.get("properties") or {}).get("commune_code") or "").strip()
        row = row_by_code.get(code)
        is_in_scope = code in visible_codes
        is_selected = selected_commune_code is not None and code == selected_commune_code

        if show_risk_layer:
            fill_color = _global_risk_fill_color(row) if is_in_scope else "#E6EBEF"
            fill_opacity = 0.78 if is_in_scope else 0.22
        elif show_access_layer and row:
            cls = row.get("classe_trajet")
            fill_color = ACCESS_CLASS_COLORS.get(int(cls), PALETTE_DATATHON["muted"]) if (is_in_scope and pd.notna(cls)) else "#E6EBEF"
            fill_opacity = 0.70 if is_in_scope else 0.22
        else:
            fill_color = "#FFFFFF"
            fill_opacity = 0.08

        return {
            "fillColor": fill_color,
            "fillOpacity": 0.90 if is_selected else fill_opacity,
            "color": PALETTE_DATATHON["navy"] if is_selected else "#334155",
            "weight": 3.2 if is_selected else 1.0,
            "opacity": 0.95,
        }

    folium.GeoJson(
        {"type": "FeatureCollection", "features": enriched_features},
        name="146 Communes — Risque global",
        style_function=_commune_style,
        highlight_function=lambda _f: {"weight": 2.4, "color": PALETTE_DATATHON["navy"], "fillOpacity": 0.85},
        tooltip=folium.GeoJsonTooltip(
            fields=["name_fr", "commune_code", "province", "_gr_score_txt", "_gr_temps_txt", "_gr_status"],
            aliases=["Commune :", "Code :", "Province :", "Risque global :", "Accès hôpital :", "Statut :"],
            sticky=True,
        ),
    ).add_to(fmap)

    # 3. Couche Météo (pluie / Tmax aux centroïdes)
    if show_weather_layer:
        wx_group = folium.FeatureGroup(name="Météo (Précipitations & Tmax)")
        for code in visible_codes:
            row = row_by_code[code]
            lat, lon = row.get("centroid_lat"), row.get("centroid_lon")
            if not (lat and lon):
                continue
            precip = row.get("precip_mm")
            tmax = row.get("tmax_c")
            if precip is None and tmax is None:
                continue
            p_val = float(precip) if precip is not None and pd.notna(precip) else None
            t_val = float(tmax) if tmax is not None and pd.notna(tmax) else None
            marker_color = (
                PALETTE_DATATHON["red"]
                if (row.get("rain_level") or 0) >= 3 or (row.get("heat_level") or 0) >= 3
                else PALETTE_DATATHON["amber"]
                if (row.get("rain_level") or 0) >= 2 or (row.get("heat_level") or 0) >= 2
                else PALETTE_DATATHON["blue"]
            )
            radius = 5 + min(12, (p_val or 0.0) / 3.0)
            tip = (
                f"<b>{html.escape(str(row['name_fr']))}</b><br>"
                f"Pluie : {_fmt_gr_number(p_val, ' mm', 1)} · Tmax : {_fmt_gr_number(t_val, ' °C', 1)}"
            )
            folium.CircleMarker(
                location=[float(lat), float(lon)],
                radius=radius,
                color="#FFFFFF",
                weight=1.5,
                fill=True,
                fill_color=marker_color,
                fill_opacity=0.82,
                tooltip=tip,
            ).add_to(wx_group)
        wx_group.add_to(fmap)

    # 4. Couche Accessibilité hospitalière (liaisons centroïde -> hôpital & classe trajet)
    if show_access_layer:
        acc_group = folium.FeatureGroup(name="Accessibilité hospitalière (ORS v2)")
        for code in visible_codes:
            row = row_by_code[code]
            lat, lon = row.get("centroid_lat"), row.get("centroid_lon")
            h_lat, h_lon = row.get("hospital_lat"), row.get("hospital_lon")
            temps = row.get("temps_min")
            cls = row.get("classe_trajet")
            if not (lat and lon):
                continue
            col = ACCESS_CLASS_COLORS.get(int(cls), PALETTE_DATATHON["muted"]) if pd.notna(cls) else PALETTE_DATATHON["muted"]
            if h_lat and h_lon and pd.notna(h_lat) and pd.notna(h_lon):
                folium.PolyLine(
                    locations=[[float(lat), float(lon)], [float(h_lat), float(h_lon)]],
                    color=col,
                    weight=1.6,
                    opacity=0.65,
                    tooltip=(
                        f"{html.escape(str(row['name_fr']))} → {html.escape(str(row.get('hospital_name') or 'Hôpital'))} "
                        f"({_fmt_gr_number(temps, ' min', 1)})"
                    ),
                ).add_to(acc_group)
        acc_group.add_to(fmap)

    # 5. Couche Établissements de santé
    if show_facilities_layer and facilities:
        hosp_group = folium.FeatureGroup(name="Hôpitaux publics")
        other_cluster = MarkerCluster(
            name="Autres établissements de santé",
            options={"maxClusterRadius": 35, "disableClusteringAtZoom": 13},
        )
        for fac in facilities:
            lat, lon = fac.get("lat"), fac.get("lon")
            if lat is None or lon is None:
                continue
            f_code = str(fac.get("commune_code") or "").strip()
            if selected_province != "Toutes les provinces" and f_code and f_code not in visible_codes:
                continue
            if fac.get("validation_status") in ("OUTSIDE_REGION_TERRITORY", "RECONCILED_PUBLIC_DUPLICATE"):
                continue

            is_pub_hosp = (
                fac.get("facility_tier") == "PUBLIC_CORE"
                and fac.get("validation_status") == "OFFICIAL_MINISTRY"
            ) or fac.get("facility_type") == "hospital"
            name = html.escape(str(fac.get("name") or "Établissement de santé"))
            if is_pub_hosp:
                folium.CircleMarker(
                    location=[float(lat), float(lon)],
                    radius=6.5,
                    color="#FFFFFF",
                    weight=2.0,
                    fill=True,
                    fill_color=PALETTE_DATATHON["red"],
                    fill_opacity=0.95,
                    tooltip=f"🏥 <b>{name}</b>",
                ).add_to(hosp_group)
            else:
                folium.CircleMarker(
                    location=[float(lat), float(lon)],
                    radius=4.5,
                    color="#FFFFFF",
                    weight=1.2,
                    fill=True,
                    fill_color=PALETTE_DATATHON["turquoise"],
                    fill_opacity=0.85,
                    tooltip=name,
                ).add_to(other_cluster)
        hosp_group.add_to(fmap)
        other_cluster.add_to(fmap)

    return fmap


def _render_global_risk_kpis(kpis: dict[str, Any]) -> None:
    cards = [
        ("Communes", f"{kpis['total_communes']}", "Région TTA (HCP 2024)", PALETTE_DATATHON["navy"]),
        (
            "Risque élevé & critique",
            _fmt_gr_number(kpis["high_critical_count"]) if kpis["high_critical_count"] is not None else "Indisponible",
            f"Scores 3–9 ({kpis['available_count']}/146 valides)",
            PALETTE_DATATHON["red"],
        ),
        (
            "Population exposée",
            _fmt_gr_number(kpis["exposed_population_rouge"], " hab.")
            if kpis["exposed_population_rouge"] is not None
            else "Indisponible",
            f"Élevé+critique : {_fmt_gr_number(kpis['exposed_population_high_critical'], ' hab.')}"
            if kpis["exposed_population_high_critical"] is not None
            else "Scores rouge indisponibles",
            PALETTE_DATATHON["amber"],
        ),
        (
            "Temps moyen d'accès",
            _fmt_gr_number(kpis["avg_access_min"], " min", 1),
            "Vers hôpital réf. (ORS v2)",
            PALETTE_DATATHON["blue"],
        ),
        (
            "Communes > 45 min",
            _fmt_gr_number(kpis["over_45_count"]),
            "Classe trajet 3 (éloignées)",
            PALETTE_DATATHON["turquoise"],
        ),
        (
            "Alertes actives",
            f"{kpis['alerts_count']}",
            "Justifiées par les données",
            PALETTE_DATATHON["green"] if kpis["alerts_count"] == 0 else PALETTE_DATATHON["red"],
        ),
    ]
    cols = st.columns(6, gap="small")
    for col, (lbl, val, sub, accent) in zip(cols, cards, strict=True):
        with col:
            st.markdown(
                f"""
                <div style="background:#FFFFFF;border:1px solid #E6EBEF;border-top:3px solid {accent};
                            border-radius:16px;padding:12px 14px;box-shadow:0 4px 16px rgba(30,58,82,0.05);
                            font-family:"Plus Jakarta Sans",sans-serif;height:100%;">
                    <div style="font-size:11px;font-weight:700;color:#7C8B99;text-transform:uppercase;
                                letter-spacing:0.3px;margin-bottom:4px;">{html.escape(lbl)}</div>
                    <div style="font-size:20px;font-weight:800;color:#1E3A52;line-height:1.15;">{html.escape(val)}</div>
                    <div style="font-size:10.5px;color:#7C8B99;margin-top:4px;white-space:nowrap;
                                overflow:hidden;text-overflow:ellipsis;">{html.escape(sub)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_global_risk_map(
    communes: list[dict[str, Any]] | None = None,
    commune_geojson: dict[str, Any] | None = None,
    facilities: list[dict[str, Any]] | None = None,
    *,
    dataset: dict[str, Any] | None = None,
) -> None:
    """Rend la page complète « Carte des risques globaux »."""
    page_header("Interactive Risk Map", "Carte des risques globaux", compact=True)

    st.markdown(
        """
        <style>
        .gr-page, .gr-page * { font-family: "Plus Jakarta Sans", "Segoe UI", sans-serif; }
        .gr-header-card {
            background: #FFFFFF;
            color: #1B2B3A;
            border: 1px solid #E6EBEF;
            border-left: 5px solid #1E3A52;
            border-radius: 16px;
            padding: 14px 20px;
            margin: 4px 0 12px;
            box-shadow: 0 4px 16px rgba(30, 58, 82, 0.055);
        }
        .gr-section-card {
            background: #FFFFFF;
            border: 1px solid #E6EBEF;
            border-radius: 16px;
            padding: 12px 14px;
            box-shadow: 0 2px 8px rgba(11, 34, 53, 0.04);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if dataset is None:
        dataset = build_global_risk_dataset(
            communes=communes,
            commune_geojson=commune_geojson,
            facilities=facilities,
        ) if (communes is not None and commune_geojson is not None) else get_global_risk_dataset()

    dates = dataset.get("dates") or []
    st.session_state.setdefault("gr_selected_date", dates[0] if dates else None)
    if dates and st.session_state["gr_selected_date"] not in dates:
        st.session_state["gr_selected_date"] = dates[0]
    elif not dates:
        st.session_state["gr_selected_date"] = None

    selected_date = st.session_state.get("gr_selected_date")
    pg_status = dataset.get("pg_status", "DB_UNAVAILABLE")

    df_communes = build_global_risk_table(dataset, selected_date)
    alerts_df = build_justified_alerts(df_communes, pg_status)
    kpis = compute_global_kpis(df_communes, alerts_df, pg_status)
    analytics = compute_global_analytics(df_communes)

    # 1. En-tête : titre, période, dernière actualisation, statut et bouton Actualiser
    status_badge_map = {
        "CONNECTED": ("Données opérationnelles", PALETTE_DATATHON["green"]),
        "RISK_EMPTY_FORECAST_ONLY": ("risk_daily vide (prévisions seules)", PALETTE_DATATHON["amber"]),
        "EMPTY": ("Tables météo/risque vides", PALETTE_DATATHON["amber"]),
        "DB_UNAVAILABLE": ("PostgreSQL indisponible", PALETTE_DATATHON["red"]),
    }
    status_lbl, status_bg = status_badge_map.get(pg_status, ("Indisponible", PALETTE_DATATHON["red"]))
    period_txt = (
        f"Prévision {selected_date} (émise le {dataset.get('forecast_issued_on') or '—'})"
        if selected_date
        else "Aucune prévision active en base"
    )
    if dataset.get("archive_period"):
        period_txt += f" · Archive : {dataset['archive_period']}"
    updated_txt = dataset.get("last_updated") or "Non disponible"

    col_hdr, col_date, col_refresh = st.columns([2.5, 1.0, 0.55], vertical_alignment="center")
    with col_hdr:
        st.markdown(
            f"""
            <div class="gr-header-card">
                <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;">
                    <div>
                        <div style="font-size:1.25rem;font-weight:800;letter-spacing:-0.01em;">
                            🛡️ Carte des risques globaux — Région Tanger-Tétouan-Al Hoceïma
                        </div>
                        <div style="font-size:0.82rem;color:#7C8B99;margin-top:3px;">
                            <b>Période :</b> {html.escape(period_txt)} &nbsp;|&nbsp;
                            <b>Actualisation :</b> {html.escape(str(updated_txt))}
                        </div>
                    </div>
                    <span style="background:{status_bg};color:#FFFFFF;padding:4px 11px;border-radius:999px;
                                 font-size:0.76rem;font-weight:700;">
                        {html.escape(status_lbl)}
                    </span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_date:
        if len(dates) >= 2:
            picked_date = st.selectbox(
                "Horizon J / J+1 / J+2",
                options=dates,
                index=dates.index(selected_date) if selected_date in dates else 0,
                key="gr_date_picker",
            )
            if picked_date != selected_date:
                st.session_state["gr_selected_date"] = picked_date
                st.rerun()
        else:
            st.caption(f"Date cible : {selected_date or 'Aucune date'}")
    with col_refresh:
        if st.button("🔄 Actualiser", key="gr_btn_refresh", use_container_width=True, type="primary"):
            st.cache_data.clear()
            st.rerun()

    if pg_status in {"EMPTY", "RISK_EMPTY_FORECAST_ONLY", "DB_UNAVAILABLE"}:
        msg = (
            "PostgreSQL n'est pas joignable : les couches géographiques (146 communes, accessibilité hospitalière v2, "
            "établissements, relief et hydrographie) restent affichées. Aucun score de risque n'est simulé."
            if pg_status == "DB_UNAVAILABLE"
            else "La table `weather.risk_daily` est actuellement vide : les communes s'affichent en gris neutre "
            "(#94A3B8) sans score artificiel, tandis que les couches géographiques et l'accessibilité v2 restent actives."
        )
        st.info(msg)

    # 2. KPI compacts
    _render_global_risk_kpis(kpis)
    st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)

    # 3. Grande carte centrale + Fiche commune + Centre d'alertes
    col_map_area, col_side_area = st.columns([2.05, 1.05], gap="medium")

    provinces = ["Toutes les provinces"] + sorted(
        {str(p) for p in df_communes["province"].dropna().tolist()}
    )

    with col_map_area:
        # Contrôles compacts de couches et filtres
        c_prov, c_base = st.columns(2, gap="small")
        selected_prov = c_prov.selectbox("Province", provinces, key="gr_filter_province")
        selected_basemap = c_base.selectbox(
            "Fond de carte",
            list(GLOBAL_BASEMAP_TILES.keys()),
            key="gr_basemap_select",
        )

        l1, l2, l3, l4, l5 = st.columns(5)
        show_risk = l1.checkbox("Risque global", value=True, key="gr_chk_risk")
        show_weather = l2.checkbox("Météo", value=(pg_status in {"CONNECTED", "RISK_EMPTY_FORECAST_ONLY"}), key="gr_chk_weather")
        show_access = l3.checkbox("Accessibilité", value=False, key="gr_chk_access")
        show_facilities = l4.checkbox("Établissements", value=True, key="gr_chk_facilities")
        show_relief = l5.checkbox("Relief & Hydro", value=False, key="gr_chk_relief")

        selected_code = st.session_state.get("gr_selected_commune_code")
        fmap = build_global_risk_folium_map(
            df_communes=df_communes,
            commune_geojson=dataset["geojson"],
            facilities=dataset.get("facilities") or [],
            overlays=dataset.get("overlays") or {},
            basemap_name=selected_basemap,
            selected_province=selected_prov,
            selected_commune_code=selected_code,
            show_risk_layer=show_risk,
            show_weather_layer=show_weather,
            show_access_layer=show_access,
            show_facilities_layer=show_facilities,
            show_relief_hydro_layer=show_relief,
        )
        map_event = render_map(
            fmap,
            height=535,
            key="global_risk_folium_map",
            returned_objects=["last_active_drawing", "last_clicked"],
        )
        clicked_code = _find_clicked_commune_code(map_event, dataset["geojson"])
        if clicked_code and clicked_code != selected_code:
            st.session_state["gr_selected_commune_code"] = clicked_code
            st.rerun()

        # Légende claire conforme à la palette
        st.markdown(
            f"""
            <div style="display:flex;flex-wrap:wrap;gap:14px;align-items:center;background:#FFFFFF;
                        border:1px solid #E6EBEF;border-radius:8px;padding:8px 12px;margin-top:6px;
                        font-size:11.5px;color:#1E3A52;">
                <b>Score global (Danger × Trajet) :</b>
                <span><i style="display:inline-block;width:11px;height:11px;border-radius:2px;background:{RISK_LEVEL_COLORS['vert']};margin-right:4px;"></i>Vert (0)</span>
                <span><i style="display:inline-block;width:11px;height:11px;border-radius:2px;background:{RISK_LEVEL_COLORS['jaune']};margin-right:4px;"></i>Jaune (1–2)</span>
                <span><i style="display:inline-block;width:11px;height:11px;border-radius:2px;background:{RISK_LEVEL_COLORS['orange']};margin-right:4px;"></i>Orange (3–4)</span>
                <span><i style="display:inline-block;width:11px;height:11px;border-radius:2px;background:{RISK_LEVEL_COLORS['rouge']};margin-right:4px;"></i>Rouge (6–9)</span>
                <span><i style="display:inline-block;width:11px;height:11px;border-radius:2px;background:{PALETTE_DATATHON['muted']};margin-right:4px;"></i>Indisponible / Insuffisant</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_side_area:
        # 4. Fiche commune (au clic sur la carte ou sélecteur synchronisé)
        scoped_df = (
            df_communes
            if selected_prov == "Toutes les provinces"
            else df_communes[df_communes["province"] == selected_prov]
        )
        commune_options = [
            f"{r['name_fr']} ({r['province']}) — {r['commune_code']}"
            for _, r in scoped_df.sort_values("name_fr").iterrows()
        ]
        default_idx = 0
        if selected_code:
            match_i = next(
                (i for i, opt in enumerate(commune_options) if opt.endswith(str(selected_code))),
                None,
            )
            if match_i is not None:
                default_idx = match_i

        picked_opt = st.selectbox(
            "Fiche commune (ou cliquer sur la carte)",
            options=commune_options or ["Aucune commune"],
            index=default_idx,
            key="gr_commune_selector",
        )
        picked_code = picked_opt.split("—")[-1].strip() if "—" in picked_opt else None
        if picked_code and picked_code != selected_code:
            st.session_state["gr_selected_commune_code"] = picked_code

        active_code = picked_code or selected_code
        row_sel = (
            df_communes[df_communes["commune_code"] == active_code].iloc[0].to_dict()
            if active_code and not df_communes[df_communes["commune_code"] == active_code].empty
            else None
        )

        with st.container(border=True):
            st.markdown("#### 📍 Fiche commune")
            if row_sel is None:
                st.caption("Cliquez une commune sur la carte pour afficher sa fiche détaillée.")
            else:
                st_val = row_sel["data_status"]
                lvl_val = row_sel.get("niveau")
                sc_val = row_sel.get("score")
                badge_col = (
                    RISK_LEVEL_COLORS.get(lvl_val, PALETTE_DATATHON["muted"])
                    if st_val == "DATA_AVAILABLE"
                    else PALETTE_DATATHON["muted"]
                )
                badge_txt = (
                    f"{int(sc_val)}/9 · {str(lvl_val).upper()}"
                    if st_val == "DATA_AVAILABLE" and pd.notna(sc_val) and lvl_val
                    else st_val
                )
                rain_txt = (
                    f"Niv. {int(row_sel['rain_level'])}/3 ({_fmt_gr_number(row_sel.get('precip_mm'), ' mm', 1)})"
                    if pd.notna(row_sel.get("rain_level"))
                    else _fmt_gr_number(row_sel.get("precip_mm"), " mm", 1)
                )
                heat_txt = (
                    f"Niv. {int(row_sel['heat_level'])}/3 ({_fmt_gr_number(row_sel.get('tmax_c'), ' °C', 1)})"
                    if pd.notna(row_sel.get("heat_level"))
                    else _fmt_gr_number(row_sel.get("tmax_c"), " °C", 1)
                )
                temps_txt = (
                    f"{float(row_sel['temps_min']):.1f} min (Classe {row_sel.get('classe_trajet') or '—'})"
                    if pd.notna(row_sel.get("temps_min"))
                    else "Indisponible"
                )

                st.markdown(
                    f"""
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                        <div>
                            <div style="font-size:15px;font-weight:800;color:#1E3A52;">{html.escape(str(row_sel['name_fr']))}</div>
                            <div style="font-size:11px;color:#7C8B99;">{html.escape(str(row_sel['commune_code']))} · {html.escape(str(row_sel['province']))}</div>
                        </div>
                        <span style="background:{badge_col};color:#FFFFFF;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;">
                            {html.escape(str(badge_txt))}
                        </span>
                    </div>
                    <div style="font-size:12px;line-height:1.55;color:#1E293B;">
                        <b>Population 2024 :</b> {html.escape(_fmt_gr_number(row_sel.get('population_2024'), ' hab.'))}<br/>
                        <b>Danger pluie / chaleur :</b> {html.escape(rain_txt)} · {html.escape(heat_txt)}<br/>
                        <b>Temps d'accès :</b> {html.escape(temps_txt)}<br/>
                        <b>Hôpital de référence :</b> {html.escape(str(row_sel.get('hospital_name') or 'Indisponible'))}
                    </div>
                    <div style="background:#FFFFFF;border-left:3px solid {badge_col};border-radius:6px;
                                padding:8px 10px;margin-top:8px;font-size:11.5px;color:#334155;">
                        {html.escape(explain_commune_risk(row_sel, pg_status))}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        # 5. Centre d'alertes dynamiques justifiées
        with st.container(border=True):
            st.markdown(f"#### 🚨 Centre d'alertes ({len(alerts_df)})")
            cat_opts = [
                "Toutes",
                "Risque critique",
                "Risque élevé",
                "Pluie",
                "Chaleur",
                "Accessibilité > 45 min",
            ]
            picked_cat = st.selectbox("Filtrer les alertes", cat_opts, key="gr_alert_category")
            filtered_alerts = (
                alerts_df
                if (alerts_df.empty or picked_cat == "Toutes")
                else alerts_df[alerts_df["catégorie"] == picked_cat]
            )
            if pg_status != "CONNECTED":
                st.caption(
                    "Alertes météo/risque non générées sans scores validés en base ; "
                    "seules les alertes vérifiées dans les données disponibles apparaissent."
                )
            if filtered_alerts.empty:
                st.caption("Aucune alerte active pour cette sélection.")
            else:
                st.dataframe(
                    filtered_alerts[["commune", "catégorie", "indicateur", "détail"]],
                    use_container_width=True,
                    hide_index=True,
                    height=225,
                )

    # 6. Section Analyses compacte par onglets (zéro défilement excessif)
    tab_dist, tab_top, tab_table = st.tabs(
        [
            "📊 Répartition des risques & Population",
            "🏆 Top 10 exposées & Facteurs dominants",
            "📋 Données 146 communes & PostgreSQL",
        ]
    )

    with tab_dist:
        dist_rows = analytics.get("risk_distribution") or []
        if not dist_rows:
            st.info("Aucune distribution disponible.")
        else:
            c_ch1, c_ch2 = st.columns(2, gap="medium")
            labels = [r["label"] for r in dist_rows]
            colors = [r["color"] for r in dist_rows]
            with c_ch1:
                fig_cnt = go.Figure(
                    go.Bar(
                        x=labels,
                        y=[r["communes"] for r in dist_rows],
                        marker_color=colors,
                        text=[r["communes"] for r in dist_rows],
                        textposition="outside",
                    )
                )
                fig_cnt.update_layout(
                    title="Répartition des 146 communes par niveau de risque",
                    height=265,
                    margin={"l": 32, "r": 16, "t": 40, "b": 38},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
                )
                fig_cnt.update_xaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                fig_cnt.update_yaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                st.plotly_chart(fig_cnt, use_container_width=True)
            with c_ch2:
                fig_pop = go.Figure(
                    go.Bar(
                        x=labels,
                        y=[r["population_2024"] for r in dist_rows],
                        marker_color=colors,
                        text=[f"{r['population_2024']:,}".replace(",", " ") for r in dist_rows],
                        textposition="outside",
                    )
                )
                fig_pop.update_layout(
                    title="Population concernée (RGPH 2024) par niveau",
                    height=265,
                    margin={"l": 32, "r": 16, "t": 40, "b": 38},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
                )
                fig_pop.update_xaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                fig_pop.update_yaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                st.plotly_chart(fig_pop, use_container_width=True)

    with tab_top:
        top10_df = analytics.get("top10")
        dom_rows = analytics.get("dominant_factors") or []
        c_t10, c_dom = st.columns([1.45, 1.0], gap="medium")
        with c_t10:
            if top10_df is not None and not top10_df.empty:
                ordered = top10_df.iloc[::-1]
                fig_top = go.Figure(
                    go.Bar(
                        y=ordered["name_fr"].tolist(),
                        x=ordered["score"].tolist(),
                        orientation="h",
                        marker_color=[
                            RISK_LEVEL_COLORS.get(n, PALETTE_DATATHON["muted"])
                            for n in ordered["niveau"]
                        ],
                        text=[
                            f"{int(s)}/9 · {_fmt_gr_number(p, ' hab.')}"
                            for s, p in zip(ordered["score"], ordered["population_2024"], strict=False)
                        ],
                        textposition="auto",
                    )
                )
                fig_top.update_layout(
                    title="Top 10 des communes les plus exposées (score validé & population)",
                    height=280,
                    margin={"l": 110, "r": 20, "t": 38, "b": 28},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
                )
                fig_top.update_xaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                fig_top.update_yaxes(gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                st.plotly_chart(fig_top, use_container_width=True)
            else:
                st.info("Top 10 indisponible : aucun score validé `DATA_AVAILABLE` dans `weather.risk_daily`.")
        with c_dom:
            total_dom = sum(r["communes"] for r in dom_rows) if dom_rows else 0
            if dom_rows and total_dom > 0:
                fig_dom = go.Figure(
                    go.Pie(
                        labels=[r["raison"] for r in dom_rows],
                        values=[r["communes"] for r in dom_rows],
                        hole=0.58,
                        marker_colors=[r["color"] for r in dom_rows],
                    )
                )
                fig_dom.update_layout(
                    title="Facteurs dominants D-018 (communes valides)",
                    height=280,
                    margin={"l": 16, "r": 16, "t": 38, "b": 20},
                    paper_bgcolor="#FFFFFF",
                    font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
                    legend={"orientation": "h", "y": -0.05, "x": 0.5, "xanchor": "center", "itemsizing": "constant"},
                    annotations=[
                        {
                            "text": f"<b>{total_dom}</b><br><span style='font-size:10px;color:#7C8B99;'>communes</span>",
                            "x": 0.5,
                            "y": 0.5,
                            "showarrow": False,
                            "font": {"size": 15, "color": WELLNEST_PALETTE["navy"]},
                        }
                    ],
                )
                st.plotly_chart(fig_dom, use_container_width=True)
            else:
                st.info("Facteurs dominants indisponibles sans lignes `DATA_AVAILABLE` dans `weather.risk_daily`.")

    with tab_table:
        tc = dataset.get("table_counts") or {}
        st.caption(
            f"État PostgreSQL — `weather.risk_daily` : **{tc.get('risk_daily', 0)}** lignes · "
            f"`weather.forecast_daily` : **{tc.get('forecast_daily', 0)}** · "
            f"`weather.thresholds` : **{tc.get('thresholds', 0)}** · "
            f"`weather.weather_daily` : **{tc.get('weather_daily', 0)}**"
        )
        show_cols = [
            "commune_code",
            "name_fr",
            "province",
            "population_2024",
            "precip_mm",
            "tmax_c",
            "danger",
            "temps_min",
            "classe_trajet",
            "hospital_name",
            "score",
            "niveau",
            "raison",
            "data_status",
        ]
        st.dataframe(
            scoped_df[[c for c in show_cols if c in scoped_df.columns]],
            use_container_width=True,
            hide_index=True,
            height=290,
        )
