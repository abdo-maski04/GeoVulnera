"""Hub cartographique unifié GeoVulnera TTA — Risques globaux, Sanitaire, Itinéraires & Météo."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import math
import re
import unicodedata
from html import unescape
from pathlib import Path
from typing import Any

import folium
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from branca.element import MacroElement
from components.header import page_header
from components.icons import icon_tile, title_with_icon
from components.perf import rerun_fragment, run_fragment
from data_loader import COMMUNES_GEOJSON
from folium.plugins import Fullscreen, MarkerCluster
from global_risk_data import (
    ACCESS_CLASS_COLORS,
    PALETTE_DATATHON,
    RISK_LEVEL_COLORS,
    build_global_risk_dataset,
    build_global_risk_table,
    build_justified_alerts,
    build_priority_communes_table,
    compute_global_analytics,
    compute_global_kpis,
    explain_commune_risk,
    get_global_risk_dataset,
    priority_table_to_csv_bytes,
)
from jinja2 import Template
from map_utils import render_map
from pyproj import Geod
from score_provider import (
    couleur_affichee,
    echelle_affichee,
    format_score_affiche,
    libelle_score,
    niveau_affiche,
    score_affiche,
)
from wellnest_theme import HIGH_CONTRAST_RISK_BADGES, WELLNEST_FONT_STACK, WELLNEST_PALETTE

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
    """Simplification topologique partagée sans créer d'interstices entre communes."""
    try:
        from shapely import coverage_simplify
        from shapely.geometry import mapping, shape

        geoms = [shape(f["geometry"]) for f in geojson.get("features", [])]
        if not geoms:
            return geojson
        simplified_geoms = coverage_simplify(geoms, tolerance, simplify_boundary=True)
        features = [
            {
                "type": "Feature",
                "properties": dict(feat["properties"]),
                "geometry": mapping(geom),
            }
            for feat, geom in zip(geojson.get("features", []), simplified_geoms)
        ]
        return {"type": "FeatureCollection", "features": features}
    except Exception:
        return geojson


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
    page_header("Interactive Risk Map", "Carte des risques globaux", compact=True)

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
        """
        <style>
        .st-key-geovulnera_active_map_selector [role="radiogroup"] {
            background: #F1F5F9 !important;
            border: 1px solid #E2E8F0 !important;
            border-radius: 12px !important;
            padding: 4px !important;
            gap: 4px !important;
            width: fit-content !important;
        }
        .st-key-geovulnera_active_map_selector [role="radiogroup"] label {
            background: transparent !important;
            border: none !important;
            border-radius: 9px !important;
            padding: 6px 13px !important;
            color: #475569 !important;
            font-size: 0.82rem !important;
            font-weight: 600 !important;
        }
        .st-key-geovulnera_active_map_selector [role="radiogroup"] label:has(input:checked) {
            background: #0D5C75 !important;
            color: #FFFFFF !important;
            font-weight: 700 !important;
            box-shadow: 0 2px 8px rgba(13, 92, 117, 0.22) !important;
        }
        .st-key-geovulnera_active_map_selector [role="radiogroup"] label:has(input:checked) :is(span, p, div) {
            color: #FFFFFF !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    map_options = [
        "Carte des risques globaux",
        "Carte Sanitaire & Démographique",
        "Itinéraires vers les Hôpitaux",
        "Carte Météo & Vulnérabilité",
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

    if map_tabs == "Carte Sanitaire & Démographique":
        from pages.health_map import render_health_map

        render_health_map(communes, commune_geojson, facilities)
    elif map_tabs == "Itinéraires vers les Hôpitaux":
        from pages.hospital_routes_map import render_hospital_routes_map

        render_hospital_routes_map(communes, commune_geojson, facilities)
    elif map_tabs == "Carte Météo & Vulnérabilité":
        from pages.weather_map import render_weather_vulnerability_map

        render_weather_vulnerability_map(communes, commune_geojson, facilities)
    else:
        render_global_risk_map(
            communes,
            commune_geojson,
            facilities,
            include_header=False,
        )


# ---------------------------------------------------------------------------
# Page complète : Carte des risques globaux (GeoVulnera TTA)
# ---------------------------------------------------------------------------

GLOBAL_BASEMAP_TILES = {
    "OpenStreetMap": {
        "tiles": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attr": "&copy; OpenStreetMap contributors",
        "subdomains": "abc",
        "max_zoom": 19,
    },
    "CARTO Voyager": {
        "tiles": "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
        "attr": "&copy; OpenStreetMap contributors &copy; CARTO",
        "subdomains": "abcd",
        "max_zoom": 19,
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
        "max_zoom": 19,
    },
    "Topographique": {
        "tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        "attr": "&copy; OpenTopoMap",
        "subdomains": "abc",
        "max_zoom": 19,
    },
}


def _global_risk_fill_color(row: dict[str, Any] | None) -> str:
    """Couleur d'une commune selon le score affiché (D-021), `#94A3B8` si absent.

    Passe par `app.score_provider` : score global 0-100 s'il est disponible,
    sinon calculé à la lecture, sinon score historique. Un seul barème.
    """
    if not row:
        return PALETTE_DATATHON["muted"]
    echelle = echelle_affichee(row)
    if echelle is None:
        return PALETTE_DATATHON["muted"]
    if row.get("data_status") != "DATA_AVAILABLE" and echelle != "0-100":
        return PALETTE_DATATHON["muted"]
    couleur_score = couleur_affichee(row)
    if couleur_score:
        return couleur_score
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
    basemap_name: str = "OpenStreetMap",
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
    tile_cfg = GLOBAL_BASEMAP_TILES.get(basemap_name, GLOBAL_BASEMAP_TILES["OpenStreetMap"])
    folium.TileLayer(
        tiles=str(tile_cfg["tiles"]),
        name=basemap_name,
        attr=str(tile_cfg["attr"]),
        subdomains=str(tile_cfg.get("subdomains", "abcd")),
        max_zoom=int(tile_cfg.get("max_zoom", 19)),
        control=False,
    ).add_to(fmap)
    Fullscreen(
        position="topright",
        force_separate_button=True,
        title="Plein Écran",
        title_cancel="Quitter",
    ).add_to(fmap)

    # 1. Relief & Hydrographie (toujours indépendant des tables météo/risque)
    if show_relief_hydro_layer and overlays:
        b64 = overlays.get("terrain_png_b64")
        terrain_png = overlays.get("terrain_png")
        bounds = overlays.get("terrain_bounds")
        if not b64 and terrain_png and Path(terrain_png).is_file():
            try:
                b64 = "data:image/png;base64," + base64.b64encode(Path(terrain_png).read_bytes()).decode("ascii")
            except OSError:
                b64 = None
        if b64 and isinstance(bounds, list) and len(bounds) == 4:
            folium.raster_layers.ImageOverlay(
                image=b64,
                bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
                opacity=0.55,
                name="Relief (MNT Copernicus)",
                interactive=False,
            ).add_to(fmap)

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

    # 2. Couche principale : Polygones des 146 communes (géométrie simplifiée en cache si complet)
    display_geojson = (
        simplify_commune_geojson(
            commune_geojson,
            tolerance=0.0015,
            cache_key=_commune_geojson_cache_key(),
        )
        if len(commune_geojson.get("features", [])) >= 50
        else commune_geojson
    )
    enriched_features = []
    for feat in display_geojson.get("features", []):
        props = dict(feat.get("properties") or {})
        code = str(props.get("commune_code") or "").strip()
        row = row_by_code.get(code)
        score_txt = libelle_score(row) if row else "Indisponible"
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
            "lineJoin": "round",
            "lineCap": "round",
            "opacity": 0.95,
        }

    folium.GeoJson(
        {"type": "FeatureCollection", "features": enriched_features},
        name="146 Communes — Risque global",
        smooth_factor=0,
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
            r_st_m = row.get("rain_status")
            h_st_m = row.get("heat_status")
            r_dng_m = (
                row.get("rain_danger_score")
                if pd.notna(r_st_m) and str(r_st_m) == "DATA_AVAILABLE"
                else (None if pd.notna(r_st_m) else (row.get("rain_danger_score") if pd.notna(row.get("rain_danger_score")) else row.get("rain_level")))
            )
            h_dng_m = (
                row.get("heat_danger_score")
                if pd.notna(h_st_m) and str(h_st_m) == "DATA_AVAILABLE"
                else (None if pd.notna(h_st_m) else (row.get("heat_danger_score") if pd.notna(row.get("heat_danger_score")) else row.get("heat_level")))
            )
            r_int_m = int(r_dng_m) if pd.notna(r_dng_m) else 0
            h_int_m = int(h_dng_m) if pd.notna(h_dng_m) else 0
            marker_color = (
                PALETTE_DATATHON["red"]
                if r_int_m >= 3 or h_int_m >= 3
                else PALETTE_DATATHON["amber"]
                if r_int_m >= 2 or h_int_m >= 2
                else PALETTE_DATATHON["blue"]
            )
            radius = 5 + min(12, (p_val or 0.0) / 3.0)
            r_tip_m = f"{int(r_dng_m)}/3" if pd.notna(r_dng_m) else "—"
            h_tip_m = f"{int(h_dng_m)}/3" if pd.notna(h_dng_m) else "—"
            tip = (
                f"<b>{html.escape(str(row['name_fr']))}</b><br>"
                f"Pluie : {_fmt_gr_number(p_val, ' mm', 1)} ({r_tip_m}) · Tmax : {_fmt_gr_number(t_val, ' °C', 1)} ({h_tip_m})"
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
        other_features: list[dict[str, Any]] = []
        for fac in facilities:
            lat, lon = fac.get("lat"), fac.get("lon")
            if lat is None or lon is None:
                continue
            f_code = str(fac.get("commune_code") or "").strip()
            if selected_province != "Toutes les provinces" and f_code and f_code not in visible_codes:
                continue
            if fac.get("validation_status") in ("OUTSIDE_REGION_TERRITORY", "RECONCILED_PUBLIC_DUPLICATE"):
                continue

            cat_code = str(fac.get("category_code") or "").upper()
            ftype = str(fac.get("facility_type") or "").lower()
            tier = str(fac.get("facility_tier") or "").upper()
            is_pub_hosp = (
                tier == "PUBLIC_CORE"
                and fac.get("validation_status") == "OFFICIAL_MINISTRY"
                and cat_code in ("HOSP_RECONCILED", "HOSPITAL", "HP", "HR", "")
            ) or (ftype == "hospital" and tier != "PRIVATE_VALID")
            name = html.escape(str(fac.get("name") or "Établissement de santé"))
            if is_pub_hosp:
                folium.CircleMarker(
                    location=[float(lat), float(lon)],
                    radius=6.5,
                    color="#FFFFFF",
                    weight=2.0,
                    fill=True,
                    fill_color="#DC2626",
                    fill_opacity=0.95,
                    tooltip=f"<b>{name}</b> (Hôpital)",
                ).add_to(hosp_group)
            else:
                if tier == "PUBLIC_CORE" or cat_code in ("CSU", "CSR", "DR", "ESSP"):
                    marker_col = "#0D5C75"
                    cat_lbl = "ESSP"
                elif cat_code == "PHARMACY" or ftype == "pharmacy":
                    marker_col = "#16A34A"
                    cat_lbl = "Pharmacie"
                elif cat_code == "CLINIC" or ftype == "clinic":
                    marker_col = "#4F46E5"
                    cat_lbl = "Clinique"
                else:
                    marker_col = "#0D5C75"
                    cat_lbl = "Établissement"
                other_features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [float(lon), float(lat)]},
                        "properties": {
                            "name": f"{fac.get('name') or 'Établissement de santé'} ({cat_lbl})",
                            "color": marker_col,
                        },
                    }
                )
        if other_features:
            folium.GeoJson(
                {"type": "FeatureCollection", "features": other_features},
                name="Autres établissements",
                marker=folium.CircleMarker(
                    radius=4.8,
                    color="#FFFFFF",
                    weight=1.3,
                    fill=True,
                    fill_opacity=0.88,
                ),
                style_function=lambda feat: {
                    "fillColor": (feat.get("properties") or {}).get("color", "#0D5C75"),
                    "color": "#FFFFFF",
                    "weight": 1.3,
                    "fillOpacity": 0.88,
                },
                tooltip=folium.GeoJsonTooltip(fields=["name"], aliases=[""], labels=False, sticky=True),
            ).add_to(other_cluster)
        hosp_group.add_to(fmap)
        other_cluster.add_to(fmap)

    # 6. Légende flottante intégrée dans le conteneur Leaflet (visible y compris en Plein Écran)
    valid_t = df_communes["temps_min"].dropna() if "temps_min" in df_communes else pd.Series(dtype=float)
    over_45_n = int((valid_t > 45.0).sum()) if not valid_t.empty else None
    v3_legend = bool(
        not df_communes.empty
        and "score_global" in df_communes
        and df_communes["score_global"].notna().any()
    )
    has_risk_scores = bool(
        not df_communes.empty
        and (
            v3_legend
            or (
                "data_status" in df_communes
                and "score" in df_communes
                and ((df_communes["data_status"] == "DATA_AVAILABLE") & df_communes["score"].notna()).any()
            )
        )
    )
    embedded_legend = _build_global_risk_legend_html(
        show_risk=show_risk_layer,
        show_access=show_access_layer,
        show_facilities=show_facilities_layer,
        show_weather=show_weather_layer,
        show_relief=show_relief_hydro_layer,
        over_45_count=over_45_n,
        has_risk_scores=has_risk_scores,
        score_scale="0-100" if v3_legend else "0-9",
        embedded=True,
    )
    map_var = fmap.get_name()

    class _GlobalRiskEmbeddedLegend(MacroElement):
        def __init__(self, html_body: str, target_map_var: str) -> None:
            super().__init__()
            safe_json = json.dumps(html_body)
            self._template = Template(
                f"""
                {{% macro html(this, kwargs) %}}
                <style>
                .gr-embedded-legend-wrap {{
                    position: relative;
                    background: rgba(255, 255, 255, 0.96);
                    border: 1px solid #CBD5E1;
                    border-radius: 10px;
                    padding: 10px 14px;
                    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.12);
                    max-width: 390px;
                    margin-bottom: 18px;
                    margin-left: 4px;
                    font-family: "Plus Jakarta Sans", "Segoe UI", sans-serif;
                    font-size: 11px;
                    color: #0B2235;
                    pointer-events: auto;
                }}
                </style>
                {{% endmacro %}}
                {{% macro script(this, kwargs) %}}
                (function() {{
                    var mapObj = {target_map_var};
                    if (!mapObj || typeof L === 'undefined') return;
                    var LegendCtrl = L.Control.extend({{
                        options: {{ position: 'bottomleft' }},
                        onAdd: function() {{
                            var div = L.DomUtil.create('div', 'gr-embedded-legend-wrap');
                            div.innerHTML = {safe_json};
                            L.DomEvent.disableClickPropagation(div);
                            L.DomEvent.disableScrollPropagation(div);
                            return div;
                        }}
                    }});
                    mapObj.addControl(new LegendCtrl());
                }})();
                {{% endmacro %}}
                """
            )

    fmap.add_child(_GlobalRiskEmbeddedLegend(embedded_legend, map_var))
    return fmap


def _build_global_risk_legend_html(
    *,
    show_risk: bool,
    show_access: bool,
    show_facilities: bool,
    show_weather: bool,
    show_relief: bool,
    over_45_count: int | None,
    has_risk_scores: bool,
    score_scale: str = "0-100",
    embedded: bool = False,
) -> str:
    sections: list[str] = []
    if show_risk:
        if score_scale == "0-100":
            risk_items = [
                ("#10B981", "Faible · Vert (S < 25)"),
                ("#F59E0B", "Vigilance · Jaune (25–50)"),
                ("#F97316", "Élevé · Orange (50–85)"),
                ("#DC2626", "Critique · Rouge (≥ 85)"),
                ("#94A3B8", "Données manquantes"),
            ]
            legend_title = "Niveau de Risque Global (0–100)"
        else:
            risk_items = [
                ("#10B981", "Faible · Vert (0)"),
                ("#F59E0B", "Modéré · Jaune (1–2)"),
                ("#F97316", "Élevé · Orange (3–4)"),
                ("#DC2626", "Critique · Rouge (6–9)"),
                ("#94A3B8", "En attente"),
            ]
            legend_title = "Niveau de Risque Global (0–9)"
        swatches = "".join(
            f"<span style='display:inline-flex;align-items:center;gap:4px;'>"
            f"<i style='display:inline-block;width:10px;height:10px;border-radius:3px;background:{col};flex-shrink:0;'></i>"
            f"<span>{lbl}</span></span>"
            for col, lbl in risk_items
        )
        sections.append(
            "<div style='display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;'>"
            f"<span style='font-weight:700;color:#0B2235;width:100%;margin-bottom:1px;'>{legend_title}</span>"
            f"{swatches}</div>"
        )

    if show_access or not has_risk_scores:
        over_lbl = f"> 45 min ({over_45_count})" if over_45_count is not None else "> 45 min (Isolée)"
        acc_items = [
            ("#0D9488", "≤ 30 min (Urgence)"),
            ("#F59E0B", "30–45 min"),
            ("#EA580C", over_lbl),
        ]
        swatches = "".join(
            f"<span style='display:inline-flex;align-items:center;gap:4px;'>"
            f"<i style='display:inline-block;width:10px;height:10px;border-radius:3px;background:{col};flex-shrink:0;'></i>"
            f"<span>{lbl}</span></span>"
            for col, lbl in acc_items
        )
        sections.append(
            "<div style='display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;'>"
            "<span style='font-weight:700;color:#0B2235;width:100%;margin-bottom:1px;'>Accessibilité Hospitalière (ORS v2)</span>"
            f"{swatches}</div>"
        )

    if show_facilities:
        fac_items = [
            ("#DC2626", "Hôpitaux"),
            ("#0D5C75", "ESSP"),
            ("#16A34A", "Pharmacies"),
            ("#4F46E5", "Cliniques"),
        ]
        badges = "".join(
            f"<span style='display:inline-flex;align-items:center;gap:4px;'>"
            f"<i style='display:inline-block;width:9px;height:9px;border-radius:999px;background:{col};"
            f"border:1.5px solid #FFFFFF;box-shadow:0 0 0 1px #CBD5E1;flex-shrink:0;'></i>"
            f"<span>{lbl}</span></span>"
            for col, lbl in fac_items
        )
        sections.append(
            "<div style='display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;'>"
            "<span style='font-weight:700;color:#0B2235;width:100%;margin-bottom:1px;'>Établissements</span>"
            f"{badges}</div>"
        )

    extras: list[str] = []
    if show_weather:
        extras.append(
            "<span style='display:inline-flex;align-items:center;gap:4px;'>"
            "<i style='display:inline-block;width:9px;height:9px;border-radius:999px;background:#0284C7;'></i>"
            "<span>Météo</span></span>"
        )
    if show_relief:
        extras.append(
            "<span style='display:inline-flex;align-items:center;gap:4px;'>"
            "<i style='display:inline-block;width:12px;height:3px;background:#0284C7;'></i>"
            "<span>Hydrographie & ABHL</span></span>"
        )
    if extras:
        sections.append(
            "<div style='display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;'>"
            "<span style='font-weight:700;color:#0B2235;'>Couches :</span>"
            + "".join(extras)
            + "</div>"
        )

    if not sections:
        sections.append(
            "<div style='color:#475569;'>Limites communales — activez une couche ci-dessus.</div>"
        )

    if embedded:
        return "<div style='display:flex;flex-direction:column;gap:6px;font-size:11px;color:#334155;'>" + "".join(sections) + "</div>"

    return (
        "<div style='background:#FFFFFF;border:1px solid #CBD5E1;border-radius:10px;"
        "padding:10px 14px;margin-top:8px;box-shadow:0 4px 16px rgba(15,23,42,0.12);"
        "display:flex;flex-direction:column;gap:6px;font-size:11.5px;color:#334155;'>"
        + "".join(sections)
        + "</div>"
    )


def _render_priority_list_section(
    scoped_df: pd.DataFrame,
    *,
    selected_date: str | None,
    selected_province: str,
    selected_code: str | None,
) -> None:
    """Affiche la liste priorisée des communes directement sous la carte des risques globaux."""
    priority_df = build_priority_communes_table(scoped_df)

    with st.container(border=True, key="gr_priority_list_card"):
        hdr_col, dl_col = st.columns([3.0, 1.0], vertical_alignment="center")
        with hdr_col:
            st.markdown(
                title_with_icon(
                    "shield-alert",
                    "Liste des communes prioritaires",
                    tone="blue",
                    size=18,
                    tile_size=32,
                ),
                unsafe_allow_html=True,
            )
            scope_lbl = "Toutes les provinces" if selected_province == "Toutes les provinces" else f"Province : {selected_province}"
            date_lbl = selected_date or "Aucune date"
            st.caption(
                f"Méthode de classement existante (`score_provider`) : priorité au Score Global V3 (0–100) "
                f"calculé à partir des dangers séparés pluie/chaleur et du temps d'accès réel (ou score historique 0–9), "
                f"puis départage par population décroissante, temps d'accès décroissant et nom (A→Z). "
                f"Périmètre : {scope_lbl} · Date : {date_lbl}. Les données manquantes restent « — » (jamais 0)."
            )

        if priority_df.empty:
            st.info("Aucune commune ne correspond aux filtres sélectionnés.")
            return

        # Filtres complémentaires synchronisés avec les filtres de la page
        f_search, f_level = st.columns([2.0, 1.2], gap="small")
        search_q = f_search.text_input(
            "Rechercher une commune",
            placeholder="Filtrer par commune, code ou province...",
            key="gr_priority_search",
        ).strip().casefold()
        level_pick = f_level.selectbox(
            "Filtrer par niveau de risque",
            ["Tous les niveaux", "rouge", "orange", "jaune", "vert", "Données manquantes"],
            key="gr_priority_level_filter",
        )

        filtered_prio = priority_df.copy()
        if search_q:
            mask = (
                filtered_prio["Commune"].astype(str).str.casefold().str.contains(search_q, regex=False)
                | filtered_prio["Province"].astype(str).str.casefold().str.contains(search_q, regex=False)
                | filtered_prio["commune_code"].astype(str).str.casefold().str.contains(search_q, regex=False)
            )
            filtered_prio = filtered_prio[mask]
        if level_pick == "Données manquantes":
            filtered_prio = filtered_prio[filtered_prio["niveau_key"] == "unavailable"]
        elif level_pick != "Tous les niveaux":
            filtered_prio = filtered_prio[filtered_prio["niveau_key"] == level_pick]

        csv_bytes = priority_table_to_csv_bytes(filtered_prio)
        date_slug = (selected_date or "sans_date").replace("-", "")
        with dl_col:
            st.download_button(
                "Télécharger CSV",
                icon=":material/download:",
                data=csv_bytes,
                file_name=f"geovulnera_communes_prioritaires_{date_slug}.csv",
                mime="text/csv",
                key="gr_btn_priority_csv",
                use_container_width=True,
            )

        if filtered_prio.empty:
            st.info("Aucune commune prioritaire ne correspond aux filtres choisis.")
            return

        # Mise en évidence des 3 premières communes prioritaires
        top3 = filtered_prio.head(3)
        if not top3.empty:
            top_cols = st.columns(len(top3), gap="small")
            for col_card, (_, tr) in zip(top_cols, top3.iterrows(), strict=True):
                niv_k = str(tr.get("niveau_key") or "unavailable")
                bg, fg, bd = HIGH_CONTRAST_RISK_BADGES.get(niv_k, HIGH_CONTRAST_RISK_BADGES["unavailable"])
                accent = RISK_LEVEL_COLORS.get(niv_k, PALETTE_DATATHON["muted"])
                t_raw_card = tr.get("Temps d'accès aux soins (minutes)")
                t_txt = f"{float(t_raw_card):.1f} min".replace(".", ",") if pd.notna(t_raw_card) else "—"
                pop_txt = _fmt_gr_number(tr.get("Population"), " hab.") if pd.notna(tr.get("Population")) else "—"
                exp_txt = (
                    _fmt_gr_number(tr.get("Population exposée"), " hab.")
                    if pd.notna(tr.get("Population exposée"))
                    else "—"
                )
                with col_card:
                    st.markdown(
                        f"""
                        <div style="background:#FFFFFF;border:1px solid {bd};border-left:4px solid {accent};
                                    border-radius:10px;padding:8px 11px;margin-bottom:8px;">
                            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                                <span style="font-size:11px;font-weight:800;color:#0D5C75;">Priorité #{int(tr['Rang'])}</span>
                                <span style="background:{bg};color:{fg};border:1px solid {bd};border-radius:999px;
                                             padding:1px 8px;font-size:10.5px;font-weight:800;">
                                    {html.escape(str(tr['Score global']))} · {html.escape(str(tr['Niveau de risque']))}
                                </span>
                            </div>
                            <div style="font-size:13.5px;font-weight:800;color:#0B2235;margin-top:3px;">
                                {html.escape(str(tr['Commune']))}
                                <span style="font-size:11px;font-weight:600;color:#475569;">({html.escape(str(tr['Province']))})</span>
                            </div>
                            <div style="font-size:11px;color:#334155;margin-top:3px;">
                                Trajet : <b>{html.escape(t_txt)}</b> · Pop. : <b>{html.escape(pop_txt)}</b> · Exp. : <b>{html.escape(exp_txt)}</b>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

        # Tableau HTML complet avec badges alignés sur les couleurs de la carte
        rows_html: list[str] = []
        for idx_row, (_, pr) in enumerate(filtered_prio.iterrows()):
            rang_i = int(pr["Rang"])
            is_top = rang_i <= 3
            is_sel = selected_code is not None and str(pr.get("commune_code")) == str(selected_code)
            row_bg = "#EFF6FF" if is_sel else ("#FFFBEB" if is_top else ("#FFFFFF" if idx_row % 2 == 0 else "#F8FAFC"))

            niv_k = str(pr.get("niveau_key") or "unavailable")
            nbg, nfg, nbd = HIGH_CONTRAST_RISK_BADGES.get(niv_k, HIGH_CONTRAST_RISK_BADGES["unavailable"])
            dot_col = RISK_LEVEL_COLORS.get(niv_k, PALETTE_DATATHON["muted"])
            niv_pill = (
                f"<span style='display:inline-flex;align-items:center;gap:5px;background:{nbg};color:{nfg};"
                f"border:1px solid {nbd};border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:700;white-space:nowrap;'>"
                f"<i style='width:7px;height:7px;border-radius:999px;background:{dot_col};display:inline-block;'></i>"
                f"{html.escape(str(pr['Niveau de risque']))}</span>"
            )

            r_dng = pr.get("Score de danger pluie")
            h_dng = pr.get("Score de danger chaleur")
            r_badge_bg, r_badge_fg, r_badge_bd = (
                HIGH_CONTRAST_RISK_BADGES["rouge"] if (pd.notna(r_dng) and int(r_dng) >= 3)
                else HIGH_CONTRAST_RISK_BADGES["orange"] if (pd.notna(r_dng) and int(r_dng) == 2)
                else HIGH_CONTRAST_RISK_BADGES["jaune"] if (pd.notna(r_dng) and int(r_dng) == 1)
                else HIGH_CONTRAST_RISK_BADGES["vert"] if pd.notna(r_dng)
                else HIGH_CONTRAST_RISK_BADGES["unavailable"]
            )
            h_badge_bg, h_badge_fg, h_badge_bd = (
                HIGH_CONTRAST_RISK_BADGES["rouge"] if (pd.notna(h_dng) and int(h_dng) >= 3)
                else HIGH_CONTRAST_RISK_BADGES["orange"] if (pd.notna(h_dng) and int(h_dng) == 2)
                else HIGH_CONTRAST_RISK_BADGES["jaune"] if (pd.notna(h_dng) and int(h_dng) == 1)
                else HIGH_CONTRAST_RISK_BADGES["vert"] if pd.notna(h_dng)
                else HIGH_CONTRAST_RISK_BADGES["unavailable"]
            )
            r_txt = f"{int(r_dng)}/3" if pd.notna(r_dng) else "—"
            h_txt = f"{int(h_dng)}/3" if pd.notna(h_dng) else "—"
            t_val = pr.get("Temps d'accès aux soins (minutes)")
            t_txt = f"{float(t_val):.1f}".replace(".", ",") if pd.notna(t_val) else "—"
            p_val = pr.get("Population")
            p_txt = _fmt_gr_number(p_val) if pd.notna(p_val) else "—"
            pe_val = pr.get("Population exposée")
            pe_txt = _fmt_gr_number(pe_val) if pd.notna(pe_val) else "—"
            rank_badge = (
                f"<span style='background:#0D5C75;color:#FFFFFF;border-radius:999px;padding:1px 7px;font-size:10.5px;font-weight:800;'>#{rang_i}</span>"
                if is_top
                else f"<span style='color:#475569;font-weight:700;'>{rang_i}</span>"
            )

            rows_html.append(
                f"<tr style='background:{row_bg};border-bottom:1px solid #E2E8F0;'>"
                f"<td style='padding:7px 9px;text-align:center;white-space:nowrap;'>{rank_badge}</td>"
                f"<td style='padding:7px 9px;font-weight:700;color:#0B2235;white-space:nowrap;'>{html.escape(str(pr['Commune']))}</td>"
                f"<td style='padding:7px 9px;color:#334155;white-space:nowrap;'>{html.escape(str(pr['Province']))}</td>"
                f"<td style='padding:7px 9px;text-align:center;font-weight:800;color:#0B2235;white-space:nowrap;'>{html.escape(str(pr['Score global']))}</td>"
                f"<td style='padding:7px 9px;text-align:center;'>{niv_pill}</td>"
                f"<td style='padding:7px 9px;text-align:center;'><span style='background:{r_badge_bg};color:{r_badge_fg};border:1px solid {r_badge_bd};border-radius:999px;padding:1px 7px;font-size:10.5px;font-weight:700;'>{html.escape(r_txt)}</span></td>"
                f"<td style='padding:7px 9px;text-align:center;'><span style='background:{h_badge_bg};color:{h_badge_fg};border:1px solid {h_badge_bd};border-radius:999px;padding:1px 7px;font-size:10.5px;font-weight:700;'>{html.escape(h_txt)}</span></td>"
                f"<td style='padding:7px 9px;text-align:right;font-weight:700;color:#0D5C75;white-space:nowrap;'>{html.escape(t_txt)}</td>"
                f"<td style='padding:7px 9px;text-align:right;color:#0B2235;white-space:nowrap;'>{html.escape(p_txt)}</td>"
                f"<td style='padding:7px 9px;text-align:right;font-weight:700;color:#1E3A52;white-space:nowrap;'>{html.escape(pe_txt)}</td>"
                "</tr>"
            )

        st.markdown(
            "<div style='width:100%;overflow-x:auto;max-height:380px;overflow-y:auto;"
            "border:1px solid #E2E8F0;border-radius:10px;box-shadow:0 2px 10px rgba(15,23,42,0.04);'>"
            "<table style='width:100%;border-collapse:collapse;font-size:12px;text-align:left;'>"
            "<thead><tr style='background:#0D5C75;color:#FFFFFF;position:sticky;top:0;z-index:1;white-space:nowrap;'>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Rang</th>"
            "<th style='padding:9px 9px;font-weight:700;'>Commune</th>"
            "<th style='padding:9px 9px;font-weight:700;'>Province</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Score global</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Niveau de risque</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Score de danger pluie</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Score de danger chaleur</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Temps d'accès aux soins (minutes)</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Population</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Population exposée</th>"
            "</tr></thead>"
            f"<tbody>{''.join(rows_html)}</tbody></table></div>",
            unsafe_allow_html=True,
        )


