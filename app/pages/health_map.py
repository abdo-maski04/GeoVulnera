"""Carte Sanitaire et Démographique — Référentiel Sanitaire Consolidé (RSC-TTA).

Architecture SIG Wellnest en 3 colonnes alignées :
- Colonne gauche : Contrôles, province, commune, thématique, fond cartographique et couches
- Colonne centre : Carte interactive Folium dominante avec légende dynamique intégrée
- Colonne droite : Fiche Territoriale Sanitaire & Démographique de la commune sélectionnée
"""

from __future__ import annotations

import html
from typing import Any

import folium
import streamlit as st
from branca.element import MacroElement
from folium.plugins import Fullscreen, MarkerCluster
from jinja2 import Template

try:
    from components.icons import lucide_svg, title_with_icon
    from components.perf import rerun_app, rerun_fragment, run_fragment
    from map_utils import geojson_bounds, get_facility_div_icon, render_map
except ImportError:
    from app.components.icons import lucide_svg, title_with_icon
    from app.components.perf import rerun_app, rerun_fragment, run_fragment
    from app.map_utils import geojson_bounds, get_facility_div_icon, render_map

try:
    from wellnest_theme import WELLNEST_FONT_STACK, WELLNEST_PALETTE
except ImportError:
    from app.wellnest_theme import WELLNEST_FONT_STACK, WELLNEST_PALETTE

_COMMUNE_SHAPES_CACHE: list[tuple[str, Any]] | None = None


def _get_commune_prepared_shapes(geojson: dict) -> list[tuple[str, Any]]:
    """Index spatial en mémoire des 146 polygones communaux."""
    global _COMMUNE_SHAPES_CACHE
    if _COMMUNE_SHAPES_CACHE is None:
        from shapely.geometry import shape
        from shapely.prepared import prep

        shapes = []
        for feat in geojson.get("features", []):
            code = str(feat.get("properties", {}).get("commune_code", "")).strip()
            geom = feat.get("geometry")
            if code and geom:
                try:
                    shapes.append((code, prep(shape(geom))))
                except Exception:
                    continue
        _COMMUNE_SHAPES_CACHE = shapes
    return _COMMUNE_SHAPES_CACHE


def find_commune_at_lat_lon(lat: float, lon: float, geojson: dict) -> str | None:
    """Localise le commune_code contenant les coordonnées (lat, lon), ou None si hors polygone."""
    from shapely.geometry import Point

    pt = Point(lon, lat)
    for code, prep_shape in _get_commune_prepared_shapes(geojson):
        if prep_shape.contains(pt):
            return code
    return None


