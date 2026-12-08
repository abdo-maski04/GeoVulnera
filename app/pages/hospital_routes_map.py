"""Carte interactive des 146 Itinéraires Routiers Hospitaliers — GeoVulnera TTA.

Organisation harmonisée Wellnest en 3 colonnes :
- En-tête compact (~70 px) avec indicateurs clés
- Colonne gauche (~23%) : Tous les filtres et couches géospatiales
- Colonne centre (~55%) : Onglets « Carte interactive » et « Vue 3D » + légende unique bas-gauche
- Colonne droite (~22%) : Fiche itinéraire sélectionné (distance, durée, classe, hôpital)
- Tableau des itinéraires replié par défaut en bas avec export CSV intégré
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pydeck as pdk
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parents[2]
TERRAIN_PNG = ROOT / "data" / "processed" / "terrain" / "tta_hillshade_display.png"
TERRAIN_META_JSON = ROOT / "data" / "processed" / "terrain" / "tta_terrain_metadata.json"
HYDRO_RIVERS_GEOJSON = ROOT / "data" / "processed" / "hydro" / "tta_hydrorivers.geojson"
HYDRO_BASINS_GEOJSON = ROOT / "data" / "processed" / "hydro" / "tta_hydrobasins.geojson"
HAZARDS_GEOJSON = ROOT / "data" / "processed" / "hazards" / "tta_territorial_constraints.geojson"
ISOCHRONES_GEOJSON = ROOT / "data" / "processed" / "isochrones_tta_estimated.geojson"

try:
    from components.icons import icon_tile, lucide_svg, title_with_icon
    from components.perf import rerun_fragment, run_fragment
    from data_loader import get_clipped_hillshade_b64, load_v2_routes_consolidated
except ImportError:
    from app.components.icons import icon_tile, lucide_svg, title_with_icon
    from app.components.perf import rerun_fragment, run_fragment
    from app.data_loader import get_clipped_hillshade_b64, load_v2_routes_consolidated

_OSM_PYDECK_STYLE = {
    "version": 8,
    "sources": {
        "osm": {
            "type": "raster",
            "tiles": ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            "tileSize": 256,
            "attribution": "© OpenStreetMap contributors",
        }
    },
    "layers": [
        {
            "id": "osm-tiles",
            "type": "raster",
            "source": "osm",
            "minzoom": 0,
            "maxzoom": 19,
        }
    ],
}
_OSM_PYDECK_STYLE_URI = "data:application/json;base64," + base64.b64encode(
    json.dumps(_OSM_PYDECK_STYLE).encode("utf-8")
).decode("ascii")

try:
    from pages.leaflet_sig_builder import generate_leaflet_sig_html
except ImportError:
    try:
        from app.pages.leaflet_sig_builder import generate_leaflet_sig_html
    except ImportError:
        from leaflet_sig_builder import generate_leaflet_sig_html


def _get_map_center_and_zoom(
    routes_df: pd.DataFrame,
    selected_code: str | None = None,
) -> tuple[float, float, float]:
    """Calcule le centrage et le niveau de zoom optimal."""
    if selected_code and not routes_df.empty:
        target = routes_df[routes_df["commune_code"] == selected_code]
        if not target.empty:
            row = target.iloc[0]
            mid_lat = (row["start_lat"] + row["hospital_lat"]) / 2.0
            mid_lon = (row["start_lon"] + row["hospital_lon"]) / 2.0
            return float(mid_lat), float(mid_lon), 10.0

    if not routes_df.empty:
        avg_lat = float(routes_df["start_lat"].mean())
        avg_lon = float(routes_df["start_lon"].mean())
        return avg_lat, avg_lon, 8.25

    return 35.35, -5.35, 8.25


def _access_class_info(temps_min: float | None) -> tuple[str, str, str]:
    """Retourne (classe_label, badge_bg, badge_fg) selon les seuils stricts <15 / 15-45 / >45."""
    if temps_min is None or pd.isna(temps_min):
        return ("Indisponible", "#F1F5F9", "#64748B")
    t = float(temps_min)
    if t < 15.0:
        return ("Classe 1 · < 15 min (Rapide)", "#DCFCE7", "#15803D")
    if t <= 45.0:
        return ("Classe 2 · 15–45 min (Modéré)", "#FEF3C7", "#92400E")
    return ("Classe 3 · > 45 min (Éloigné)", "#FEE2E2", "#B91C1C")


@st.cache_data(show_spinner=False)
def _load_auxiliary_layers() -> dict[str, Any]:
    """Charge en cache les couches géospatiales auxiliaires (hydro, aléas, isochrones, terrain)."""
    data = {
        "hydro_rivers": None,
        "hydro_basins": None,
        "hazards": None,
        "isochrones": None,
        "terrain_bounds": [-6.2923, 34.4560, -3.7540, 35.9730],
        "terrain_png_b64": None,
    }

    if HYDRO_RIVERS_GEOJSON.exists():
        with HYDRO_RIVERS_GEOJSON.open("r", encoding="utf-8") as f:
            data["hydro_rivers"] = json.load(f)

    if HYDRO_BASINS_GEOJSON.exists():
        with HYDRO_BASINS_GEOJSON.open("r", encoding="utf-8") as f:
            data["hydro_basins"] = json.load(f)

    if HAZARDS_GEOJSON.exists():
        with HAZARDS_GEOJSON.open("r", encoding="utf-8") as f:
            haz_gj = json.load(f)
            for feat in haz_gj.get("features", []):
                p = feat.get("properties", {})
                alea = p.get("type_alea", "")
                if "Inondation" in alea:
                    p["fill_color"] = [2, 132, 199, 85]
                    p["line_color"] = [2, 132, 199, 220]
                else:
                    p["fill_color"] = [234, 88, 12, 85]
                    p["line_color"] = [234, 88, 12, 220]
            data["hazards"] = haz_gj

    if ISOCHRONES_GEOJSON.exists():
        with ISOCHRONES_GEOJSON.open("r", encoding="utf-8") as f:
            iso_gj = json.load(f)
            palette = {
                15: ([39, 150, 111, 65], [39, 150, 111, 200]),
                30: ([67, 168, 164, 55], [67, 168, 164, 180]),
                45: ([229, 161, 58, 50], [229, 161, 58, 160]),
                60: ([206, 82, 82, 45], [206, 82, 82, 150]),
            }
            for feat in iso_gj.get("features", []):
                m = feat.get("properties", {}).get("isochrone_min", 60)
                fc, lc = palette.get(m, ([100, 100, 100, 40], [100, 100, 100, 150]))
                feat["properties"]["fill_color"] = fc
                feat["properties"]["line_color"] = lc
            data["isochrones"] = iso_gj

    if TERRAIN_META_JSON.exists():
        try:
            with TERRAIN_META_JSON.open("r", encoding="utf-8") as f:
                meta = json.load(f)
                data["terrain_bounds"] = meta.get("bounds", data["terrain_bounds"])
        except Exception:
            pass

    if TERRAIN_PNG.exists():
        try:
            data["terrain_png_b64"] = get_clipped_hillshade_b64(TERRAIN_PNG, data["terrain_bounds"]) or None
        except Exception:
            data["terrain_png_b64"] = None

    return data


def _clean_prop_val(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (list, tuple)):
        return list(val)
    if isinstance(val, (float, int)) and pd.isna(val):
        return None
    if isinstance(val, str):
        return val
    try:
        if pd.isna(val):
            return None
    except Exception:
        pass
    return val


def _pydeck_bottom_left_legend_html(active_layers: dict[str, bool]) -> str:
    """Légende unique dynamique bas-gauche pour la Vue 3D, limitée aux couches actives."""
    parts: list[str] = []
    if active_layers.get("routes"):
        parts.append(
            "<div><b>Itinéraires :</b> <span style='color:#1d4ed8;'>━</span> ORS v2 · "
            "<span style='color:#27966F;'>━</span> Protégé v1</div>"
        )
    if active_layers.get("communes"):
        parts.append(
            "<div><b>Accès :</b> <span style='color:#27966F;'>■</span> ≤15m · "
            "<span style='color:#E5A13A;'>■</span> 15–45m · <span style='color:#CE5252;'>■</span> >45m</div>"
        )
    if active_layers.get("hospitals"):
        parts.append("<div><b>Hôpitaux :</b> ● Référents publics (16)</div>")
    if active_layers.get("hydro"):
        parts.append("<div><b>Hydrographie :</b> <span style='color:#0284c7;'>━</span> Oueds HydroRIVERS</div>")
    if active_layers.get("hazards"):
        parts.append("<div><b>Contraintes ABHL :</b> <span style='color:#0284c7;'>■</span> Crues · <span style='color:#ea580c;'>■</span> Pentes</div>")
    if active_layers.get("isochrones"):
        parts.append(
            "<div><b>Isochrones :</b> "
            "<span style='color:#059669;'>■</span> ≤15m · "
            "<span style='color:#14B8A6;'>■</span> 15–30m · "
            "<span style='color:#F59E0B;'>■</span> 30–45m · "
            "<span style='color:#EA580C;'>■</span> 45–60m · "
            "<span style='color:#DC2626;'>■</span> &gt;60m</div>"
        )
    if active_layers.get("terrain"):
        parts.append("<div><b>Relief :</b> MNT Copernicus</div>")
    if active_layers.get("origins"):
        parts.append("<div><b>Chefs-lieux :</b> ● Origines routières</div>")

    body = "".join(parts) or "<div style='color:#7C8B99;'>Aucune couche active</div>"
    return (
        "<div style='display:inline-block;background:rgba(255,255,255,0.96);border:1px solid #E6EBEF;"
        "border-radius:12px;padding:8px 12px;font-size:11px;color:#1B2B3A;margin-top:6px;"
        "box-shadow:0 4px 14px rgba(30,58,82,0.08);line-height:1.5;'>"
        "<div style='font-weight:700;color:#1E3A52;margin-bottom:3px;'>Légende des couches actives</div>"
        f"{body}</div>"
    )


def _build_threshold_isochrones_geojson(
    routes_df: pd.DataFrame,
    communes_gj: dict[str, Any] | None,
) -> dict[str, Any]:
    """Regroupe les vrais polygones communaux par palier exact de temps de trajet (ordre inversé)."""
    empty_fc: dict[str, Any] = {"type": "FeatureCollection", "features": []}
    if routes_df.empty or not communes_gj:
        return empty_fc

    geom_by_code = {
        str(feat.get("properties", {}).get("commune_code")): feat.get("geometry")
        for feat in communes_gj.get("features", [])
        if feat.get("properties", {}).get("commune_code") and feat.get("geometry")
    }
    if not geom_by_code:
        return empty_fc

    try:
        from shapely.geometry import mapping, shape
        from shapely.ops import unary_union
    except Exception:
        return empty_fc

    total_scope = len(routes_df)
    total_pop_scope = float(routes_df["population_2024"].fillna(0).sum()) if "population_2024" in routes_df.columns else 0.0

    # Ordre inversé : palier le plus large / critique en premier, palier ≤ 15 min au-dessus
    band_specs = [
        (
            "gt60",
            "Accès > 60 min",
            "Isolement sanitaire critique",
            60.0,
            None,
            "#DC2626",
            0.45,
            [220, 38, 38, 115],
            [220, 38, 38, 220],
            1,
        ),
        (
            "45_60",
            "Accès 45–60 min",
            "Accès contraint",
            45.0,
            60.0,
            "#EA580C",
            0.50,
            [234, 88, 12, 128],
            [234, 88, 12, 220],
            2,
        ),
        (
            "30_45",
            "Accès 30–45 min",
            "Accès modéré",
            30.0,
            45.0,
            "#F59E0B",
            0.50,
            [245, 158, 11, 128],
            [245, 158, 11, 220],
            3,
        ),
        (
            "15_30",
            "Accès 15–30 min",
            "Accès rapide",
            15.0,
            30.0,
            "#14B8A6",
            0.50,
            [20, 184, 166, 128],
            [20, 184, 166, 220],
            4,
        ),
        (
            "le15",
            "Accès ≤ 15 min",
            "Urgence immédiate",
            None,
            15.0,
            "#059669",
            0.55,
            [5, 150, 105, 140],
            [5, 150, 105, 220],
            5,
        ),
    ]

    features: list[dict[str, Any]] = []
    temps_series = pd.to_numeric(routes_df["temps_min"], errors="coerce")
    for (
        band_key,
        band_label,
        threshold_cat,
        min_t,
        max_t,
        hex_color,
        fill_opacity,
        fill_rgba,
        line_rgba,
        sort_order,
    ) in band_specs:
        mask = temps_series.notna()
        if min_t is not None:
            mask &= temps_series > min_t
        if max_t is not None:
            mask &= temps_series <= max_t
        band_df = routes_df[mask]
        if band_df.empty:
            continue

        shapes = []
        for code in band_df["commune_code"].astype(str):
            raw_geom = geom_by_code.get(code)
            if not raw_geom:
                continue
            try:
                geom = shape(raw_geom)
                if not geom.is_valid:
                    geom = geom.buffer(0)
                if not geom.is_empty:
                    shapes.append(geom)
            except Exception:
                continue

        if not shapes:
            continue

        merged = unary_union(shapes)
        if merged.is_empty:
            continue

        pop_band = int(band_df["population_2024"].fillna(0).sum()) if "population_2024" in band_df.columns else 0
        pct_pop = round((pop_band / total_pop_scope) * 100.0, 1) if total_pop_scope > 0 else 0.0
        features.append({
            "type": "Feature",
            "geometry": mapping(merged),
            "properties": {
                "band_key": band_key,
                "band_label": band_label,
                "threshold_category": threshold_cat,
                "isochrone_min": int(max_t) if max_t is not None else 61,
                "color": hex_color,
                "fill_opacity": fill_opacity,
                "fill_color": fill_rgba,
                "line_color": line_rgba,
                "nb_communes_couvertes": int(len(band_df)),
                "population_couverte": pop_band,
                "pct_population_regionale": pct_pop,
                "total_communes_scope": int(total_scope),
                "sort_order": sort_order,
            },
        })

    return {"type": "FeatureCollection", "features": features}


@st.cache_data(show_spinner=False)
def _cached_threshold_isochrones(
    active_codes_key: tuple[str, ...],
    _routes_df: pd.DataFrame,
    _communes_gj: dict[str, Any] | None,
) -> dict[str, Any]:
    del active_codes_key
    return _build_threshold_isochrones_geojson(_routes_df, _communes_gj)


@st.cache_data(show_spinner=False)
def _cached_hospital_leaflet_html(
    selected_province: str,
    selected_status: str,
    selected_hospital: str,
    selected_commune_code: str | None,
    active_layers_items: tuple[tuple[str, bool], ...],
    _filtered_df: pd.DataFrame,
    _hospitals_df: pd.DataFrame,
    _communes_gj: dict[str, Any],
    _aux_layers: dict[str, Any],
) -> str:
    del selected_province, selected_status, selected_hospital
    active_layers = dict(active_layers_items)
    empty_fc = {"type": "FeatureCollection", "features": []}
    active_codes = set(_filtered_df["commune_code"])
    filtered_communes_gj = (
        {
            "type": "FeatureCollection",
            "features": [
                f
                for f in _communes_gj.get("features", [])
                if f.get("properties", {}).get("commune_code") in active_codes
            ],
        }
        if _communes_gj
        else empty_fc
    )
    routes_gj = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": row["path"] if isinstance(row["path"], list) else [],
                },
                "properties": {
                    k: _clean_prop_val(v)
                    for k, v in row.items()
                    if k not in ("path", "geometry")
                },
            }
            for _, row in _filtered_df.iterrows()
        ],
    }
    visible_hosp_ids = set(_filtered_df["hospital_osm_id"]) if not _filtered_df.empty else set()
    visible_hospitals_tbl = (
        _hospitals_df[_hospitals_df["osm_id"].isin(visible_hosp_ids)]
        if visible_hosp_ids
        else _hospitals_df.iloc[0:0]
    )
    hospitals_gj = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(row["lon"]), float(row["lat"])],
                },
                "properties": {
                    k: _clean_prop_val(v)
                    for k, v in row.items()
                    if k not in ("lat", "lon", "geometry")
                },
            }
            for _, row in visible_hospitals_tbl.iterrows()
            if pd.notna(row.get("lat")) and pd.notna(row.get("lon"))
        ],
    }

    threshold_isochrones_gj = (
        _cached_threshold_isochrones(
            tuple(sorted(str(c) for c in active_codes)),
            _filtered_df,
            _communes_gj,
        )
        if active_layers.get("isochrones")
        else empty_fc
    )

    return generate_leaflet_sig_html(
        routes_geojson=routes_gj,
        hospitals_geojson=hospitals_gj,
        communes_geojson=filtered_communes_gj,
        hydro_rivers_geojson=(_aux_layers.get("hydro_rivers") or empty_fc) if active_layers.get("hydro") else empty_fc,
        hydro_basins_geojson=(_aux_layers.get("hydro_basins") or empty_fc) if active_layers.get("hydro") else empty_fc,
        hazards_geojson=(_aux_layers.get("hazards") or empty_fc) if active_layers.get("hazards") else empty_fc,
        isochrones_geojson=threshold_isochrones_gj,
        terrain_bounds=_aux_layers.get("terrain_bounds", [-6.2923, 34.4560, -3.7540, 35.9730]),
        height=740,
        active_layers=active_layers,
        selected_commune_code=selected_commune_code,
        embedded_mode=True,
        terrain_png_b64=_aux_layers.get("terrain_png_b64"),
    )


def render_hospital_routes_map(
    communes: list[dict[str, Any]] | None = None,
    commune_geojson: dict[str, Any] | None = None,
    facilities: list[dict[str, Any]] | None = None,
) -> None:
    """Rendu harmonisé 3 colonnes de la Carte des 146 Itinéraires v2."""
    del communes, commune_geojson, facilities

    try:
        routes_df, hospitals_df, communes_gj = load_v2_routes_consolidated()
        aux_layers = _load_auxiliary_layers()
    except Exception as exc:
        st.error(f"Erreur lors du chargement des données cartographiques : {exc}")
        return

    st.markdown(
        """
        <style>
        .st-key-hr_controls_card,
        .st-key-hr_route_detail_card {
            min-height: 740px;
        }
        .st-key-hr_map_frame [data-testid="stTabs"] > div:first-child {
            margin-bottom: 4px !important;
        }
        .st-key-hr_map_frame [data-baseweb="tab-panel"] {
            padding-top: 2px !important;
            margin-top: 0 !important;
        }
        .st-key-hr_map_frame iframe {
            display: block !important;
            margin-top: 0 !important;
        }
        @media (max-width: 900px) {
            .st-key-hr_controls_card,
            .st-key-hr_route_detail_card {
                min-height: auto !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    province_list = ["Toutes les provinces"] + sorted(routes_df["province"].unique().tolist())
    status_options = [
        "Tous les statuts (146)",
        "Urgence vitale (≤ 30 min)",
        "Délai modéré (30 à 60 min)",
        "Isolement sanitaire critique (> 60 min)",
        "Recalculés ORS v2 (50)",
        "Protégés v1 (96)",
    ]
    hosp_names = ["Tous les hôpitaux"] + sorted(hospitals_df["name"].unique().tolist())
    commune_choices = ["Toutes les communes"] + [
        f"{r['name_fr']} ({r['province']}) — {r['commune_code']}"
        for _, r in routes_df.sort_values("name_fr").iterrows()
    ]

    def _render_hospital_routes_interactive_workspace() -> None:
        # Réinitialisation rapide si demandée
        if st.session_state.pop("_hr_do_reset", False):
            st.session_state["v2_filter_province"] = "Toutes les provinces"
            st.session_state["v2_filter_status"] = "Tous les statuts (146)"
            st.session_state["v2_filter_hospital"] = "Tous les hôpitaux"
            st.session_state["v2_filter_commune"] = "Toutes les communes"
            st.session_state["v2_show_routes"] = True
            st.session_state["v2_show_polygons"] = True
            st.session_state["v2_show_hospitals"] = True
            st.session_state["v2_show_hydro"] = True
            st.session_state["v2_show_terrain"] = True
            st.session_state["v2_show_hazards"] = False
            st.session_state["v2_show_origins"] = False
            st.session_state["v2_show_isochrones"] = False

        header_placeholder = st.empty()

        # Organisation en 3 colonnes : Filtres gauche · Carte centre (~60%+) · Fiche droite
        col_left, col_center, col_right = st.columns([0.85, 2.65, 0.95], gap="medium")

        with col_left:
            with st.container(border=True, key="hr_controls_card"):
                st.markdown(title_with_icon("sliders-horizontal", "Filtres & Couches", tone="blue", size=17, tile_size=30), unsafe_allow_html=True)
                selected_province = st.selectbox("Province / Préfecture :", province_list, key="v2_filter_province")
                selected_status = st.selectbox("Délai d'accès & Statut :", status_options, key="v2_filter_status")
                selected_hospital = st.selectbox("Hôpital de destination :", hosp_names, key="v2_filter_hospital")
                selected_commune_raw = st.selectbox("Focus commune :", commune_choices, key="v2_filter_commune")
                selected_commune_code = (
                    selected_commune_raw.split("—")[-1].strip()
                    if selected_commune_raw != "Toutes les communes"
                    else None
                )

                st.markdown(
                    "<div style='font-size:11px;font-weight:700;color:#7C8B99;text-transform:uppercase;margin:10px 0 6px;'>Couches actives</div>",
                    unsafe_allow_html=True,
                )
                show_routes = st.checkbox("Itinéraires routiers", value=True, key="v2_show_routes")
                show_polygons = st.checkbox("Limites communales", value=True, key="v2_show_polygons")
                show_hospitals = st.checkbox("Hôpitaux publics", value=True, key="v2_show_hospitals")
                show_hydro = st.checkbox("Réseau hydrographique", value=True, key="v2_show_hydro")
                show_terrain = st.checkbox("Relief MNT", value=True, key="v2_show_terrain")
                show_hazards = st.checkbox("Contraintes ABHL", value=False, key="v2_show_hazards")
                show_origins = st.checkbox("Chefs-lieux communaux", value=False, key="v2_show_origins")
                show_isochrones = st.checkbox("Isochrones d'urgence", value=False, key="v2_show_isochrones")

                if st.button("Réinitialiser", key="hr_btn_reset", use_container_width=True):
                    st.session_state["_hr_do_reset"] = True
                    rerun_fragment()

        # Filtrage strict des itinéraires
        filtered_df = routes_df.copy()
        if selected_province != "Toutes les provinces":
            filtered_df = filtered_df[filtered_df["province"] == selected_province]
        if selected_status == "Urgence vitale (≤ 30 min)":
            filtered_df = filtered_df[filtered_df["temps_min"] <= 30.0]
        elif selected_status == "Délai modéré (30 à 60 min)":
            filtered_df = filtered_df[(filtered_df["temps_min"] > 30.0) & (filtered_df["temps_min"] <= 60.0)]
        elif selected_status == "Isolement sanitaire critique (> 60 min)":
            filtered_df = filtered_df[filtered_df["temps_min"] > 60.0]
        elif selected_status == "Recalculés ORS v2 (50)":
            filtered_df = filtered_df[filtered_df["is_recalculated"]]
        elif selected_status == "Protégés v1 (96)":
            filtered_df = filtered_df[~filtered_df["is_recalculated"]]
        if selected_hospital != "Tous les hôpitaux":
            filtered_df = filtered_df[filtered_df["hospital_canonical"] == selected_hospital]
        if selected_commune_code:
            filtered_df = filtered_df[filtered_df["commune_code"] == selected_commune_code]

        total_displayed = len(filtered_df)
        pop_displayed = int(filtered_df["population_2024"].sum()) if "population_2024" in filtered_df.columns else 0
        med_temps = round(float(filtered_df["temps_min"].median()), 1) if total_displayed > 0 else None
        med_dist = round(float(filtered_df["distance_km"].median()), 1) if total_displayed > 0 else None
        pop_fmt = f"{pop_displayed:,}".replace(",", " ")
        temps_hdr = f"{med_temps} min" if med_temps is not None else "—"
        dist_hdr = f"{med_dist} km" if med_dist is not None else "—"

        header_placeholder.markdown(
            f"""
            <div class="wellnest-compact-header">
                <div>
                    <div style="display:flex;align-items:center;gap:10px;">{icon_tile("route", tone="blue", size=20, tile_size=38)}<div><h2 class="wellnest-compact-title">Itinéraires vers les hôpitaux</h2>
                    <p class="wellnest-compact-sub">Accessibilité routière ORS v2 des 146 communes vers les hôpitaux publics de référence</p></div></div>
                <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
                    <span style="background:#D9F5F3;color:#1E3A52;padding:5px 11px;border-radius:999px;font-size:12px;font-weight:700;">
                        {total_displayed} / 146 communes
                    </span>
                    <span style="background:#EAEEF1;color:#1B2B3A;padding:5px 11px;border-radius:999px;font-size:12px;font-weight:700;">
                        {pop_fmt} hab.
                    </span>
                    <span style="background:#1E3A52;color:#FFFFFF;padding:5px 11px;border-radius:999px;font-size:12px;font-weight:700;">
                        Médiane : {temps_hdr} · {dist_hdr}
                    </span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        active_layers = {
            "routes": bool(show_routes),
            "communes": bool(show_polygons),
            "hospitals": bool(show_hospitals),
            "hydro": bool(show_hydro),
            "terrain": bool(show_terrain),
            "hazards": bool(show_hazards),
            "origins": bool(show_origins),
            "isochrones": bool(show_isochrones),
        }

        # COLONNE CENTRE (~55%) — Onglets « Carte interactive » et « Vue 3D » dans le cadre
        with col_center:
            with st.container(border=True, key="hr_map_frame"):
                tab_sig, tab_pydeck = st.tabs(["Carte interactive", "Vue 3D"])

                with tab_sig:
                    leaflet_html = _cached_hospital_leaflet_html(
                        selected_province=selected_province,
                        selected_status=selected_status,
                        selected_hospital=selected_hospital,
                        selected_commune_code=selected_commune_code,
                        active_layers_items=tuple(sorted(active_layers.items())),
                        _filtered_df=filtered_df,
                        _hospitals_df=hospitals_df,
                        _communes_gj=communes_gj or {},
                        _aux_layers=aux_layers,
                    )
                    components.html(leaflet_html, height=745, scrolling=False)

                with tab_pydeck:
                    layers = []
                    if show_terrain and TERRAIN_PNG.exists():
                        terrain_bounds = aux_layers.get("terrain_bounds", [-6.2923, 34.4560, -3.7540, 35.9730])
                        terrain_img = aux_layers.get("terrain_png_b64") or str(TERRAIN_PNG.resolve())
                        layers.append(
                            pdk.Layer(
                                "BitmapLayer",
                                id="terrain-hillshade-layer",
                                image=terrain_img,
                                bounds=terrain_bounds,
                                opacity=0.70,
                            )
                        )
                    if show_isochrones:
                        iso_3d_gj = _cached_threshold_isochrones(
                            tuple(sorted(str(c) for c in filtered_df["commune_code"])),
                            filtered_df,
                            communes_gj,
                        )
                        if iso_3d_gj.get("features"):
                            layers.append(
                                pdk.Layer(
                                    "GeoJsonLayer",
                                    id="isochrones-layer",
                                    data=iso_3d_gj,
                                    opacity=0.65,
                                    stroked=True,
                                    filled=True,
                                    get_fill_color="properties.fill_color",
                                    get_line_color="properties.line_color",
                                    line_width_min_pixels=1,
                                    pickable=True,
                                )
                            )
                    if show_hazards and aux_layers.get("hazards"):
                        layers.append(
                            pdk.Layer(
                                "GeoJsonLayer",
                                id="territorial-hazards-layer",
                                data=aux_layers["hazards"],
                                opacity=0.75,
                                stroked=True,
                                filled=True,
                                get_fill_color="properties.fill_color",
                                get_line_color="properties.line_color",
                                line_width_min_pixels=2,
                                pickable=True,
                            )
                        )
                    if show_hydro and aux_layers.get("hydro_rivers"):
                        layers.append(
                            pdk.Layer(
                                "GeoJsonLayer",
                                id="hydro-rivers-layer",
                                data=aux_layers["hydro_rivers"],
                                opacity=0.85,
                                stroked=True,
                                filled=False,
                                get_line_color=[14, 165, 233, 220],
                                get_line_width=3,
                                line_width_min_pixels=2,
                            )
                        )
                    if show_polygons and communes_gj:
                        active_codes = set(filtered_df["commune_code"])
                        filtered_gj_3d = {
                            "type": "FeatureCollection",
                            "features": [
                                f for f in communes_gj["features"] if f["properties"].get("commune_code") in active_codes
                            ],
                        }
                        layers.append(
                            pdk.Layer(
                                "GeoJsonLayer",
                                id="communes-polygons-layer",
                                data=filtered_gj_3d,
                                opacity=0.75,
                                stroked=True,
                                filled=True,
                                get_fill_color="properties.fill_color",
                                get_line_color="properties.line_color",
                                line_width_min_pixels=1,
                                pickable=True,
                            )
                        )
                    if show_routes and not filtered_df.empty:
                        layers.append(
                            pdk.Layer(
                                "PathLayer",
                                id="hospital-routes-layer",
                                data=filtered_df,
                                get_path="path",
                                get_color="color_rgb",
                                width_min_pixels=3 if not selected_commune_code else 5,
                                width_scale=2,
                                pickable=True,
                            )
                        )
                    if show_hospitals and not hospitals_df.empty:
                        vis_h = hospitals_df[hospitals_df["osm_id"].isin(set(filtered_df["hospital_osm_id"]))]
                        layers.append(
                            pdk.Layer(
                                "ScatterplotLayer",
                                id="hospitals-points-layer",
                                data=vis_h,
                                get_position=["lon", "lat"],
                                get_fill_color="color",
                                get_radius="radius",
                                radius_min_pixels=7,
                                radius_max_pixels=18,
                                pickable=True,
                            )
                        )
                    if show_origins and not filtered_df.empty:
                        layers.append(
                            pdk.Layer(
                                "ScatterplotLayer",
                                id="commune-origins-layer",
                                data=filtered_df,
                                get_position=["start_lon", "start_lat"],
                                get_fill_color=[30, 58, 82, 220],
                                get_radius=500,
                                radius_min_pixels=3,
                                radius_max_pixels=8,
                            )
                        )

                    center_lat, center_lon, zoom = _get_map_center_and_zoom(filtered_df, selected_commune_code)
                    deck = pdk.Deck(
                        layers=layers,
                        initial_view_state=pdk.ViewState(
                            latitude=center_lat,
                            longitude=center_lon,
                            zoom=zoom,
                            min_zoom=7.0,
                            max_zoom=14.0,
                            pitch=30 if not selected_commune_code else 40,
                            bearing=0,
                        ),
                        map_provider=None,
                        map_style=_OSM_PYDECK_STYLE_URI,
                    )
                    st.pydeck_chart(deck, use_container_width=True, height=640)
                    st.markdown(_pydeck_bottom_left_legend_html(active_layers), unsafe_allow_html=True)

        # COLONNE DROITE (~22%) — Itinéraire sélectionné
        with col_right:
            with st.container(border=True, key="hr_route_detail_card"):
                st.markdown(title_with_icon("map-pin", "Itinéraire sélectionné", tone="aqua", size=17, tile_size=30), unsafe_allow_html=True)
                if selected_commune_code and not filtered_df.empty:
                    c_row = filtered_df.iloc[0]
                    cls_lbl, cls_bg, cls_fg = _access_class_info(c_row.get("temps_min"))
                    speed = round(
                        float(c_row["distance_km"]) / max(0.01, float(c_row["temps_min"]) / 60.0),
                        1,
                    )
                    prov_src = "Recalculé ORS v2" if c_row.get("is_recalculated") else "Référence validée v1"
                    pop_val = f"{int(c_row.get('population_2024') or 0):,}".replace(",", " ")

                    st.markdown(
                        f"""
                        <div style="font-size:17px;font-weight:700;color:#1E3A52;margin-bottom:2px;">
                            {html.escape(str(c_row['name_fr']))}
                        </div>
                        <div style="font-size:12px;color:#7C8B99;margin-bottom:10px;">
                            {html.escape(str(c_row['province']))} · {html.escape(str(c_row['commune_code']))}
                        </div>
                        <span style="display:inline-block;background:{cls_bg};color:{cls_fg};padding:4px 10px;border-radius:999px;font-size:11px;font-weight:700;margin-bottom:12px;">
                            {html.escape(cls_lbl)}
                        </span>
                        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:12px;">
                            <div style="background:#F4F7F9;border:1px solid #E6EBEF;border-radius:12px;padding:10px;">
                                <div style="font-size:11px;color:#7C8B99;font-weight:600;">Durée</div>
                                <div style="font-size:19px;font-weight:800;color:#1E3A52;">{float(c_row['temps_min']):.1f} min</div>
                            </div>
                            <div style="background:#F4F7F9;border:1px solid #E6EBEF;border-radius:12px;padding:10px;">
                                <div style="font-size:11px;color:#7C8B99;font-weight:600;">Distance</div>
                                <div style="font-size:19px;font-weight:800;color:#1E3A52;">{float(c_row['distance_km']):.1f} km</div>
                            </div>
                        </div>
                        <div style="background:#D9F5F3;border-left:4px solid #8BE3E0;border-radius:10px;padding:10px 12px;margin-bottom:12px;">
                            <div style="font-size:11px;color:#1E3A52;font-weight:600;">Hôpital de destination</div>
                            <div style="display:flex;align-items:center;gap:6px;font-size:13.5px;color:#1B2B3A;font-weight:700;margin-top:2px;">
                                {lucide_svg("hospital", size=15, color="#1E3A52")} {html.escape(str(c_row['hospital_canonical']))}
                            </div>
                        </div>
                        <div style="font-size:12px;line-height:1.6;color:#1B2B3A;">
                            <div><b>Population 2024 :</b> {pop_val} hab.</div>
                            <div><b>Milieu :</b> {html.escape(str(c_row.get('milieu', '—')))}</div>
                            <div><b>Vitesse estimée :</b> ~{speed} km/h</div>
                            <div><b>Source tracé :</b> {html.escape(prov_src)}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                elif not filtered_df.empty:
                    st.markdown(
                        "<div style='background:#F8FAFC;border:1px dashed #CBD5E1;border-radius:12px;padding:14px;font-size:12px;color:#334155;line-height:1.45;margin-bottom:12px;'>"
                        "Choisissez une commune dans le panneau de gauche pour afficher son itinéraire détaillé (distance, durée, classe et hôpital)."
                        "</div>",
                        unsafe_allow_html=True,
                    )
                    worst = filtered_df.sort_values("temps_min", ascending=False).head(5)
                    st.markdown(
                        "<div style='font-size:11px;font-weight:700;color:#475569;text-transform:uppercase;margin-bottom:6px;'>Temps d'accès les plus longs (sélection)</div>",
                        unsafe_allow_html=True,
                    )
                    for _, row in worst.iterrows():
                        st.markdown(
                            f"<div style='background:#D9F5F3;border-left:3px solid #8BE3E0;border-radius:8px;padding:7px 10px;margin-bottom:6px;font-size:11.5px;'>"
                            f"<div style='font-weight:700;color:#1E3A52;'>{html.escape(str(row['name_fr']))} — {float(row['temps_min']):.1f} min</div>"
                            f"<div style='color:#64748B;'>{float(row['distance_km']):.1f} km · {html.escape(str(row['hospital_canonical']))}</div>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )

                    total_all = len(routes_df)
                    if total_all > 0:
                        le_30 = int((routes_df["temps_min"] <= 30).sum())
                        b_30_60 = int(((routes_df["temps_min"] > 30) & (routes_df["temps_min"] <= 60)).sum())
                        gt_60 = int((routes_df["temps_min"] > 60).sum())
                        tiers = [
                            ("≤ 30 min (Urgence)", le_30, "#0D9488"),
                            ("30–60 min (Modéré)", b_30_60, "#F59E0B"),
                            ("> 60 min (Critique)", gt_60, "#DC2626"),
                        ]
                        bars_html = ""
                        for label_txt, cnt, bar_col in tiers:
                            pct = (cnt / total_all) * 100.0
                            bars_html += (
                                f"<div style='margin-bottom:7px;'>"
                                f"<div style='display:flex;justify-content:space-between;font-size:11px;color:#334155;margin-bottom:3px;'>"
                                f"<span>{label_txt}</span>"
                                f"<span style='font-weight:700;color:#1E3A52;'>{cnt} ({pct:.1f}%)</span>"
                                f"</div>"
                                f"<div style='height:6px;background:#E2E8F0;border-radius:999px;overflow:hidden;'>"
                                f"<div style='width:{pct:.1f}%;height:100%;background:{bar_col};border-radius:999px;'></div>"
                                f"</div></div>"
                            )
                        st.markdown(
                            f"<div style='margin-top:12px;padding:10px 12px;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:10px;'>"
                            f"<div style='font-size:11px;font-weight:700;color:#1E3A52;text-transform:uppercase;margin-bottom:8px;'>Répartition des délais ({total_all} communes)</div>"
                            f"{bars_html}</div>",
                            unsafe_allow_html=True,
                        )
                else:
                    st.caption("Aucun itinéraire ne correspond aux filtres sélectionnés.")

    run_fragment(_render_hospital_routes_interactive_workspace)

    # Recalcul léger de filtered_df pour la table inférieure en dehors du fragment
    sel_prov = st.session_state.get("v2_filter_province", "Toutes les provinces")
    sel_stat = st.session_state.get("v2_filter_status", "Tous les statuts (146)")
    sel_hosp = st.session_state.get("v2_filter_hospital", "Tous les hôpitaux")
    sel_comm_raw = st.session_state.get("v2_filter_commune", "Toutes les communes")
    sel_comm_code = sel_comm_raw.split("—")[-1].strip() if sel_comm_raw != "Toutes les communes" else None
    filtered_df = routes_df.copy()
    if sel_prov != "Toutes les provinces":
        filtered_df = filtered_df[filtered_df["province"] == sel_prov]
    if sel_stat == "Urgence vitale (≤ 30 min)":
        filtered_df = filtered_df[filtered_df["temps_min"] <= 30.0]
    elif sel_stat == "Délai modéré (30 à 60 min)":
        filtered_df = filtered_df[(filtered_df["temps_min"] > 30.0) & (filtered_df["temps_min"] <= 60.0)]
    elif sel_stat == "Isolement sanitaire critique (> 60 min)":
        filtered_df = filtered_df[filtered_df["temps_min"] > 60.0]
    elif sel_stat == "Recalculés ORS v2 (50)":
        filtered_df = filtered_df[filtered_df["is_recalculated"]]
    elif sel_stat == "Protégés v1 (96)":
        filtered_df = filtered_df[~filtered_df["is_recalculated"]]
    if sel_hosp != "Tous les hôpitaux":
        filtered_df = filtered_df[filtered_df["hospital_canonical"] == sel_hosp]
    if sel_comm_code:
        filtered_df = filtered_df[filtered_df["commune_code"] == sel_comm_code]

    # Tableau des itinéraires stylisé (SaaS HTML/CSS) replié par défaut avec pagination et export CSV
    with st.expander("Table des itinéraires routiers et export CSV", expanded=False):
        st.markdown(
            """
            <style>
            .hr-routes-table-wrap {
                width: 100%;
                max-height: 440px;
                overflow: auto;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                background: #FFFFFF;
                box-shadow: 0 1px 4px rgba(15, 23, 42, 0.05);
            }
            .hr-routes-table {
                width: 100%;
                border-collapse: separate;
                border-spacing: 0;
                font-size: 12.5px;
                color: #1E293B;
            }
            .hr-routes-table thead th {
                background: #0D5C75;
                color: #FFFFFF;
                font-weight: 700;
                text-align: left;
                padding: 10px 12px;
                border: 0;
                white-space: nowrap;
                position: sticky;
                top: 0;
                z-index: 2;
            }
            .hr-routes-table thead th:first-child {
                border-top-left-radius: 8px;
            }
            .hr-routes-table thead th:last-child {
                border-top-right-radius: 8px;
            }
            .hr-routes-table tbody td {
                padding: 9px 12px;
                border-bottom: 1px solid #E2E8F0;
                vertical-align: middle;
            }
            .hr-routes-table tbody tr:nth-child(odd) {
                background: #FFFFFF;
            }
            .hr-routes-table tbody tr:nth-child(even) {
                background: #F8FAFC;
            }
            .hr-routes-table tbody tr:hover {
                background: #F0FDFA;
            }
            .hr-pill {
                display: inline-flex;
                align-items: center;
                padding: 3px 9px;
                border-radius: 999px;
                font-size: 11px;
                font-weight: 700;
                white-space: nowrap;
            }
            .hr-num {
                text-align: right;
                font-variant-numeric: tabular-nums;
                white-space: nowrap;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        if filtered_df.empty:
            st.info("Aucun itinéraire ne correspond aux filtres sélectionnés.")
        else:
            sorted_table_df = filtered_df.sort_values(
                by=["temps_min", "name_fr"], ascending=[True, True]
            ).reset_index(drop=True)
            total_rows = len(sorted_table_df)
            page_size = 25
            total_pages = max(1, (total_rows + page_size - 1) // page_size)
            cur_page = int(st.session_state.get("hr_routes_table_page", 1))
            if cur_page < 1 or cur_page > total_pages:
                cur_page = 1
                st.session_state["hr_routes_table_page"] = 1

            p_info, p_prev, p_next = st.columns([3.0, 0.9, 0.9], vertical_alignment="center")
            start_idx = (cur_page - 1) * page_size
            end_idx = min(start_idx + page_size, total_rows)
            with p_info:
                st.markdown(
                    f"<div style='font-size:12.5px;color:#334155;font-weight:600;'>"
                    f"Itinéraires <span style='color:#0D5C75;font-weight:800;'>{start_idx + 1}–{end_idx}</span> "
                    f"sur <span style='color:#0D5C75;font-weight:800;'>{total_rows}</span> · "
                    f"Page {cur_page} / {total_pages}</div>",
                    unsafe_allow_html=True,
                )
            with p_prev:
                if st.button(
                    "◀ Page préc.",
                    key="hr_table_prev",
                    disabled=(cur_page <= 1),
                    width="stretch",
                ):
                    st.session_state["hr_routes_table_page"] = cur_page - 1
                    st.rerun()
            with p_next:
                if st.button(
                    "Page suiv. ▶",
                    key="hr_table_next",
                    disabled=(cur_page >= total_pages),
                    width="stretch",
                ):
                    st.session_state["hr_routes_table_page"] = cur_page + 1
                    st.rerun()

            page_df = sorted_table_df.iloc[start_idx:end_idx]
            milieu_styles = {
                "Urbain": ("#E0F2FE", "#0369A1"),
                "Mixte": ("#D1FAE5", "#065F46"),
                "Rural": ("#FEF3C7", "#B45309"),
            }
            rows_html: list[str] = []
            for _, row in page_df.iterrows():
                code_hcp = html.escape(str(row.get("commune_code") or "—"))
                commune_name = html.escape(str(row.get("name_fr") or "—"))
                province_name = html.escape(str(row.get("province") or "—"))
                milieu_val = str(row.get("milieu") or "—")
                m_bg, m_fg = milieu_styles.get(milieu_val, ("#F1F5F9", "#475569"))
                pop_val = row.get("population_2024")
                pop_str = f"{int(pop_val):,}".replace(",", " ") if pd.notna(pop_val) else "—"
                hosp_name = html.escape(str(row.get("hospital_canonical") or row.get("hospital_name") or "—"))
                dist_val = row.get("distance_km")
                dist_str = f"{float(dist_val):.1f}" if pd.notna(dist_val) else "—"
                temps_val = row.get("temps_min")
                temps_str = f"{float(temps_val):.1f}" if pd.notna(temps_val) else "—"
                if pd.isna(temps_val):
                    tier_label, t_bg, t_fg = ("Indisponible", "#F1F5F9", "#64748B")
                elif float(temps_val) <= 30.0:
                    tier_label, t_bg, t_fg = ("≤ 30 min", "#D1FAE5", "#065F46")
                elif float(temps_val) <= 60.0:
                    tier_label, t_bg, t_fg = ("30 – 60 min", "#FEF3C7", "#B45309")
                else:
                    tier_label, t_bg, t_fg = ("> 60 min", "#FEE2E2", "#B91C1C")

                rows_html.append(
                    "<tr>"
                    f"<td style='font-family:monospace;font-size:11.5px;color:#475569;white-space:nowrap;'>{code_hcp}</td>"
                    f"<td style='font-weight:700;color:#0F172A;'>{commune_name}</td>"
                    f"<td style='white-space:nowrap;'>{province_name}</td>"
                    f"<td><span class='hr-pill' style='background:{m_bg};color:{m_fg};'>{html.escape(milieu_val)}</span></td>"
                    f"<td class='hr-num'>{pop_str}</td>"
                    f"<td>{hosp_name}</td>"
                    f"<td class='hr-num'>{dist_str}</td>"
                    f"<td class='hr-num' style='font-weight:700;color:#0D5C75;'>{temps_str}</td>"
                    f"<td><span class='hr-pill' style='background:{t_bg};color:{t_fg};'>{html.escape(tier_label)}</span></td>"
                    "</tr>"
                )

            table_html = (
                "<div class='hr-routes-table-wrap'>"
                "<table class='hr-routes-table'>"
                "<thead><tr>"
                "<th>Code HCP</th>"
                "<th>Commune</th>"
                "<th>Province</th>"
                "<th>Milieu</th>"
                "<th style='text-align:right;'>Population 2024</th>"
                "<th>Hôpital destination</th>"
                "<th style='text-align:right;'>Distance (km)</th>"
                "<th style='text-align:right;'>Durée (min)</th>"
                "<th>Classe d'accès</th>"
                "</tr></thead>"
                f"<tbody>{''.join(rows_html)}</tbody>"
                "</table></div>"
            )
            st.markdown(table_html, unsafe_allow_html=True)

        dcol1, dcol2 = st.columns([1.2, 2.0], vertical_alignment="center")
        with dcol1:
            csv_data = filtered_df.to_csv(index=False, encoding="utf-8").encode("utf-8")
            st.download_button(
                "Exporter la sélection (CSV)",
                icon=":material/download:",
                data=csv_data,
                file_name="itineraires_hospitaliers_tta.csv",
                mime="text/csv",
                key="download_filtered_csv",
                use_container_width=True,
            )
        with dcol2:
            st.caption("Sources consolidées : MNT Copernicus DEM, HydroRIVERS, HCP 2024, MSPS & ORS.")