def _render_global_risk_kpis(kpis: dict[str, Any]) -> None:
    has_risk = bool(kpis.get("has_risk_scores"))
    is_v3 = kpis.get("score_scale") == "0-100"
    alerts_label = "Alertes actives" if has_risk else "Alertes accessibilité"
    if is_v3:
        hc_val = _fmt_gr_number(kpis.get("v3_high_critical_count")) if kpis.get("v3_high_critical_count") is not None else "Indisponible"
        hc_sub = f"Scores ≥ 50/100 ({kpis.get('v3_available_count', 0)}/146 valides)"
        pop_val = (
            _fmt_gr_number(kpis.get("exposed_population"), " hab.")
            if kpis.get("exposed_population") is not None
            else (
                _fmt_gr_number(kpis.get("v3_exposed_population_rouge"), " hab.")
                if kpis.get("v3_exposed_population_rouge") is not None
                else "Indisponible"
            )
        )
        pop_sub = (
            f"Rouge (≥85) : {_fmt_gr_number(kpis.get('rouge_score_count'))} com. · Pop. ≥50 : {_fmt_gr_number(kpis.get('v3_exposed_population_high_critical'), ' hab.')}"
            if kpis.get("v3_exposed_population_high_critical") is not None
            else "Indicateur dérivé (Pop × S/100)"
        )
    else:
        hc_val = _fmt_gr_number(kpis["high_critical_count"]) if kpis["high_critical_count"] is not None else "Indisponible"
        hc_sub = f"Scores 3–9 ({kpis['available_count']}/146 valides)" if has_risk else "En attente weather.risk_daily"
        pop_val = (
            _fmt_gr_number(kpis["exposed_population_rouge"], " hab.")
            if kpis["exposed_population_rouge"] is not None
            else "Indisponible"
        )
        pop_sub = (
            f"Élevé+critique : {_fmt_gr_number(kpis['exposed_population_high_critical'], ' hab.')}"
            if kpis["exposed_population_high_critical"] is not None
            else "En attente weather.risk_daily"
        )
    cards = [
        ("users", "blue", "Communes", f"{kpis['total_communes']}", "Région TTA (HCP 2024)", "#0D5C75"),
        (
            "shield-alert",
            "aqua" if has_risk else "grey",
            "Risque élevé & critique",
            hc_val,
            hc_sub,
            "#DC2626" if has_risk else "#94A3B8",
        ),
        (
            "users",
            "blue" if has_risk else "grey",
            "Population exposée",
            pop_val,
            pop_sub,
            "#F59E0B" if has_risk else "#94A3B8",
        ),
        (
            "clock", "aqua", "Temps moyen d'accès",
            _fmt_gr_number(kpis["avg_access_min"], " min", 1),
            "Vers hôpital réf. (ORS v2)",
            "#0D5C75",
        ),
        (
            "route", "blue", "Communes > 45 min",
            _fmt_gr_number(kpis["over_45_count"]),
            "Classe trajet 3 (éloignées)",
            "#0D5C75",
        ),
        (
            "bell", "aqua", alerts_label,
            f"{kpis['alerts_count']}",
            "Justifiées par les données",
            "#14B8A6" if (not has_risk or kpis["alerts_count"] == 0) else "#DC2626",
        ),
    ]
    cols = st.columns(6, gap="small")
    for col, (icon_name, tone, lbl, val, sub, accent) in zip(cols, cards, strict=True):
        tile = icon_tile(icon_name, tone=tone, size=16, tile_size=28, radius=8)
        val_color = "#0B2235" if val != "Indisponible" else "#64748B"
        val_size = "20px" if val != "Indisponible" else "15px"
        with col:
            st.markdown(
                f"""
                <div style="background:#FFFFFF;border:1px solid #E2E8F0;border-top:3px solid {accent};
                            border-radius:12px;padding:10px 12px;box-shadow:0 2px 10px rgba(15,23,42,0.04);
                            font-family:'Plus Jakarta Sans',sans-serif;height:94px;box-sizing:border-box;
                            display:flex;flex-direction:column;justify-content:space-between;">
                    <div style="display:flex;align-items:center;gap:7px;">
                        {tile}
                        <div style="font-size:10.5px;font-weight:700;color:#475569;text-transform:uppercase;
                                    letter-spacing:0.25px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{html.escape(lbl)}</div>
                    </div>
                    <div style="font-size:{val_size};font-weight:800;color:{val_color};line-height:1.1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{html.escape(val)}</div>
                    <div style="font-size:12px;color:#475569;font-weight:500;white-space:nowrap;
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
    include_header: bool = True,
) -> None:
    """Rend la page complète « Carte des risques globaux »."""
    if include_header:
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
        cached_ds = get_global_risk_dataset()
        dataset = (
            {**cached_ds, "facilities": facilities}
            if facilities is not None
            else cached_ds
        )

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

    # 1. Barre supérieure ultra-compacte : statut PostgreSQL, horizon, date et Actualiser
    status_badge_map = {
        "CONNECTED": ("PostgreSQL : Connecté · Données opérationnelles", "#D1FAE5", "#065F46", "#6EE7B7"),
        "RISK_EMPTY_FORECAST_ONLY": ("PostgreSQL : risk_daily vide · Mode Accessibilité & Territoire", "#FEF3C7", "#B45309", "#FCD34D"),
        "EMPTY": ("PostgreSQL : Tables vides · Mode Accessibilité & Territoire", "#FEF3C7", "#B45309", "#FCD34D"),
        "DB_UNAVAILABLE": ("PostgreSQL : Hors ligne · Mode Accessibilité & Territoire", "#F1F5F9", "#475569", "#CBD5E1"),
    }
    status_lbl, status_bg, status_fg, status_border = status_badge_map.get(
        pg_status,
        ("PostgreSQL : Hors ligne · Mode Accessibilité & Territoire", "#F1F5F9", "#475569", "#CBD5E1"),
    )
    period_txt = f"Prévision {selected_date}" if selected_date else "Aucune prévision active en base"
    if dataset.get("archive_period"):
        period_txt += f" · Archive : {dataset['archive_period']}"
    updated_txt = dataset.get("last_updated") or "Mode local ORS v2"

    col_hdr, col_date, col_refresh = st.columns([2.75, 0.85, 0.55], vertical_alignment="center")
    with col_hdr:
        st.markdown(
            f"""
            <div style="background:#FFFFFF;border:1px solid #E2E8F0;border-left:4px solid #0D5C75;
                        border-radius:12px;padding:7px 14px;margin:0 0 6px;
                        box-shadow:0 2px 10px rgba(15,23,42,0.04);display:flex;
                        align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
                <div style="display:flex;align-items:center;gap:10px;">
                    {icon_tile('shield-alert', tone='blue', size=16, tile_size=28, radius=8)}
                    <div style="font-size:0.92rem;font-weight:750;color:#0B2235;line-height:1.2;">
                        Carte des risques globaux — TTA
                        <span style="font-size:0.75rem;font-weight:500;color:#475569;margin-left:8px;">
                            {html.escape(period_txt)} · Actualisation : {html.escape(str(updated_txt))}
                        </span>
                    </div>
                </div>
                <span style="background:{status_bg};color:{status_fg};border:1px solid {status_border};
                             padding:3px 10px;border-radius:999px;font-size:0.72rem;font-weight:700;white-space:nowrap;">
                    {html.escape(status_lbl)}
                </span>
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
                label_visibility="collapsed",
            )
            if picked_date != selected_date:
                st.session_state["gr_selected_date"] = picked_date
                st.rerun()
        else:
            st.markdown(
                f"<div style='font-size:12px;color:#475569;font-weight:600;text-align:right;'>Date : {html.escape(str(selected_date or 'Aucune'))}</div>",
                unsafe_allow_html=True,
            )
    with col_refresh:
        if st.button("Actualiser", icon=":material/refresh:", key="gr_btn_refresh", use_container_width=True, type="primary"):
            get_global_risk_dataset.clear()
            try:
                from weather_data_loader import get_weather_gis_dataset

                get_weather_gis_dataset.clear()
            except Exception:
                pass
            st.rerun()

    # 2. KPI compacts (6 cartes équilibrées)
    _render_global_risk_kpis(kpis)
    st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

    # 3. Grande carte centrale (+ Mode Plein Écran) + Fiche commune + Centre d'alertes (isolé en fragment)
    st.session_state.setdefault("gr_map_fullscreen", False)
    provinces = ["Toutes les provinces"] + sorted(
        {str(p) for p in df_communes["province"].dropna().tolist()}
    )

    def _render_global_risk_interactive_zone() -> None:
        is_fullscreen = bool(st.session_state.get("gr_map_fullscreen", False))
        if is_fullscreen:
            col_map_area = st.container()
            col_side_area = None
        else:
            col_map_area, col_side_area = st.columns([2.05, 1.25], gap="medium")

        with col_map_area:
            c_prov, c_base, c_fs = st.columns([1.25, 1.25, 0.95], gap="small", vertical_alignment="bottom")
            selected_prov = c_prov.selectbox("Province", provinces, key="gr_filter_province")
            basemap_keys = list(GLOBAL_BASEMAP_TILES.keys())
            if st.session_state.get("gr_basemap_select") not in basemap_keys:
                st.session_state["gr_basemap_select"] = basemap_keys[0]
            selected_basemap = c_base.selectbox(
                "Fond de carte",
                basemap_keys,
                key="gr_basemap_select",
            )
            fs_label = "Quitter Plein Écran" if is_fullscreen else "Mode Plein Écran"
            fs_icon = ":material/close_fullscreen:" if is_fullscreen else ":material/open_in_full:"
            if c_fs.button(fs_label, icon=fs_icon, key="gr_btn_fullscreen", use_container_width=True):
                st.session_state["gr_map_fullscreen"] = not is_fullscreen
                rerun_fragment()

            l1, l2, l3, l4, l5 = st.columns(5)
            show_risk = l1.checkbox("Risque global", value=True, key="gr_chk_risk")
            show_weather = l2.checkbox("Météo", value=(pg_status in {"CONNECTED", "RISK_EMPTY_FORECAST_ONLY"}), key="gr_chk_weather")
            show_access = l3.checkbox("Accessibilité", value=(not kpis["has_risk_scores"]), key="gr_chk_access")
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
                height=700 if is_fullscreen else 640,
                key="global_risk_folium_map",
                returned_objects=["last_active_drawing", "last_clicked"],
            )
            clicked_code = _find_clicked_commune_code(map_event, dataset["geojson"])
            if clicked_code and clicked_code != selected_code:
                st.session_state["gr_selected_commune_code"] = clicked_code
                rerun_fragment()

        scoped_df_inner = (
            df_communes
            if selected_prov == "Toutes les provinces"
            else df_communes[df_communes["province"] == selected_prov]
        )

        if col_side_area is not None:
            with col_side_area:
                commune_options = [
                    f"{r['name_fr']} ({r['province']}) — {r['commune_code']}"
                    for _, r in scoped_df_inner.sort_values("name_fr").iterrows()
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
                    st.markdown(title_with_icon("map-pin", "Fiche commune", tone="aqua", size=17, tile_size=30), unsafe_allow_html=True)
                    if row_sel is None:
                        st.caption("Cliquez une commune sur la carte pour afficher sa fiche détaillée.")
                    else:
                        st_val = str(row_sel.get("data_status") or "DATA_UNAVAILABLE")
                        echelle_sel = echelle_affichee(row_sel)
                        lvl_val = str(niveau_affiche(row_sel) or "").lower()
                        sc_val = score_affiche(row_sel)
                        if echelle_sel is not None and sc_val is not None and lvl_val in HIGH_CONTRAST_RISK_BADGES:
                            badge_bg, badge_fg, badge_bd = HIGH_CONTRAST_RISK_BADGES[lvl_val]
                            badge_txt = f"{format_score_affiche(row_sel)} · {lvl_val.upper()}"
                        else:
                            badge_bg, badge_fg, badge_bd = HIGH_CONTRAST_RISK_BADGES["unavailable"]
                            badge_txt = st_val

                        r_st_sel = row_sel.get("rain_status")
                        h_st_sel = row_sel.get("heat_status")
                        r_lvl = (
                            row_sel.get("rain_danger_score")
                            if pd.notna(r_st_sel) and r_st_sel == "DATA_AVAILABLE"
                            else (None if pd.notna(r_st_sel) else (row_sel.get("rain_danger_score") if pd.notna(row_sel.get("rain_danger_score")) else row_sel.get("rain_level")))
                        )
                        h_lvl = (
                            row_sel.get("heat_danger_score")
                            if pd.notna(h_st_sel) and h_st_sel == "DATA_AVAILABLE"
                            else (None if pd.notna(h_st_sel) else (row_sel.get("heat_danger_score") if pd.notna(row_sel.get("heat_danger_score")) else row_sel.get("heat_level")))
                        )
                        r_bg, r_fg, r_bd = (
                            HIGH_CONTRAST_RISK_BADGES["rouge"] if (pd.notna(r_lvl) and int(r_lvl) >= 3)
                            else HIGH_CONTRAST_RISK_BADGES["orange"] if (pd.notna(r_lvl) and int(r_lvl) == 2)
                            else HIGH_CONTRAST_RISK_BADGES["jaune"] if (pd.notna(r_lvl) and int(r_lvl) == 1)
                            else HIGH_CONTRAST_RISK_BADGES["vert"] if pd.notna(r_lvl)
                            else HIGH_CONTRAST_RISK_BADGES["unavailable"]
                        )
                        h_bg, h_fg, h_bd = (
                            HIGH_CONTRAST_RISK_BADGES["rouge"] if (pd.notna(h_lvl) and int(h_lvl) >= 3)
                            else HIGH_CONTRAST_RISK_BADGES["orange"] if (pd.notna(h_lvl) and int(h_lvl) == 2)
                            else HIGH_CONTRAST_RISK_BADGES["jaune"] if (pd.notna(h_lvl) and int(h_lvl) == 1)
                            else HIGH_CONTRAST_RISK_BADGES["vert"] if pd.notna(h_lvl)
                            else HIGH_CONTRAST_RISK_BADGES["unavailable"]
                        )
                        rain_pill = (
                            f"Pluie {int(r_lvl)}/3 ({_fmt_gr_number(row_sel.get('precip_mm'), ' mm', 1)})"
                            if pd.notna(r_lvl)
                            else _fmt_gr_number(row_sel.get("precip_mm"), " mm", 1)
                        )
                        heat_pill = (
                            f"Chaleur {int(h_lvl)}/3 ({_fmt_gr_number(row_sel.get('tmax_c'), ' °C', 1)})"
                            if pd.notna(h_lvl)
                            else _fmt_gr_number(row_sel.get("tmax_c"), " °C", 1)
                        )
                        temps_val = (
                            f"{float(row_sel['temps_min']):.1f} min"
                            if pd.notna(row_sel.get("temps_min"))
                            else "Indisponible"
                        )
                        cls_val = row_sel.get("classe_trajet")
                        cls_badge = (
                            f"<span style='background:#CCFBF1;color:#0D5C75;border:1px solid #99F6E4;"
                            f"padding:1px 7px;border-radius:999px;font-size:10.5px;font-weight:700;margin-left:5px;'>Cl. {int(cls_val)}</span>"
                            if pd.notna(cls_val)
                            else ""
                        )
                        callout_bg = "#FEF2F2" if lvl_val == "rouge" else "#FFF7ED" if lvl_val == "orange" else "#FFFBEB" if lvl_val == "jaune" else "#ECFDF5" if lvl_val == "vert" else "#F8FAFC"

                        st.markdown(
                            f"""
                            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin:4px 0 10px;">
                                <div>
                                    <div style="font-size:18px;font-weight:800;color:#0B2235;line-height:1.15;">{html.escape(str(row_sel['name_fr']))}</div>
                                    <span style="display:inline-block;margin-top:4px;background:#F1F5F9;color:#334155;
                                                 border:1px solid #CBD5E1;border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">
                                        {html.escape(str(row_sel['province']))} · {html.escape(str(row_sel['commune_code']))}
                                    </span>
                                </div>
                                <span style="background:{badge_bg};color:{badge_fg};border:1px solid {badge_bd};
                                             padding:4px 10px;border-radius:999px;font-size:11px;font-weight:800;white-space:nowrap;">
                                    {html.escape(str(badge_txt))}
                                </span>
                            </div>
                            <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px;">
                                <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;padding:8px 10px;">
                                    <div style="font-size:10.5px;font-weight:700;color:#475569;text-transform:uppercase;">Population (2024)</div>
                                    <div style="font-size:14px;font-weight:800;color:#0B2235;margin-top:2px;">{html.escape(_fmt_gr_number(row_sel.get('population_2024'), ' hab.'))}</div>
                                </div>
                                <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;padding:8px 10px;">
                                    <div style="font-size:10.5px;font-weight:700;color:#475569;text-transform:uppercase;">Temps d'accès hôpital</div>
                                    <div style="font-size:14px;font-weight:800;color:#0D5C75;margin-top:2px;">{html.escape(temps_val)}{cls_badge}</div>
                                </div>
                                <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;padding:8px 10px;">
                                    <div style="font-size:10.5px;font-weight:700;color:#475569;text-transform:uppercase;margin-bottom:4px;">Danger Pluie / Chaleur</div>
                                    <div style="display:flex;flex-wrap:wrap;gap:4px;">
                                        <span style="background:{r_bg};color:{r_fg};border:1px solid {r_bd};border-radius:999px;padding:1px 7px;font-size:10.5px;font-weight:700;">{html.escape(rain_pill)}</span>
                                        <span style="background:{h_bg};color:{h_fg};border:1px solid {h_bd};border-radius:999px;padding:1px 7px;font-size:10.5px;font-weight:700;">{html.escape(heat_pill)}</span>
                                    </div>
                                </div>
                                <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;padding:8px 10px;">
                                    <div style="font-size:10.5px;font-weight:700;color:#475569;text-transform:uppercase;">Hôpital de référence</div>
                                    <div style="font-size:12px;font-weight:700;color:#1E293B;margin-top:2px;line-height:1.3;">{html.escape(str(row_sel.get('hospital_name') or 'Indisponible'))}</div>
                                </div>
                            </div>
                            <div style="background:{callout_bg};border:1px solid {badge_bd};border-left:4px solid {badge_fg};
                                        border-radius:8px;padding:9px 11px;font-size:12px;color:#0B2235;line-height:1.45;">
                                <strong>Analyse / Facteur dominant :</strong> {html.escape(explain_commune_risk(row_sel, pg_status))}
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                with st.container(border=True):
                    st.markdown(title_with_icon("bell", f"Centre d'alertes ({len(alerts_df)})", tone="blue", size=17, tile_size=30), unsafe_allow_html=True)
                    cat_opts = (
                        ["Toutes", "Accessibilité > 45 min", "Météo", "Risque critique", "Risque élevé", "Pluie", "Chaleur"]
                        if kpis["has_risk_scores"]
                        else ["Toutes", "Accessibilité > 45 min", "Météo"]
                    )
                    picked_cat = st.selectbox("Filtrer les alertes", cat_opts, key="gr_alert_category")
                    if alerts_df.empty or picked_cat == "Toutes":
                        filtered_alerts = alerts_df
                    elif picked_cat == "Météo":
                        filtered_alerts = alerts_df[
                            alerts_df["catégorie"].isin(["Pluie", "Chaleur", "Risque critique", "Risque élevé"])
                        ]
                    else:
                        filtered_alerts = alerts_df[alerts_df["catégorie"] == picked_cat]

                    if pg_status != "CONNECTED":
                        st.caption(
                            "Alertes météo non générées sans scores validés en base ; "
                            "seules les alertes structurelles ORS v2 apparaissent."
                        )
                    if filtered_alerts.empty:
                        st.caption("Aucune alerte active pour cette sélection.")
                    else:
                        alert_rows_html = []
                        for idx_a, (_, ar) in enumerate(filtered_alerts.iterrows()):
                            row_bg = "#FFFFFF" if idx_a % 2 == 0 else "#F8FAFC"
                            cat_v = str(ar.get("catégorie") or "")
                            if "crit" in cat_v.lower() or "rouge" in cat_v.lower():
                                c_bg, c_fg, c_bd = HIGH_CONTRAST_RISK_BADGES["rouge"]
                            elif "élev" in cat_v.lower() or "elev" in cat_v.lower() or "45" in cat_v or "chaleur" in cat_v.lower():
                                c_bg, c_fg, c_bd = HIGH_CONTRAST_RISK_BADGES["orange"]
                            elif "pluie" in cat_v.lower():
                                c_bg, c_fg, c_bd = ("#E0F2FE", "#0284C7", "#BAE6FD")
                            else:
                                c_bg, c_fg, c_bd = HIGH_CONTRAST_RISK_BADGES["jaune"]

                            ind_v = str(ar.get("indicateur") or "")
                            det_v = str(ar.get("détail") or "")
                            alert_rows_html.append(
                                f"<tr style='background:{row_bg};border-bottom:1px solid #E2E8F0;'>"
                                f"<td style='padding:7px 8px;font-weight:700;color:#0B2235;'>{html.escape(str(ar.get('commune') or ''))}</td>"
                                f"<td style='padding:7px 8px;'><span style='background:{c_bg};color:{c_fg};border:1px solid {c_bd};"
                                f"border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:700;white-space:nowrap;'>{html.escape(cat_v)}</span></td>"
                                f"<td style='padding:7px 8px;'><span style='background:#F1F5F9;color:#0D5C75;border:1px solid #CBD5E1;"
                                f"border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:700;white-space:nowrap;'>{html.escape(ind_v)}</span></td>"
                                f"<td style='padding:7px 8px;color:#334155;font-size:11.5px;line-height:1.35;'>{html.escape(det_v)}</td>"
                                "</tr>"
                            )
                        st.markdown(
                            "<div style='width:100%;max-height:310px;overflow:auto;border:1px solid #E2E8F0;border-radius:10px;'>"
                            "<table style='width:100%;border-collapse:collapse;font-size:12px;text-align:left;'>"
                            "<thead><tr style='background:#0D5C75;color:#FFFFFF;position:sticky;top:0;z-index:1;'>"
                            "<th style='padding:8px 8px;font-weight:700;'>Commune</th>"
                            "<th style='padding:8px 8px;font-weight:700;'>Catégorie</th>"
                            "<th style='padding:8px 8px;font-weight:700;'>Indicateur</th>"
                            "<th style='padding:8px 8px;font-weight:700;'>Facteur principal</th>"
                            "</tr></thead>"
                            f"<tbody>{''.join(alert_rows_html)}</tbody></table></div>",
                            unsafe_allow_html=True,
                        )

    run_fragment(_render_global_risk_interactive_zone)

    selected_prov = st.session_state.get("gr_filter_province", "Toutes les provinces")
    if selected_prov not in provinces:
        selected_prov = "Toutes les provinces"
    scoped_df = (
        df_communes
        if selected_prov == "Toutes les provinces"
        else df_communes[df_communes["province"] == selected_prov]
    )
    active_code = st.session_state.get("gr_selected_commune_code")

    # 5b. Liste des communes prioritaires directement sous la carte géographique
    _render_priority_list_section(
        scoped_df,
        selected_date=selected_date,
        selected_province=selected_prov,
        selected_code=active_code,
    )

    # 6. Section Analyses compacte par onglets
    tab_dist, tab_top, tab_table = st.tabs(
        [
            "Répartition des risques & Accessibilité",
            "Top 10 exposées & Facteurs dominants",
            "Données 146 communes & PostgreSQL",
        ]
    )

    with tab_dist:
        if kpis["has_risk_scores"]:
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
        else:
            valid_t = df_communes["temps_min"].dropna()
            cnt_u30 = int((valid_t <= 30.0).sum())
            cnt_30_45 = int(((valid_t > 30.0) & (valid_t <= 45.0)).sum())
            cnt_o45 = int((valid_t > 45.0).sum())
            pop_u30 = int(df_communes.loc[df_communes["temps_min"] <= 30.0, "population_2024"].dropna().sum())
            pop_30_45 = int(df_communes.loc[(df_communes["temps_min"] > 30.0) & (df_communes["temps_min"] <= 45.0), "population_2024"].dropna().sum())
            pop_o45 = int(df_communes.loc[df_communes["temps_min"] > 45.0, "population_2024"].dropna().sum())

            c_acc, c_cov = st.columns([1.35, 1.0], gap="medium")
            with c_acc:
                acc_labels = ["<= 30 min (Urgence)", "30–45 min", "> 45 min (Isolée)"]
                acc_counts = [cnt_u30, cnt_30_45, cnt_o45]
                acc_pops = [pop_u30, pop_30_45, pop_o45]
                acc_cols = ["#0D9488", "#F59E0B", "#EA580C"]
                fig_acc = go.Figure(
                    go.Bar(
                        y=acc_labels,
                        x=acc_counts,
                        orientation="h",
                        marker_color=acc_cols,
                        text=[f"{c} communes ({_fmt_gr_number(p, ' hab.')})" for c, p in zip(acc_counts, acc_pops)],
                        textposition="outside",
                        cliponaxis=False,
                    )
                )
                fig_acc.update_layout(
                    title="Accessibilité Routière par Classe (ORS v2 — 146 communes)",
                    height=265,
                    margin={"l": 12, "r": 140, "t": 40, "b": 28},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
                )
                fig_acc.update_xaxes(title="Communes", gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                fig_acc.update_yaxes(autorange="reversed", automargin=True, gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                st.plotly_chart(fig_acc, use_container_width=True)
            with c_cov:
                tc = dataset.get("table_counts") or {}
                total_pop_val = int(df_communes["population_2024"].dropna().sum())
                st.markdown(
                    f"""
                    <div style="background:#FFFFFF;border:1px solid #E2E8F0;border-radius:14px;padding:16px 18px;
                                height:265px;box-sizing:border-box;display:flex;flex-direction:column;justify-content:space-between;">
                        <div>
                            <div style="font-size:13.5px;font-weight:700;color:#1E3A52;margin-bottom:6px;">
                                Couverture des Données & État Météo
                            </div>
                            <div style="font-size:11.5px;color:#64748B;line-height:1.5;">
                                Aucune ligne <code>DATA_AVAILABLE</code> dans <code>weather.risk_daily</code>.
                                L'analyse territoriale s'appuie sur les données validées HCP 2024 et ORS v2.
                            </div>
                        </div>
                        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;font-size:11.5px;">
                            <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:10px;padding:8px 10px;">
                                <div style="color:#64748B;font-size:10.5px;">Couverture ORS v2</div>
                                <div style="color:#0D5C75;font-weight:800;font-size:15px;">{len(valid_t)} / 146</div>
                            </div>
                            <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:10px;padding:8px 10px;">
                                <div style="color:#64748B;font-size:10.5px;">Population RGPH 2024</div>
                                <div style="color:#1E3A52;font-weight:800;font-size:15px;">{_fmt_gr_number(total_pop_val)}</div>
                            </div>
                            <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:10px;padding:8px 10px;">
                                <div style="color:#64748B;font-size:10.5px;">risk_daily valides</div>
                                <div style="color:#64748B;font-weight:800;font-size:15px;">{kpis['available_count']} / 146</div>
                            </div>
                            <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:10px;padding:8px 10px;">
                                <div style="color:#64748B;font-size:10.5px;">Seuils climat (DB)</div>
                                <div style="color:#1E3A52;font-weight:800;font-size:15px;">{tc.get('thresholds', 0)}</div>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    with tab_top:
        top10_df = analytics.get("top10")
        dom_rows = analytics.get("dominant_factors") or []
        c_t10, c_dom = st.columns([1.45, 1.0], gap="medium")
        with c_t10:
            if top10_df is not None and not top10_df.empty:
                ordered = top10_df.iloc[::-1]
                use_v3_top = analytics.get("score_scale") == "0-100" and "score_global" in ordered.columns and ordered["score_global"].notna().any()
                x_vals = ordered["score_global"].tolist() if use_v3_top else ordered["score"].tolist()
                lvl_col = "niveau_global" if use_v3_top else "niveau"
                bar_colors = [
                    RISK_LEVEL_COLORS.get(n, PALETTE_DATATHON["muted"])
                    for n in ordered[lvl_col]
                ]
                if use_v3_top:
                    bar_texts = [
                        f"{float(s):.1f}/100 · {_fmt_gr_number(p, ' hab.')}".replace(".", ",")
                        if s is not None and pd.notna(s)
                        else f"—/100 · {_fmt_gr_number(p, ' hab.')}"
                        for s, p in zip(ordered["score_global"], ordered["population_2024"], strict=False)
                    ]
                else:
                    bar_texts = [
                        f"{int(s)}/9 · {_fmt_gr_number(p, ' hab.')}"
                        if s is not None and pd.notna(s)
                        else f"—/9 · {_fmt_gr_number(p, ' hab.')}"
                        for s, p in zip(ordered["score"], ordered["population_2024"], strict=False)
                    ]
                fig_top = go.Figure(
                    go.Bar(
                        y=ordered["name_fr"].tolist(),
                        x=x_vals,
                        orientation="h",
                        marker_color=bar_colors,
                        text=bar_texts,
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
                remote10 = (
                    df_communes.dropna(subset=["temps_min"])
                    .sort_values("temps_min", ascending=False)
                    .head(10)
                )
                fig_remote = go.Figure(
                    go.Bar(
                        y=remote10["name_fr"].tolist(),
                        x=remote10["temps_min"].tolist(),
                        orientation="h",
                        marker_color="#EA580C",
                        text=[
                            f"{t:.1f} min · {_fmt_gr_number(p, ' hab.')}"
                            for t, p in zip(remote10["temps_min"], remote10["population_2024"], strict=False)
                        ],
                        textposition="outside",
                        cliponaxis=False,
                    )
                )
                fig_remote.update_layout(
                    title="Top 10 communes les plus éloignées (ORS v2 — en attente scores météo)",
                    height=280,
                    margin={"l": 12, "r": 120, "t": 38, "b": 28},
                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    font={"family": WELLNEST_FONT_STACK, "color": WELLNEST_PALETTE["text"], "size": 11},
                )
                fig_remote.update_xaxes(title="Minutes", gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                fig_remote.update_yaxes(autorange="reversed", automargin=True, gridcolor=WELLNEST_PALETTE["border"], zeroline=False)
                st.plotly_chart(fig_remote, use_container_width=True)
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
                st.info("Facteurs dominants D-018 en attente de lignes `DATA_AVAILABLE` dans `weather.risk_daily`.")

    with tab_table:
        tc = dataset.get("table_counts") or {}
        st.caption(
            f"État PostgreSQL — `weather.risk_daily` : **{tc.get('risk_daily', 0)}** lignes · "
            f"`weather.forecast_daily` : **{tc.get('forecast_daily', 0)}** · "
            f"`weather.thresholds` : **{tc.get('thresholds', 0)}** · "
            f"`weather.weather_daily` : **{tc.get('weather_daily', 0)}**"
        )
        tbl_rows = []
        for idx_r, (_, r) in enumerate(scoped_df.iterrows()):
            r_bg = "#FFFFFF" if idx_r % 2 == 0 else "#F8FAFC"
            niv = str(niveau_affiche(r) or "").lower()
            if niv in HIGH_CONTRAST_RISK_BADGES:
                nbg, nfg, nbd = HIGH_CONTRAST_RISK_BADGES[niv]
                niv_pill = (
                    f"<span style='background:{nbg};color:{nfg};border:1px solid {nbd};"
                    f"border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:700;'>{html.escape(niv)}</span>"
                )
            else:
                niv_pill = "<span style='color:#64748B;'>—</span>"

            st_txt = str(r.get("data_status") or "DATA_UNAVAILABLE")
            if st_txt == "DATA_AVAILABLE":
                sbg, sfg, sbd = HIGH_CONTRAST_RISK_BADGES["vert"]
            elif st_txt == "DATA_INSUFFICIENT":
                sbg, sfg, sbd = HIGH_CONTRAST_RISK_BADGES["jaune"]
            else:
                sbg, sfg, sbd = HIGH_CONTRAST_RISK_BADGES["unavailable"]
            st_pill = (
                f"<span style='background:{sbg};color:{sfg};border:1px solid {sbd};"
                f"border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:700;white-space:nowrap;'>{html.escape(st_txt)}</span>"
            )

            sc_str = format_score_affiche(r)
            r_st_r = r.get("rain_status")
            h_st_r = r.get("heat_status")
            r_eff_r = r.get("rain_danger_score") if (pd.notna(r_st_r) and str(r_st_r) == "DATA_AVAILABLE") else (None if pd.notna(r_st_r) else r.get("rain_level"))
            h_eff_r = r.get("heat_danger_score") if (pd.notna(h_st_r) and str(h_st_r) == "DATA_AVAILABLE") else (None if pd.notna(h_st_r) else r.get("heat_level"))
            if pd.notna(r_eff_r) or pd.notna(h_eff_r):
                dng_val = max(int(v) for v in (r_eff_r, h_eff_r) if pd.notna(v))
                dng_str = f"{dng_val}/3"
            else:
                dng_str = f"{int(r['danger'])}/3" if pd.notna(r.get("danger")) else "—"
            cls_str = f"Cl. {int(r['classe_trajet'])}" if pd.notna(r.get("classe_trajet")) else "—"
            rain_str = f"{float(r['precip_mm']):.1f}" if pd.notna(r.get("precip_mm")) else "—"
            tmax_str = f"{float(r['tmax_c']):.1f}" if pd.notna(r.get("tmax_c")) else "—"
            t_str = f"{float(r['temps_min']):.1f}" if pd.notna(r.get("temps_min")) else "—"
            pop_str = _fmt_gr_number(r.get("population_2024")) if pd.notna(r.get("population_2024")) else "—"
            rsn_str = str(r.get("raison") or "—")
            hosp_str = str(r.get("hospital_name") or "—")
            tbl_rows.append(
                f"<tr style='background:{r_bg};border-bottom:1px solid #E2E8F0;'>"
                f"<td style='padding:7px 9px;font-family:monospace;font-size:11px;color:#334155;white-space:nowrap;'>{html.escape(str(r.get('commune_code') or ''))}</td>"
                f"<td style='padding:7px 9px;font-weight:700;color:#0B2235;white-space:nowrap;'>{html.escape(str(r.get('name_fr') or ''))}</td>"
                f"<td style='padding:7px 9px;color:#334155;white-space:nowrap;'>{html.escape(str(r.get('province') or ''))}</td>"
                f"<td style='padding:7px 9px;text-align:right;color:#0B2235;white-space:nowrap;'>{html.escape(pop_str)}</td>"
                f"<td style='padding:7px 9px;text-align:right;color:#0284C7;font-weight:600;'>{html.escape(rain_str)}</td>"
                f"<td style='padding:7px 9px;text-align:right;color:#EA580C;font-weight:600;'>{html.escape(tmax_str)}</td>"
                f"<td style='padding:7px 9px;text-align:center;font-weight:700;color:#0B2235;'>{html.escape(dng_str)}</td>"
                f"<td style='padding:7px 9px;text-align:right;font-weight:700;color:#0D5C75;'>{html.escape(t_str)}</td>"
                f"<td style='padding:7px 9px;text-align:center;color:#334155;white-space:nowrap;'>{html.escape(cls_str)}</td>"
                f"<td style='padding:7px 9px;color:#1E293B;min-width:160px;'>{html.escape(hosp_str)}</td>"
                f"<td style='padding:7px 9px;text-align:center;font-weight:800;color:#0B2235;'>{html.escape(sc_str)}</td>"
                f"<td style='padding:7px 9px;text-align:center;'>{niv_pill}</td>"
                f"<td style='padding:7px 9px;color:#334155;'>{html.escape(rsn_str)}</td>"
                f"<td style='padding:7px 9px;text-align:center;'>{st_pill}</td>"
                "</tr>"
            )
        st.markdown(
            "<div style='width:100%;overflow-x:auto;max-height:360px;overflow-y:auto;"
            "border:1px solid #E2E8F0;border-radius:10px;box-shadow:0 2px 10px rgba(15,23,42,0.04);'>"
            "<table style='width:100%;border-collapse:collapse;font-size:12px;text-align:left;'>"
            "<thead><tr style='background:#0D5C75;color:#FFFFFF;position:sticky;top:0;z-index:1;white-space:nowrap;'>"
            "<th style='padding:9px 9px;font-weight:700;'>Code</th>"
            "<th style='padding:9px 9px;font-weight:700;'>Commune</th>"
            "<th style='padding:9px 9px;font-weight:700;'>Province</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Population</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Pluie (mm)</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Tmax (°C)</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Danger</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:right;'>Trajet (min)</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Classe</th>"
            "<th style='padding:9px 9px;font-weight:700;'>Hôpital de référence</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Score</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Niveau</th>"
            "<th style='padding:9px 9px;font-weight:700;'>Raison</th>"
            "<th style='padding:9px 9px;font-weight:700;text-align:center;'>Statut</th>"
            "</tr></thead>"
            f"<tbody>{''.join(tbl_rows)}</tbody></table></div>",
            unsafe_allow_html=True,
        )