BASEMAP_TILES = {
    "OpenStreetMap": {
        "tiles": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attr": "&copy; OpenStreetMap contributors",
        "subdomains": "abc",
        "max_zoom": 19,
    },
    "CARTO Positron (Clair)": {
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
    "Relief": {
        "tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        "attr": "&copy; OpenTopoMap",
        "subdomains": "abc",
        "max_zoom": 19,
    },
}

THEMATIC_CHOICES = [
    "Milieu territorial",
    "Population",
    "Densité",
    "Équipements publics",
]


def _get_commune_choropleth_color(row: dict | None, thematic: str) -> str:
    """Détermine la couleur exacte d'une commune selon la thématique active."""
    if not row:
        return "#CBD5E1"

    if thematic == "Milieu territorial":
        milieu = str(row.get("milieu", "Rural")).strip().capitalize()
        if milieu == "Urbain":
            return "#0D5C75"
        if milieu == "Mixte":
            return "#10B981"
        return "#F59E0B"

    if thematic == "Population":
        val = row.get("population_2024", 0) or 0
        if val >= 150000:
            return "#1E3A52"
        if val >= 50000:
            return "#2D5B7E"
        if val >= 25000:
            return "#43A8A4"
        if val >= 10000:
            return "#8BE3E0"
        return "#D9F5F3"

    if thematic == "Densité":
        val = row.get("densite_hab_km2", 0.0) or 0.0
        if val >= 1000.0:
            return "#1E3A52"
        if val >= 250.0:
            return "#31638B"
        if val >= 100.0:
            return "#43A8A4"
        if val >= 50.0:
            return "#8BE3E0"
        return "#D9F5F3"

    if thematic == "Équipements publics":
        val = (row.get("pub_primary_total", 0) or 0) + (row.get("pub_hospitals", 0) or 0)
        if val >= 5:
            return "#1E3A52"
        if val >= 3:
            return "#27966F"
        if val >= 2:
            return "#43A8A4"
        if val >= 1:
            return "#8BE3E0"
        return "#FEE2E2"

    return "#CBD5E1"


def build_health_map_legend_html(
    thematic: str,
    *,
    show_hosp: bool,
    show_essp: bool,
    show_pharm: bool,
    show_clinics: bool,
) -> str:
    """Construit la légende Folium dynamique adaptée à la thématique et aux couches actives."""
    thematic_items: dict[str, list[tuple[str, str]]] = {
        "Milieu territorial": [
            ("#0D5C75", "Urbain"),
            ("#10B981", "Mixte"),
            ("#F59E0B", "Rural"),
        ],
        "Population": [
            ("#D9F5F3", "< 10k hab."),
            ("#8BE3E0", "10–25k"),
            ("#43A8A4", "25–50k"),
            ("#2D5B7E", "50–150k"),
            ("#1E3A52", "≥ 150k"),
        ],
        "Densité": [
            ("#D9F5F3", "< 50/km²"),
            ("#8BE3E0", "50–100"),
            ("#43A8A4", "100–250"),
            ("#31638B", "250–1 000"),
            ("#1E3A52", "≥ 1 000"),
        ],
        "Équipements publics": [
            ("#FEE2E2", "0 structure"),
            ("#8BE3E0", "1"),
            ("#43A8A4", "2"),
            ("#27966F", "3–4"),
            ("#1E3A52", "≥ 5"),
        ],
    }
    swatches = thematic_items.get(thematic, thematic_items["Milieu territorial"])
    thematic_html = "".join(
        f"<div style='display:flex;align-items:center;gap:6px;'>"
        f"<span style='width:11px;height:11px;border-radius:3px;background:{col};border:1px solid #CBD5E1;display:inline-block;'></span>"
        f"<span>{html.escape(lbl)}</span></div>"
        for col, lbl in swatches
    )

    equip_entries: list[tuple[str, str]] = []
    if show_hosp:
        equip_entries.append(("#CE5252", "Hôpitaux publics"))
    if show_essp:
        equip_entries.append(("#2563EB", "Soins primaires ESSP"))
    if show_pharm:
        equip_entries.append(("#27966F", "Pharmacies validées"))
    if show_clinics:
        equip_entries.append(("#43A8A4", "Cliniques & spécialisés"))

    equip_block = ""
    if equip_entries:
        equip_items = "".join(
            f"<div style='display:flex;align-items:center;gap:6px;'>"
            f"<span style='width:9px;height:9px;border-radius:50%;background:{col};display:inline-block;'></span>"
            f"<span>{html.escape(lbl)}</span></div>"
            for col, lbl in equip_entries
        )
        equip_block = (
            "<div style='border-top:1px solid #E2E8F0;margin-top:8px;padding-top:7px;'>"
            "<div style='font-size:10px;font-weight:700;color:#7C8B99;text-transform:uppercase;margin-bottom:5px;'>Couches actives</div>"
            f"<div style='display:flex;flex-wrap:wrap;gap:5px 10px;font-size:11px;color:#1B2B3A;'>{equip_items}</div>"
            "</div>"
        )

    return (
        "<div style='background:#F8FAFC;border:1px solid #E2E8F0;"
        "border-radius:10px;padding:10px 12px;margin:10px 0 10px;width:100%;box-sizing:border-box;"
        f"font-family:{WELLNEST_FONT_STACK};'>"
        f"<div style='font-size:11px;font-weight:700;color:#1E3A52;margin-bottom:6px;'>Légende · {html.escape(thematic)}</div>"
        f"<div style='display:flex;flex-wrap:wrap;gap:5px 10px;font-size:11px;color:#1B2B3A;'>{thematic_html}</div>"
        f"{equip_block}</div>"
    )


def _attach_folium_legend(fmap: folium.Map, legend_html: str) -> None:
    macro = MacroElement()
    macro._template = Template(
        f"""
        {{% macro html(this, kwargs) %}}
        <div style="position:fixed;bottom:14px;left:14px;z-index:999;">
            {legend_html}
        </div>
        {{% endmacro %}}
        """
    )
    fmap.get_root().add_child(macro)


def render_health_map(
    communes: list[dict],
    commune_geojson: dict,
    facilities: list[dict],
) -> None:
    """Rendu de la Carte Sanitaire & Démographique en 3 colonnes alignées."""
    st.session_state.setdefault("health_map_selected_commune_code", None)
    st.session_state.setdefault("hm_province_select", "Toutes les provinces")
    st.session_state.setdefault("hm_commune_select", "Aucune commune sélectionnée")
    st.session_state.setdefault("hm_thematic_select", "Milieu territorial")
    st.session_state.setdefault("hm_basemap_select", "OpenStreetMap")
    if st.session_state["hm_basemap_select"] not in BASEMAP_TILES:
        st.session_state["hm_basemap_select"] = "OpenStreetMap"
    st.session_state.setdefault("hm_show_hosp", True)
    st.session_state.setdefault("hm_show_essp", False)
    st.session_state.setdefault("hm_show_pharm", True)
    st.session_state.setdefault("hm_show_clinics", True)

    st.markdown(
        """
        <style>
        .st-key-hm_controls_card,
        .st-key-hm_fiche_card {
            min-height: 740px;
        }
        .hm-panel-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            margin-bottom: 10px;
            padding-bottom: 8px;
            border-bottom: 1px solid #E6EBEF;
        }
        .hm-panel-title {
            font-size: 15px;
            font-weight: 700;
            color: #1B2B3A;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .hm-section-label {
            font-size: 11px;
            font-weight: 700;
            color: #7C8B99;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            margin: 10px 0 6px;
        }
        @media (max-width: 900px) {
            .st-key-hm_controls_card,
            .st-key-hm_fiche_card {
                min-height: auto !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    def _render_health_map_workspace() -> None:
        active_code: str | None = st.session_state["health_map_selected_commune_code"]
        provinces_list = sorted({str(c.get("province")) for c in communes if c.get("province")})
        province_options = ["Toutes les provinces"] + provinces_list

        col_controls, col_map, col_fiche = st.columns([0.85, 2.65, 0.95], gap="medium")

        # COLONNE GAUCHE — Contrôles, filtres et couches SIG
        with col_controls:
            with st.container(border=True, key="hm_controls_card"):
                st.markdown(title_with_icon("sliders-horizontal", "Contrôles & Couches SIG", tone="blue", size=18, tile_size=32), unsafe_allow_html=True)

                selected_province = st.selectbox(
                    "Province :",
                    province_options,
                    index=province_options.index(st.session_state["hm_province_select"])
                    if st.session_state["hm_province_select"] in province_options
                    else 0,
                    key="hm_province_select",
                )

                if selected_province != "Toutes les provinces":
                    filtered_communes_prov = [
                        c for c in communes if str(c.get("province")) == selected_province
                    ]
                else:
                    filtered_communes_prov = communes

                commune_name_to_code = {
                    str(c.get("name_fr", "")): str(c.get("commune_code", ""))
                    for c in filtered_communes_prov
                    if c.get("name_fr")
                }
                commune_names_sorted = ["Aucune commune sélectionnée"] + sorted(commune_name_to_code.keys())

                active_commune_name = "Aucune commune sélectionnée"
                if active_code:
                    match_comm = next(
                        (c for c in communes if str(c.get("commune_code")) == active_code),
                        None,
                    )
                    if match_comm and match_comm.get("name_fr") in commune_name_to_code:
                        active_commune_name = str(match_comm.get("name_fr"))

                selected_commune_name = st.selectbox(
                    "Commune :",
                    commune_names_sorted,
                    index=commune_names_sorted.index(active_commune_name)
                    if active_commune_name in commune_names_sorted
                    else 0,
                    key="hm_commune_select",
                )
                if selected_commune_name != active_commune_name:
                    st.session_state["health_map_selected_commune_code"] = (
                        None
                        if selected_commune_name == "Aucune commune sélectionnée"
                        else commune_name_to_code.get(selected_commune_name)
                    )
                    rerun_fragment()

                selected_thematic = st.selectbox(
                    "Thématique :",
                    THEMATIC_CHOICES,
                    index=THEMATIC_CHOICES.index(st.session_state["hm_thematic_select"])
                    if st.session_state["hm_thematic_select"] in THEMATIC_CHOICES
                    else 0,
                    key="hm_thematic_select",
                )

                basemap_names = list(BASEMAP_TILES.keys())
                selected_basemap = st.selectbox(
                    "Fond cartographique :",
                    basemap_names,
                    index=basemap_names.index(st.session_state["hm_basemap_select"])
                    if st.session_state["hm_basemap_select"] in basemap_names
                    else 0,
                    key="hm_basemap_select",
                )

                st.markdown("<div class='hm-section-label'>Couches d'équipements</div>", unsafe_allow_html=True)
                show_hosp = st.checkbox("Hôpitaux publics (16)", key="hm_show_hosp")
                show_essp = st.checkbox("Soins primaires ESSP", key="hm_show_essp")
                show_pharm = st.checkbox("Pharmacies validées", key="hm_show_pharm")
                show_clinics = st.checkbox("Cliniques & spécialisés", key="hm_show_clinics")

                legend_html = build_health_map_legend_html(
                    selected_thematic,
                    show_hosp=show_hosp,
                    show_essp=show_essp,
                    show_pharm=show_pharm,
                    show_clinics=show_clinics,
                )
                st.markdown(legend_html, unsafe_allow_html=True)

                if st.button("Réinitialiser les filtres", key="hm_btn_reset", use_container_width=True):
                    st.session_state["health_map_selected_commune_code"] = None
                    st.session_state["hm_province_select"] = "Toutes les provinces"
                    st.session_state["hm_commune_select"] = "Aucune commune sélectionnée"
                    st.session_state["hm_thematic_select"] = "Milieu territorial"
                    st.session_state["hm_basemap_select"] = "OpenStreetMap"
                    st.session_state["hm_show_hosp"] = True
                    st.session_state["hm_show_essp"] = False
                    st.session_state["hm_show_pharm"] = True
                    st.session_state["hm_show_clinics"] = True
                    rerun_fragment()

        # COLONNE CENTRE — Carte interactive dominante + légende Folium intégrée
        with col_map:
            if active_code:
                target_comm = next((c for c in communes if str(c.get("commune_code")) == active_code), None)
                if target_comm and target_comm.get("centroid_lat") and target_comm.get("centroid_lon"):
                    map_center = [target_comm["centroid_lat"], target_comm["centroid_lon"]]
                    map_zoom = 11
                else:
                    map_center, map_zoom = [35.25, -5.35], 8.5
            elif selected_province != "Toutes les provinces":
                prov_communes = [c for c in communes if str(c.get("province")) == selected_province]
                lats = [c["centroid_lat"] for c in prov_communes if c.get("centroid_lat")]
                lons = [c["centroid_lon"] for c in prov_communes if c.get("centroid_lon")]
                if lats and lons:
                    map_center = [sum(lats) / len(lats), sum(lons) / len(lons)]
                    map_zoom = 9.5
                else:
                    map_center, map_zoom = [35.25, -5.35], 8.5
            else:
                map_center, map_zoom = [35.25, -5.35], 8.5

            fmap = folium.Map(
                location=map_center,
                zoom_start=map_zoom,
                tiles=None,
                control_scale=True,
            )
            tile_cfg = BASEMAP_TILES.get(selected_basemap, BASEMAP_TILES["OpenStreetMap"])
            folium.TileLayer(
                tiles=tile_cfg["tiles"],
                name=selected_basemap,
                attr=tile_cfg["attr"],
                subdomains=tile_cfg.get("subdomains", "abcd"),
                max_zoom=tile_cfg.get("max_zoom", 19),
                control=False,
            ).add_to(fmap)
            Fullscreen(position="topleft", title="Plein Écran SIG", title_cancel="Quitter").add_to(fmap)

            commune_data_by_code = {str(c["commune_code"]): c for c in communes}
            prov_codes = (
                {str(c["commune_code"]) for c in filtered_communes_prov}
                if selected_province != "Toutes les provinces"
                else set(commune_data_by_code.keys())
            )

            def style_fn(feature: dict[str, Any]) -> dict[str, Any]:
                code = str(feature.get("properties", {}).get("commune_code", "")).strip()
                is_active = active_code is not None and code == active_code
                in_prov = code in prov_codes
                row = commune_data_by_code.get(code)
                fill_col = _get_commune_choropleth_color(row, selected_thematic) if in_prov else "#E6EBEF"
                return {
                    "fillColor": fill_col,
                    "fillOpacity": 0.92 if is_active else (0.78 if in_prov else 0.25),
                    "color": WELLNEST_PALETTE["navy"] if is_active else "#FFFFFF",
                    "weight": 3.4 if is_active else 1.0,
                    "lineJoin": "round",
                    "lineCap": "round",
                    "opacity": 1.0,
                }

            folium.GeoJson(
                commune_geojson,
                name="Communes TTA",
                smooth_factor=0,
                style_function=style_fn,
                tooltip=folium.GeoJsonTooltip(
                    fields=["name_fr", "commune_code", "province", "population_2024"],
                    aliases=["Commune :", "Code :", "Province :", "Population 2024 :"],
                    localize=True,
                    sticky=True,
                ),
            ).add_to(fmap)

            valid_facilities = [
                f
                for f in facilities
                if f.get("has_gps") is True
                and f.get("validation_status") not in ("OUTSIDE_REGION_TERRITORY", "RECONCILED_PUBLIC_DUPLICATE")
            ]
            if selected_province != "Toutes les provinces":
                valid_facilities = [f for f in valid_facilities if str(f.get("commune_code")) in prov_codes]

            if show_hosp:
                hosp_layer = folium.FeatureGroup(name="Hôpitaux Publics (16)")
                hosp_pts = [
                    f
                    for f in valid_facilities
                    if f.get("facility_tier") == "PUBLIC_CORE"
                    and f.get("validation_status") == "OFFICIAL_MINISTRY"
                    and f.get("lat")
                    and f.get("lon")
                ]
                for p in hosp_pts:
                    folium.Marker(
                        location=[p["lat"], p["lon"]],
                        icon=get_facility_div_icon("pub_hospital", size=28),
                        tooltip=f"<strong>{html.escape(p.get('name', 'Hôpital Public'))}</strong><br/>{html.escape(p.get('commune_name_official', ''))} ({html.escape(p.get('province', ''))})",
                    ).add_to(hosp_layer)
                hosp_layer.add_to(fmap)

            def _add_cluster_geojson(
                layer_name: str,
                pts: list[dict[str, Any]],
                default_label: str,
                fill_col: str,
                cluster_radius: int,
            ) -> None:
                if not pts:
                    return
                cluster = MarkerCluster(
                    name=layer_name,
                    options={"maxClusterRadius": cluster_radius, "disableClusteringAtZoom": 13},
                )
                features = [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [float(p["lon"]), float(p["lat"])]},
                        "properties": {
                            "name": str(p.get("name") or default_label),
                            "commune": str(p.get("commune_name_official") or ""),
                        },
                    }
                    for p in pts
                ]
                folium.GeoJson(
                    {"type": "FeatureCollection", "features": features},
                    name=layer_name,
                    marker=folium.CircleMarker(
                        radius=5.0,
                        color="#FFFFFF",
                        weight=1.4,
                        fill=True,
                        fill_color=fill_col,
                        fill_opacity=0.9,
                    ),
                    tooltip=folium.GeoJsonTooltip(
                        fields=["name", "commune"],
                        aliases=["Structure :", "Commune :"],
                        sticky=True,
                    ),
                ).add_to(cluster)
                cluster.add_to(fmap)

            if show_essp:
                essp_pts = [
                    f
                    for f in valid_facilities
                    if f.get("facility_tier") == "PUBLIC_CORE"
                    and f.get("category_code") in ("CSU-1", "CSU-2", "CSR-1", "CSR-2", "DR")
                    and f.get("lat")
                    and f.get("lon")
                ]
                _add_cluster_geojson("Soins Primaires ESSP", essp_pts, "Centre de Santé", "#2563EB", 30)

            if show_pharm:
                pharm_pts = [
                    f
                    for f in valid_facilities
                    if f.get("facility_tier") == "PRIVATE_VALID"
                    and f.get("category_code") == "PHARMACY"
                    and f.get("lat")
                    and f.get("lon")
                ]
                _add_cluster_geojson("Pharmacies Validées", pharm_pts, "Pharmacie", "#27966F", 35)

            if show_clinics:
                clinics_pts = [
                    f
                    for f in valid_facilities
                    if f.get("facility_tier") == "PRIVATE_VALID"
                    and f.get("category_code") in ("CLINIC", "DOCTOR", "LABORATORY", "HOSP_OSM_OTHER")
                    and f.get("lat")
                    and f.get("lon")
                ]
                _add_cluster_geojson("Cliniques & Spécialisés", clinics_pts, "Clinique/Cabinet", "#43A8A4", 30)

            scope_features = [
                feat for feat in commune_geojson.get("features", [])
                if (
                    active_code is not None
                    and str((feat.get("properties") or {}).get("commune_code", "")).strip() == active_code
                )
                or (
                    active_code is None
                    and str((feat.get("properties") or {}).get("commune_code", "")).strip() in prov_codes
                )
            ]
            bounds = geojson_bounds({"type": "FeatureCollection", "features": scope_features or commune_geojson.get("features", [])})
            if bounds:
                fmap.fit_bounds(bounds, padding=(10, 10))

            map_output = render_map(
                fmap,
                height=740,
                key="health_map_interactive_canvas",
                returned_objects=["last_active_drawing", "last_clicked"],
            )

            if map_output:
                last_clicked = map_output.get("last_clicked")
                last_drawing = map_output.get("last_active_drawing")
                click_signature = None
                if isinstance(last_clicked, dict) and last_clicked.get("lat") is not None:
                    click_signature = f"{last_clicked.get('lat'):.6f}_{last_clicked.get('lng'):.6f}"
                elif isinstance(last_drawing, dict):
                    click_signature = str(last_drawing.get("properties", {}).get("commune_code", ""))

                if click_signature and click_signature != st.session_state.get("_health_map_last_click_sig"):
                    st.session_state["_health_map_last_click_sig"] = click_signature
                    clicked_code = None
                    if isinstance(last_drawing, dict):
                        props = last_drawing.get("properties") or {}
                        if props.get("commune_code"):
                            clicked_code = str(props["commune_code"]).strip()
                    if not clicked_code and isinstance(last_clicked, dict):
                        c_lat, c_lng = last_clicked.get("lat"), last_clicked.get("lng")
                        if c_lat is not None and c_lng is not None:
                            clicked_code = find_commune_at_lat_lon(c_lat, c_lng, commune_geojson)
                    if clicked_code and clicked_code != active_code:
                        st.session_state["health_map_selected_commune_code"] = clicked_code
                        rerun_fragment()

        # COLONNE DROITE — Fiche Territoriale Sanitaire
        with col_fiche:
            with st.container(border=True, key="hm_fiche_card"):
                st.markdown(title_with_icon("heart-pulse", "Fiche Territoriale Sanitaire", badge="RSC-TTA", tone="aqua", size=18, tile_size=32), unsafe_allow_html=True)

                selected_row = (
                    next((c for c in communes if str(c.get("commune_code")) == active_code), None)
                    if active_code
                    else None
                )

                if selected_row:
                    c_name = selected_row.get("name_fr", "Commune")
                    c_code = selected_row.get("commune_code", "")
                    c_prov = selected_row.get("province", "")
                    c_milieu = str(selected_row.get("milieu", "Rural")).strip().capitalize()
                    c_pop = selected_row.get("population_2024", 0) or 0
                    c_hosp = selected_row.get("pub_hospitals", 0) or 0
                    c_primary = selected_row.get("pub_primary_total", 0) or 0
                    c_csu = selected_row.get("pub_csu", 0) or 0
                    c_csr = selected_row.get("pub_csr", 0) or 0
                    c_dr = selected_row.get("pub_dr", 0) or 0
                    c_pharm = selected_row.get("osm_pharmacies_mapped", 0) or 0
                    c_clin = selected_row.get("osm_clinics_mapped", 0) or 0
                    c_ratio_prim = selected_row.get("primary_care_per_10k", 0.0) or 0.0
                    c_ratio_pharm = selected_row.get("pharmacy_per_10k", 0.0) or 0.0

                    milieu_badge = (
                        ("#1E3A52", "#FFFFFF")
                        if c_milieu == "Urbain"
                        else ("#D9F5F3", "#1E3A52")
                        if c_milieu == "Mixte"
                        else ("#EAEEF1", "#1B2B3A")
                    )

                    pct_hosp = min(100, int((c_hosp / 3.0) * 100)) if c_hosp > 0 else 0
                    pct_prim = min(100, int((c_primary / 6.0) * 100)) if c_primary > 0 else 0
                    pct_pharm = min(100, int((c_pharm / 20.0) * 100)) if c_pharm > 0 else 0
                    pct_clin = min(100, int((c_clin / 5.0) * 100)) if c_clin > 0 else 0

                    st.markdown(
                        f"""
                        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                            <div style="font-size:17px;font-weight:700;color:#1B2B3A;">{html.escape(c_name)}</div>
                            <span style="background:{milieu_badge[0]};color:{milieu_badge[1]};font-size:11px;font-weight:700;padding:3px 10px;border-radius:999px;">
                                {html.escape(c_milieu)}
                            </span>
                        </div>
                        <div style="font-size:12px;color:#7C8B99;margin-bottom:12px;">
                            <strong>Province :</strong> {html.escape(c_prov)} &nbsp;·&nbsp; <strong>Pop. 2024 :</strong> {c_pop:,} hab.
                        </div>

                        <div class="hm-section-label" style="color:#1E3A52;">1. Équipements publics officiels</div>
                        <div style="margin-bottom:8px;">
                            <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
                                <span style="color:#7C8B99;">Hôpitaux publics :</span>
                                <strong style="color:#CE5252;">{c_hosp}</strong>
                            </div>
                            <div style="background:#EAEEF1;border-radius:6px;height:7px;overflow:hidden;">
                                <div style="background:#CE5252;width:{pct_hosp}%;height:100%;"></div>
                            </div>
                        </div>
                        <div style="margin-bottom:10px;">
                            <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
                                <span style="color:#7C8B99;">CSU / CSR / DR :</span>
                                <strong style="color:#1E3A52;">{c_primary}</strong>
                            </div>
                            <div style="background:#EAEEF1;border-radius:6px;height:7px;overflow:hidden;">
                                <div style="background:#1E3A52;width:{pct_prim}%;height:100%;"></div>
                            </div>
                            <div style="font-size:10.5px;color:#7C8B99;margin-top:3px;">
                                CSU : {c_csu} · CSR : {c_csr} · DR : {c_dr}
                            </div>
                        </div>

                        <div class="hm-section-label" style="color:#1E3A52;">2. Pharmacies & cliniques privées (OSM)</div>
                        <div style="margin-bottom:8px;">
                            <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
                                <span style="color:#7C8B99;">Pharmacies :</span>
                                <strong style="color:#27966F;">{c_pharm}</strong>
                            </div>
                            <div style="background:#EAEEF1;border-radius:6px;height:7px;overflow:hidden;">
                                <div style="background:#27966F;width:{pct_pharm}%;height:100%;"></div>
                            </div>
                        </div>
                        <div style="margin-bottom:10px;">
                            <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px;">
                                <span style="color:#7C8B99;">Cliniques & cabinets :</span>
                                <strong style="color:#1E3A52;">{c_clin}</strong>
                            </div>
                            <div style="background:#EAEEF1;border-radius:6px;height:7px;overflow:hidden;">
                                <div style="background:#8BE3E0;width:{pct_clin}%;height:100%;"></div>
                            </div>
                        </div>

                        <div style="background:#F4F7F9;border:1px solid #E6EBEF;border-radius:12px;padding:10px 12px;margin-top:10px;">
                            <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px;">
                                <span style="color:#7C8B99;">Soins primaires / 10k hab. :</span>
                                <strong style="color:{'#CE5252' if c_ratio_prim < 1.0 else '#1E3A52'};">{c_ratio_prim:.2f}</strong>
                            </div>
                            <div style="display:flex;justify-content:space-between;font-size:11.5px;">
                                <span style="color:#7C8B99;">Pharmacies / 10k hab. :</span>
                                <strong style="color:#27966F;">{c_ratio_pharm:.2f}</strong>
                            </div>
                        </div>
                        """.replace(",", " "),
                        unsafe_allow_html=True,
                    )

                    if st.button("Ouvrir le profil complet →", key="hm_cta_details", type="primary", use_container_width=True):
                        st.session_state["details_commune"] = f"{c_name} · {c_prov} · {c_code}"
                        st.session_state["pending_navigation_page"] = "Commune Details"
                        rerun_app()
                else:
                    reg_hosp = sum(
                        1
                        for f in facilities
                        if f.get("facility_tier") == "PUBLIC_CORE"
                        and f.get("validation_status") == "OFFICIAL_MINISTRY"
                    ) or sum(c.get("pub_hospitals", 0) or 0 for c in communes)
                    reg_essp = sum(
                        1
                        for f in facilities
                        if f.get("facility_tier") == "PUBLIC_CORE"
                        and f.get("category_code") in ("CSU-1", "CSU-2", "CSR-1", "CSR-2", "DR")
                    ) or sum(c.get("pub_primary_total", 0) or 0 for c in communes)
                    reg_pharm = sum(
                        1
                        for f in facilities
                        if f.get("facility_tier") == "PRIVATE_VALID"
                        and f.get("category_code") == "PHARMACY"
                    ) or sum(c.get("osm_pharmacies_mapped", 0) or 0 for c in communes)
                    pin_badge = (
                        "<span style='display:inline-flex;width:44px;height:44px;border-radius:12px;"
                        "background:#E8F8F6;align-items:center;justify-content:center;'>"
                        f"{lucide_svg('map-pin', size=22, color='#0D5C75', stroke_width=1.85)}</span>"
                    )
                    st.markdown(
                        f"""
                        <div style="background:#F4F7F9;border:1px dashed #E6EBEF;border-radius:14px;padding:34px 16px 24px;text-align:center;color:#7C8B99;margin-top:20px;">
                            {pin_badge}<div style="height:10px;"></div>
                            <div style="font-weight:700;color:#1B2B3A;font-size:1rem;margin-bottom:6px;">
                                Sélectionnez une commune
                            </div>
                            <p style="font-size:0.82rem;line-height:1.5;margin:0 0 14px;color:#7C8B99;">
                                Cliquez directement sur une commune sur la carte ou sélectionnez-la à gauche pour consulter sa fiche sanitaire et démographique.
                            </p>
                            <div style="font-size:0.75rem;color:#0D5C75;background:#D9F5F3;padding:4px 12px;border-radius:999px;display:inline-block;font-weight:700;margin-bottom:16px;">
                                RSC-TTA · {len(communes)} Communes
                            </div>
                            <div style="border-top:1px solid #E6EBEF;padding-top:12px;text-align:left;font-size:12px;display:flex;flex-direction:column;gap:7px;">
                                <div style="display:flex;justify-content:space-between;align-items:center;">
                                    <span style="color:#64748B;">Hôpitaux publics</span>
                                    <strong style="color:#0D5C75;">{reg_hosp:,}</strong>
                                </div>
                                <div style="display:flex;justify-content:space-between;align-items:center;">
                                    <span style="color:#64748B;">Centres ESSP</span>
                                    <strong style="color:#0D5C75;">{reg_essp:,}</strong>
                                </div>
                                <div style="display:flex;justify-content:space-between;align-items:center;">
                                    <span style="color:#64748B;">Pharmacies validées</span>
                                    <strong style="color:#0D5C75;">{reg_pharm:,}</strong>
                                </div>
                            </div>
                        </div>
                        """.replace(",", " "),
                        unsafe_allow_html=True,
                    )

    run_fragment(_render_health_map_workspace)
