"""Générateur de l'application SIG Web Leaflet Pro pour la Carte 3 de GeoVulnera TTA."""

import base64
import functools
import json
from pathlib import Path

try:
    from components.icons import lucide_svg
except ImportError:
    from app.components.icons import lucide_svg

ROOT = Path(__file__).resolve().parents[2]
HILLSHADE_PNG = ROOT / "data" / "processed" / "terrain" / "tta_hillshade_display.png"


@functools.lru_cache(maxsize=2)
def _cached_hillshade_b64(bounds: tuple[float, float, float, float] | None = None) -> str:
    if not HILLSHADE_PNG.exists():
        return ""
    resolved_bounds = bounds or (-6.292294311523437, 34.45599078168922, -3.75401611328125, 35.97297639918852)
    try:
        try:
            from app.data_loader import get_clipped_hillshade_b64
        except (ImportError, ModuleNotFoundError):
            from data_loader import get_clipped_hillshade_b64

        return get_clipped_hillshade_b64(HILLSHADE_PNG, resolved_bounds)
    except Exception:
        try:
            return "data:image/png;base64," + base64.b64encode(HILLSHADE_PNG.read_bytes()).decode("ascii")
        except Exception:
            return ""


def generate_leaflet_sig_html(
    routes_geojson: dict,
    hospitals_geojson: dict,
    communes_geojson: dict,
    hydro_rivers_geojson: dict,
    hydro_basins_geojson: dict,
    hazards_geojson: dict,
    isochrones_geojson: dict,
    terrain_bounds: list,
    height: int = 780,
    active_layers: dict[str, bool] | None = None,
    selected_commune_code: str | None = None,
    embedded_mode: bool = False,
    terrain_png_b64: str | None = None,
) -> str:
    """Génère le code HTML/CSS/JavaScript autonome pour la carte SIG professionnelle."""

    layer_flags = {
        "routes": True,
        "communes": True,
        "hospitals": True,
        "origins": False,
        "terrain": False,
        "hydro": True,
        "hazards": False,
        "isochrones": False,
    }
    if active_layers:
        for k, v in active_layers.items():
            if k in layer_flags:
                layer_flags[k] = bool(v)

    # Serialisation compacte JSON pour injection dans le JS
    s_routes = json.dumps(routes_geojson, separators=(",", ":"))
    s_hospitals = json.dumps(hospitals_geojson, separators=(",", ":"))
    s_communes = json.dumps(communes_geojson, separators=(",", ":"))
    s_rivers = json.dumps(hydro_rivers_geojson, separators=(",", ":"))
    s_basins = json.dumps(hydro_basins_geojson, separators=(",", ":"))
    s_hazards = json.dumps(hazards_geojson, separators=(",", ":"))
    s_isochrones = json.dumps(isochrones_geojson, separators=(",", ":"))
    s_bounds = json.dumps(terrain_bounds, separators=(",", ":"))
    s_active_layers = json.dumps(layer_flags, separators=(",", ":"))
    s_selected_code = json.dumps(selected_commune_code or "")
    s_embedded = json.dumps(bool(embedded_mode))

    # Injection du relief uniquement lorsque la couche MNT est activée (avec cache en mémoire)
    bounds_tuple = (
        tuple(float(v) for v in terrain_bounds)
        if terrain_bounds and len(terrain_bounds) == 4
        else None
    )
    hillshade_b64 = (
        (terrain_png_b64 or _cached_hillshade_b64(bounds_tuple))
        if layer_flags["terrain"]
        else ""
    )
    s_hillshade = json.dumps(hillshade_b64)

    legend_icon = lucide_svg("layers", size=14, color="#1E3A52")
    panel_block = (
        '<div id="floating-dynamic-legend">'
        '<div class="legend-head-pill">'
        f'<span class="legend-head-title">{legend_icon}<span>Légende</span></span>'
        '<button id="legend-collapse-btn" type="button" onclick="toggleLegendCollapse()" title="Réduire ou développer la légende">−</button>'
        '</div>'
        '<div id="legend-content"></div>'
        '</div>'
        if embedded_mode
        else """
        <!-- Bouton réouverture du panneau si replié -->
        <button id="panel-toggle-btn" style="display:none;" onclick="togglePanel(true)">
            Panneau SIG
        </button>

        <!-- Panneau flottant vertical droit -->
        <div id="sig-panel">
            <div class="panel-header">
                <h3>Exploration SIG TTA</h3>
                <button class="panel-close-btn" onclick="togglePanel(false)" title="Replier le panneau">×</button>
            </div>
            <div class="panel-body">

                <!-- Section A : Filtres Géographiques -->
                <div class="sig-accordion">
                    <button class="sig-acc-btn" onclick="toggleAcc(this)">
                        <span>A. Filtres Géographiques</span>
                        <span class="acc-arrow">▼</span>
                    </button>
                    <div class="sig-acc-content">
                        <div class="filter-group">
                            <label class="filter-label">Province / Préfecture :</label>
                            <select id="flt-province" class="filter-select" onchange="applyFilters()">
                                <option value="">Toutes les provinces (8)</option>
                            </select>
                        </div>
                        <div class="filter-group">
                            <label class="filter-label">Focus sur une commune :</label>
                            <select id="flt-commune" class="filter-select" onchange="applyCommuneFocus()">
                                <option value="">Toutes les communes (146)</option>
                            </select>
                        </div>
                        <div class="filter-group">
                            <label class="filter-label">Hôpital de destination :</label>
                            <select id="flt-hospital" class="filter-select" onchange="applyFilters()">
                                <option value="">Tous les hôpitaux</option>
                            </select>
                        </div>
                        <div class="filter-group">
                            <label class="filter-label">Classe d'accès clinique :</label>
                            <select id="flt-duration" class="filter-select" onchange="applyFilters()">
                                <option value="">Toutes les classes</option>
                                <option value="15">≤ 15 min (Très rapide)</option>
                                <option value="30">15–30 min (Bonne accessibilité)</option>
                                <option value="45">30–45 min (Intermédiaire)</option>
                                <option value="60">45–60 min (Limitée)</option>
                                <option value="999">> 60 min (Critique / Éloignée)</option>
                            </select>
                        </div>
                        <div class="filter-group">
                            <label class="filter-label">Provenance de l'itinéraire :</label>
                            <select id="flt-provenance" class="filter-select" onchange="applyFilters()">
                                <option value="">Tous les statuts</option>
                                <option value="recalc">Recalculé ORS v2 (50)</option>
                                <option value="prot">Historique préservé v1 (96)</option>
                            </select>
                        </div>
                    </div>
                </div>

                <!-- Section B : Couches Cartographiques -->
                <div class="sig-accordion">
                    <button class="sig-acc-btn" onclick="toggleAcc(this)">
                        <span>B. Couches Cartographiques</span>
                        <span class="acc-arrow">▼</span>
                    </button>
                    <div class="sig-acc-content">
                        <div class="layer-switch">
                            <span class="layer-switch-label">Itinéraires routiers</span>
                            <input type="checkbox" id="chk-routes" class="toggle-chk" checked onchange="toggleLayer('routes')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Limites communales</span>
                            <input type="checkbox" id="chk-communes" class="toggle-chk" checked onchange="toggleLayer('communes')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Hôpitaux publics (SVG)</span>
                            <input type="checkbox" id="chk-hospitals" class="toggle-chk" checked onchange="toggleLayer('hospitals')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Chefs-lieux communaux</span>
                            <input type="checkbox" id="chk-origins" class="toggle-chk" onchange="toggleLayer('origins')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Relief & Ombrage (MNT)</span>
                            <input type="checkbox" id="chk-terrain" class="toggle-chk" onchange="toggleLayer('terrain')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Réseau hydrographique & Oueds</span>
                            <input type="checkbox" id="chk-hydro" class="toggle-chk" checked onchange="toggleLayer('hydro')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Contraintes morpho-topographiques</span>
                            <input type="checkbox" id="chk-hazards" class="toggle-chk" onchange="toggleLayer('hazards')" />
                        </div>
                        <div class="layer-switch">
                            <span class="layer-switch-label">Zones estimées d'accessibilité</span>
                            <input type="checkbox" id="chk-isochrones" class="toggle-chk" onchange="toggleLayer('isochrones')" />
                        </div>
                    </div>
                </div>

                <!-- Section C : Légende Cartographique Dynamique -->
                <div class="sig-accordion">
                    <button class="sig-acc-btn" onclick="toggleAcc(this)">
                        <span>C. Légende Dynamique</span>
                        <span class="acc-arrow">▼</span>
                    </button>
                    <div class="sig-acc-content" id="legend-content"></div>
                </div>

                <!-- Section D : Fond Cartographique -->
                <div class="sig-accordion">
                    <button class="sig-acc-btn" onclick="toggleAcc(this)">
                        <span>D. Fond Cartographique</span>
                        <span class="acc-arrow">▼</span>
                    </button>
                    <div class="sig-acc-content">
                        <label class="basemap-opt">
                            <input type="radio" name="basemap" value="osm" checked onchange="changeBasemap('osm')" />
                            <span>1. OpenStreetMap (Standard & Net)</span>
                        </label>
                        <label class="basemap-opt">
                            <input type="radio" name="basemap" value="esri_sat" onchange="changeBasemap('esri_sat')" />
                            <span>2. Image satellite (World Imagery)</span>
                        </label>
                        <label class="basemap-opt">
                            <input type="radio" name="basemap" value="esri_topo" onchange="changeBasemap('esri_topo')" />
                            <span>3. Topographique (Esri Topo)</span>
                        </label>
                        <label class="basemap-opt">
                            <input type="radio" name="basemap" value="carto_light" onchange="changeBasemap('carto_light')" />
                            <span>4. Carto Positron (Clair)</span>
                        </label>
                        <label class="basemap-opt">
                            <input type="radio" name="basemap" value="carto_dark" onchange="changeBasemap('carto_dark')" />
                            <span>5. Sombre (Dark Matter)</span>
                        </label>
                    </div>
                </div>

            </div>
        </div>
        """
    )

    html_content = f"""<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>GeoVulnera TTA — SIG Accessibilité Hospitalière</title>
    <!-- Leaflet CSS avec redondance CDN (Cloudflare CDNJS et jsDelivr) -->
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css" />
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.min.css" />
    <!-- Leaflet JS avec triple fallback CDN -->
    <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
    <script>
        if (typeof L === 'undefined') {{
            var s1 = document.createElement('script');
            s1.src = 'https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.min.js';
            document.head.appendChild(s1);
        }}
    </script>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        html, body {{
            height: 100%;
            width: 100%;
            margin: 0;
            padding: 0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background: #F8FAFC;
            overflow: hidden;
        }}
        #map-container {{
            position: relative;
            width: 100%;
            height: 100%;
            min-height: {height}px;
            background: #F8FAFC;
        }}
        #map {{
            width: 100%;
            height: 100%;
            min-height: {height}px;
            background: #F8FAFC;
            z-index: 1;
        }}

        /* Panneau flottant vertical droit */
        #sig-panel {{
            position: absolute;
            top: 14px;
            right: 14px;
            bottom: 14px;
            width: 350px;
            max-width: calc(100vw - 28px);
            background: rgba(255, 255, 255, 0.96);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            border-radius: 12px;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.22), 0 1px 3px rgba(0, 0, 0, 0.1);
            border: 1px solid rgba(226, 232, 240, 0.85);
            z-index: 1000;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        }}
        #sig-panel.collapsed {{
            transform: translateX(calc(100% + 20px));
        }}
        #panel-toggle-btn {{
            position: absolute;
            top: 14px;
            right: 14px;
            z-index: 999;
            background: #0284c7;
            color: #ffffff;
            border: none;
            border-radius: 8px;
            padding: 8px 14px;
            font-size: 13px;
            font-weight: 700;
            cursor: pointer;
            box-shadow: 0 4px 12px rgba(2, 132, 199, 0.35);
            display: flex;
            align-items: center;
            gap: 6px;
        }}
        #panel-toggle-btn:hover {{ background: #0369a1; }}

        .panel-header {{
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
            color: #ffffff;
            padding: 12px 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-top-left-radius: 12px;
            border-top-right-radius: 12px;
        }}
        .panel-header h3 {{ font-size: 14px; font-weight: 800; letter-spacing: -0.01em; display: flex; align-items: center; gap: 8px; }}
        .panel-close-btn {{ background: transparent; border: none; color: #94a3b8; font-size: 18px; cursor: pointer; padding: 2px 6px; border-radius: 4px; }}
        .panel-close-btn:hover {{ color: #ffffff; background: rgba(255,255,255,0.1); }}

        .panel-body {{
            padding: 10px 14px;
            overflow-y: auto;
            flex: 1;
            font-size: 12px;
            color: #334155;
        }}

        /* Accordéon repliable */
        .sig-accordion {{ border-bottom: 1px solid #e2e8f0; margin-bottom: 8px; }}
        .sig-acc-btn {{
            width: 100%;
            text-align: left;
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
            padding: 9px 12px;
            font-size: 12px;
            font-weight: 700;
            color: #1e293b;
            cursor: pointer;
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 6px;
        }}
        .sig-acc-btn:hover {{ background: #f1f5f9; }}
        .sig-acc-content {{ padding: 6px 4px 10px; display: block; }}
        .sig-acc-content.hidden {{ display: none; }}

        /* Filtres */
        .filter-group {{ margin-bottom: 8px; }}
        .filter-label {{ font-size: 11px; font-weight: 600; color: #475569; margin-bottom: 3px; display: block; }}
        .filter-select {{
            width: 100%;
            padding: 6px 10px;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
            font-size: 11px;
            background: #ffffff;
            color: #0f172a;
            outline: none;
        }}
        .filter-select:focus {{ border-color: #0284c7; box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.15); }}

        /* Couches switchers */
        .layer-switch {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 5px 0;
            border-bottom: 1px dotted #e2e8f0;
        }}
        .layer-switch-label {{ display: flex; align-items: center; gap: 8px; font-size: 11.5px; color: #1e293b; }}
        .toggle-chk {{ cursor: pointer; width: 16px; height: 16px; accent-color: #0284c7; }}

        /* Légende */
        .legend-item {{ display: flex; align-items: center; gap: 8px; margin-bottom: 5px; font-size: 11px; }}
        .legend-box {{ width: 18px; height: 6px; border-radius: 2px; flex-shrink: 0; }}
        .legend-icon {{ width: 14px; height: 14px; flex-shrink: 0; display: inline-flex; align-items: center; justify-content: center; }}

        /* Basemap options */
        .basemap-opt {{ display: flex; align-items: center; gap: 8px; padding: 5px 0; cursor: pointer; font-size: 11.5px; }}

        /* Popups professionnelles Leaflet sans template défaillant */
        .leaflet-popup-content-wrapper {{
            border-radius: 10px !important;
            padding: 0 !important;
            overflow: hidden !important;
            box-shadow: 0 10px 25px rgba(0,0,0,0.25) !important;
            border: 1px solid #cbd5e1 !important;
        }}
        .leaflet-popup-content {{ margin: 0 !important; line-height: 1.4 !important; min-width: 260px !important; }}
        .popup-card {{ background: #ffffff; color: #1e293b; font-family: inherit; }}
        .popup-head {{ background: #0f172a; color: #ffffff; padding: 10px 14px; border-bottom: 2px solid #0284c7; }}
        .popup-head h4 {{ font-size: 14px; font-weight: 800; margin: 0; color: #38bdf8; }}
        .popup-head .sub {{ font-size: 11px; color: #94a3b8; margin-top: 2px; }}
        .popup-body {{ padding: 12px 14px; font-size: 11.5px; }}
        .popup-row {{ display: flex; justify-content: space-between; margin-bottom: 5px; border-bottom: 1px dotted #f1f5f9; padding-bottom: 3px; }}
        .popup-row .lbl {{ color: #64748b; font-weight: 500; }}
        .popup-row .val {{ font-weight: 700; color: #0f172a; text-align: right; }}
        .popup-badge {{
            display: inline-block;
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 10px;
            font-weight: 700;
            margin-top: 6px;
        }}

        /* Contrôles cartographiques en haut à gauche */
        .leaflet-top.leaflet-left {{ margin-top: 10px; margin-left: 10px; }}
        .map-ctrl-btn {{
            background: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
            width: 32px;
            height: 32px;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 2px 6px rgba(0,0,0,0.12);
            cursor: pointer;
            margin-bottom: 6px;
            font-weight: 700;
            color: #334155;
        }}
        .map-ctrl-btn:hover {{ background: #f8fafc; color: #0284c7; }}
        .map-fullscreen-btn {{
            background: rgba(255, 255, 255, 0.96);
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            padding: 6px 11px;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 11.5px;
            font-weight: 700;
            color: #0D5C75;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.14);
            cursor: pointer;
            transition: background 0.15s ease, border-color 0.15s ease;
        }}
        .map-fullscreen-btn:hover {{ background: #f1f5f9; border-color: #0D5C75; }}
        #map-container.pseudo-fullscreen {{
            position: fixed !important;
            inset: 0 !important;
            width: 100vw !important;
            height: 100vh !important;
            min-height: 100vh !important;
            z-index: 99999 !important;
        }}
        #floating-dynamic-legend {{
            position: absolute;
            bottom: 14px;
            left: 14px;
            z-index: 980;
            background: rgba(255, 255, 255, 0.96);
            backdrop-filter: blur(6px);
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 12px 14px 14px;
            min-width: 280px;
            max-width: 470px;
            height: auto;
            max-height: none;
            overflow: visible;
            box-shadow: 0 4px 16px rgba(15, 23, 42, 0.10);
            font-size: 11px;
            color: #1B2B3A;
        }}
        .legend-head-pill {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            font-size: 11.5px;
            font-weight: 700;
            color: #1E3A52;
            border-bottom: 1px solid #E2E8F0;
            padding-bottom: 5px;
            margin-bottom: 6px;
        }}
        .legend-head-title {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }}
        #legend-collapse-btn {{
            width: 22px;
            height: 20px;
            border: 1px solid #CBD5E1;
            border-radius: 6px;
            background: #F8FAFC;
            color: #1E3A52;
            font-size: 13px;
            font-weight: 700;
            line-height: 1;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            padding: 0;
        }}
        #legend-collapse-btn:hover {{
            background: #E2E8F0;
        }}
        #floating-dynamic-legend.collapsed {{
            min-width: auto;
            padding: 8px 12px;
        }}
        #floating-dynamic-legend.collapsed .legend-head-pill {{
            border-bottom: none;
            padding-bottom: 0;
            margin-bottom: 0;
        }}
        #floating-dynamic-legend.collapsed #legend-content {{
            display: none;
        }}
        .legend-grid {{
            display: grid;
            grid-template-columns: repeat(2, minmax(125px, 1fr));
            gap: 4px 12px;
        }}
        .legend-grid .legend-item {{
            margin-bottom: 0;
        }}
    </style>
</head>
<body>
    <div id="map-container">
        <div id="map"></div>
        {panel_block}
    </div>

    <!-- Message de secours si Leaflet ne charge pas -->
    <div id="leaflet-fallback-notice" style="display:none; position:absolute; top:20px; left:20px; right:20px; background:#FEF2F2; border:2px solid #EF4444; border-radius:10px; padding:18px; color:#991B1B; z-index:99999; box-shadow:0 10px 25px rgba(0,0,0,0.2);">
        <h4 style="margin:0 0 8px; font-size:15px; font-weight:800;">Chargement du moteur cartographique SIG</h4>
        <p style="margin:0; font-size:12px; line-height:1.5;">Le composant Leaflet n'a pas pu être initialisé par le navigateur. Vérifiez votre connexion internet aux CDN ou rechargez la page.</p>
    </div>

    <!-- Script de logique SIG Leaflet -->
    <script>
        // Vérification de sécurité Leaflet
        if (typeof L === 'undefined') {{
            const fb = document.getElementById('leaflet-fallback-notice');
            if (fb) fb.style.display = 'block';
            console.error("Leaflet n'a pas pu être chargé depuis les CDN.");
        }}

        // Données injectées
        const routesData = {s_routes};
        const hospitalsData = {s_hospitals};
        const communesData = {s_communes};
        const riversData = {s_rivers};
        const basinsData = {s_basins};
        const hazardsData = {s_hazards};
        const isochronesData = {s_isochrones};
        const terrainBounds = {s_bounds}; // [west, south, east, north]
        const hillshadeB64 = {s_hillshade};
        const activeLayerFlags = {s_active_layers};
        const selectedCommuneCode = {s_selected_code};
        const embeddedMode = {s_embedded};

        // 1. Initialisation carte Leaflet
        const map = L.map('map', {{
            center: [35.35, -5.35],
            zoom: 8,
            minZoom: 7,
            maxZoom: 18,
            zoomControl: false
        }});

        // Cadrage parfait sur la région Tanger-Tétouan-Al Hoceïma
        const regionBounds = [[34.75, -6.25], [35.95, -3.85]];
        map.fitBounds(regionBounds, {{ padding: [20, 20] }});

        // Invalidation dimensionnelle différée pour garantir le rendu complet dans iframe Streamlit
        setTimeout(function() {{ map.invalidateSize(); }}, 100);
        setTimeout(function() {{ map.invalidateSize(); }}, 350);
        setTimeout(function() {{ map.invalidateSize(); }}, 800);
        window.addEventListener('resize', function() {{ map.invalidateSize(); }});

        // Contrôles personnalisés
        L.control.zoom({{ position: 'topleft' }}).addTo(map);
        L.control.scale({{ position: embeddedMode ? 'bottomright' : 'bottomleft', metric: true, imperial: false }}).addTo(map);

        // Panes dédiés pour contrôler l'empilement et la priorité de survol (communes < isochrones < routes)
        map.createPane('isochronesPane');
        map.getPane('isochronesPane').style.zIndex = 415;
        map.createPane('routesPane');
        map.getPane('routesPane').style.zIndex = 425;

        // Bouton Recenter
        const recenterBtn = L.control({{ position: 'topleft' }});
        recenterBtn.onAdd = function() {{
            const div = L.DomUtil.create('div', 'map-ctrl-btn');
            div.innerHTML = '⟲';
            div.title = 'Recentrer sur la région TTA';
            div.onclick = function() {{ map.fitBounds(regionBounds, {{ padding: [20, 20] }}); }};
            return div;
        }};
        recenterBtn.addTo(map);

        // Bouton Plein écran intégré dans Leaflet (avec repli pseudo-fullscreen)
        const MAXIMIZE_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>';
        const MINIMIZE_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" y1="10" x2="21" y2="3"/><line x1="3" y1="21" x2="10" y2="14"/></svg>';
        let fsButtonEl = null;
        function syncFullscreenUi() {{
            if (!fsButtonEl) return;
            const container = document.getElementById('map-container');
            const isFs = Boolean(document.fullscreenElement || document.webkitFullscreenElement || (container && container.classList.contains('pseudo-fullscreen')));
            fsButtonEl.innerHTML = (isFs ? MINIMIZE_SVG : MAXIMIZE_SVG) + '<span>' + (isFs ? 'Quitter' : 'Plein écran') + '</span>';
            fsButtonEl.title = isFs ? 'Quitter le mode plein écran' : 'Afficher la carte en plein écran';
            setTimeout(function() {{ map.invalidateSize(); }}, 140);
        }}
        function toggleMapFullscreen() {{
            const container = document.getElementById('map-container');
            if (!container) return;
            const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
            if (fsEl) {{
                const exitFn = document.exitFullscreen || document.webkitExitFullscreen;
                if (exitFn) exitFn.call(document);
                container.classList.remove('pseudo-fullscreen');
                syncFullscreenUi();
                return;
            }}
            if (container.classList.contains('pseudo-fullscreen')) {{
                container.classList.remove('pseudo-fullscreen');
                syncFullscreenUi();
                return;
            }}
            const reqFn = container.requestFullscreen || container.webkitRequestFullscreen;
            if (reqFn) {{
                try {{
                    const res = reqFn.call(container);
                    if (res && typeof res.catch === 'function') {{
                        res.catch(function() {{
                            container.classList.add('pseudo-fullscreen');
                            syncFullscreenUi();
                        }});
                    }}
                }} catch (e) {{
                    container.classList.add('pseudo-fullscreen');
                    syncFullscreenUi();
                }}
            }} else {{
                container.classList.add('pseudo-fullscreen');
                syncFullscreenUi();
            }}
        }}
        document.addEventListener('fullscreenchange', syncFullscreenUi);
        document.addEventListener('webkitfullscreenchange', syncFullscreenUi);
        const fullscreenCtrl = L.control({{ position: embeddedMode ? 'topright' : 'topleft' }});
        fullscreenCtrl.onAdd = function() {{
            const btn = L.DomUtil.create('button', 'map-fullscreen-btn');
            btn.type = 'button';
            btn.id = 'leaflet-fullscreen-btn';
            fsButtonEl = btn;
            L.DomEvent.disableClickPropagation(btn);
            btn.onclick = function(ev) {{
                ev.preventDefault();
                toggleMapFullscreen();
            }};
            syncFullscreenUi();
            return btn;
        }};
        fullscreenCtrl.addTo(map);

        // 2. Définition des fonds cartographiques certifiés et sans filigrane API
        const basemaps = {{
            carto_light: L.tileLayer('https://{{s}}.basemaps.cartocdn.com/rastertiles/voyager/{{z}}/{{x}}/{{y}}{{r}}.png', {{
                attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
                subdomains: 'abcd',
                maxZoom: 20
            }}),
            osm: L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
                attribution: '&copy; OpenStreetMap contributors',
                maxZoom: 19
            }}),
            esri_sat: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
                attribution: 'Tiles &copy; Esri',
                maxZoom: 19
            }}),
            esri_topo: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
                attribution: 'Tiles &copy; Esri',
                maxZoom: 19
            }}),
            carto_dark: L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
                attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
                subdomains: 'abcd',
                maxZoom: 20
            }})
        }};
        let currentBasemap = (embeddedMode ? basemaps.carto_light : basemaps.osm).addTo(map);

        function changeBasemap(key) {{
            if (currentBasemap) {{
                map.removeLayer(currentBasemap);
            }}
            if (basemaps[key]) {{
                currentBasemap = basemaps[key];
                currentBasemap.addTo(map);
            }}
        }}

        // 3. Définition des Symboles SVG Vectoriels Professionnels pour Hôpitaux (sans emojis)
        function getHospitalSvgIcon(category) {{
            let fill = '#dc2626';
            let shape = '';
            const sz = 28;
            if (category === 'CHU') {{
                fill = '#b91c1c'; // Rouge profond
                // Losange avec croix blanche
                shape = `<polygon points="14,2 26,14 14,26 2,14" fill="${{fill}}" stroke="#ffffff" stroke-width="2"/>
                         <path d="M14,8 L14,20 M8,14 L20,14" stroke="#ffffff" stroke-width="2.5" stroke-linecap="round"/>`;
            }} else if (category === 'CHR') {{
                fill = '#1d4ed8'; // Bleu roi
                // Carré avec croix
                shape = `<rect x="3" y="3" width="22" height="22" rx="4" fill="${{fill}}" stroke="#ffffff" stroke-width="2"/>
                         <path d="M14,7 L14,21 M7,14 L21,14" stroke="#ffffff" stroke-width="2.5" stroke-linecap="round"/>`;
            }} else if (category === 'HR') {{
                fill = '#0284c7'; // Bleu ciel soutenu
                // Carré arrondi
                shape = `<rect x="3" y="3" width="22" height="22" rx="4" fill="${{fill}}" stroke="#ffffff" stroke-width="2"/>
                         <path d="M14,8 L14,20 M8,14 L20,14" stroke="#ffffff" stroke-width="2.5" stroke-linecap="round"/>`;
            }} else if (category === 'CHP') {{
                fill = '#2563eb'; // Bleu provincial
                // Cercle avec croix
                shape = `<circle cx="14" cy="14" r="11" fill="${{fill}}" stroke="#ffffff" stroke-width="2"/>
                         <path d="M14,8 L14,20 M8,14 L20,14" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>`;
            }} else {{
                // HPr (Hôpital de proximité)
                fill = '#7c3aed'; // Violet
                // Hexagone
                shape = `<polygon points="14,3 24,8 24,20 14,25 4,20 4,8" fill="${{fill}}" stroke="#ffffff" stroke-width="2"/>
                         <path d="M14,8 L14,20 M8,14 L20,14" stroke="#ffffff" stroke-width="2" stroke-linecap="round"/>`;
            }}
            const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${{sz}}" height="${{sz}}" viewBox="0 0 28 28">${{shape}}</svg>`;
            return L.divIcon({{
                html: svg,
                className: 'sig-hosp-icon',
                iconSize: [sz, sz],
                iconAnchor: [sz/2, sz/2],
                popupAnchor: [0, -sz/2]
            }});
        }}

        // 4. Groupes de Couches (LayerGroups)
        const layers = {{
            terrain: L.layerGroup(),
            isochrones: L.layerGroup(),
            hazards: L.layerGroup(),
            basins: L.layerGroup(),
            hydro: L.layerGroup(),
            communes: L.layerGroup(),
            routes: L.layerGroup(),
            hospitals: L.layerGroup(),
            origins: L.layerGroup()
        }};

        // Couche Terrain Image Overlay
        if (terrainBounds && terrainBounds.length === 4 && hillshadeB64) {{
            // bounds: [west, south, east, north] -> Leaflet expects [[south, west], [north, east]]
            const imgBounds = [[terrainBounds[1], terrainBounds[0]], [terrainBounds[3], terrainBounds[2]]];
            const terrainOverlay = L.imageOverlay(hillshadeB64, imgBounds, {{
                opacity: 0.65,
                interactive: false
            }});
            layers.terrain.addLayer(terrainOverlay);
        }}

        // Couche Bassins Versants
        if (basinsData && basinsData.features) {{
            L.geoJSON(basinsData, {{
                style: {{
                    color: '#0284c7',
                    weight: 1.2,
                    dashArray: '4, 4',
                    fillColor: '#0284c7',
                    fillOpacity: 0.04
                }}
            }}).addTo(layers.basins);
        }}

        // Couche Oueds et Hydrographie
        if (riversData && riversData.features) {{
            L.geoJSON(riversData, {{
                style: function(feat) {{
                    const ord = feat.properties.RIV_ORD || 3;
                    return {{
                        color: ord <= 2 ? '#0284c7' : '#38bdf8',
                        weight: ord <= 2 ? 3.5 : 2.0,
                        opacity: 0.85
                    }};
                }},
                onEachFeature: function(feat, layer) {{
                    const p = feat.properties;
                    const nom = p.name || 'Oued régional';
                    const cat = p.category || "Cours d'eau";
                    const ord = p.RIV_ORD || 'Non renseigné';
                    const len = p.LENGTH_KM ? p.LENGTH_KM + ' km' : 'Non renseigné';
                    layer.bindTooltip(`<b>${{nom}}</b> (${{cat}})`, {{ sticky: true }});
                    layer.bindPopup(`
                        <div class="popup-card">
                            <div class="popup-head" style="background:#0369a1;">
                                <h4>${{nom}}</h4>
                                <div class="sub">${{cat}}</div>
                            </div>
                            <div class="popup-body">
                                <div class="popup-row"><span class="lbl">Ordre de Strahler :</span><span class="val">${{ord}}</span></div>
                                <div class="popup-row"><span class="lbl">Longueur estimée :</span><span class="val">${{len}}</span></div>
                                <div class="popup-row"><span class="lbl">Source :</span><span class="val">HydroRIVERS / ABHL</span></div>
                            </div>
                        </div>
                    `);
                }}
            }}).addTo(layers.hydro);
        }}

        // Couche Aléas & Contraintes ABHL
        if (hazardsData && hazardsData.features) {{
            L.geoJSON(hazardsData, {{
                style: function(feat) {{
                    const p = feat.properties;
                    const isFlood = (p.type_alea || '').includes('Inondation');
                    return {{
                        color: isFlood ? '#0284c7' : '#ea580c',
                        weight: 2,
                        fillColor: isFlood ? '#0284c7' : '#ea580c',
                        fillOpacity: 0.28
                    }};
                }},
                onEachFeature: function(feat, layer) {{
                    const p = feat.properties;
                    const nom = p.nom || 'Zone de vigilance';
                    const alea = p.type_alea || 'Contrainte morpho-topographique';
                    const niv = p.niveau || 'Vigilance institutionnelle';
                    const src = p.organisme_source || 'ABHL Loukkos';
                    const prov = p.province || 'Région TTA';
                    layer.bindTooltip(`<b>${{nom}}</b> — ${{alea}}`, {{ sticky: true }});
                    layer.bindPopup(`
                        <div class="popup-card">
                            <div class="popup-head" style="background:#ea580c;">
                                <h4>${{nom}}</h4>
                                <div class="sub">${{alea}}</div>
                            </div>
                            <div class="popup-body">
                                <div class="popup-row"><span class="lbl">Niveau de vigilance :</span><span class="val">${{niv}}</span></div>
                                <div class="popup-row"><span class="lbl">Province :</span><span class="val">${{prov}}</span></div>
                                <div class="popup-row"><span class="lbl">Source institutionnelle :</span><span class="val">${{src}}</span></div>
                            </div>
                        </div>
                    `);
                }}
            }}).addTo(layers.hazards);
        }}

        // Couche Zones Estimées d'Accessibilité (Isochrones par palier exact, ordre inversé)
        if (isochronesData && isochronesData.features) {{
            const legacyBandColors = {{
                15: '#059669',
                30: '#14B8A6',
                45: '#F59E0B',
                60: '#EA580C'
            }};
            const legacyBandOpacities = {{
                15: 0.55,
                30: 0.50,
                45: 0.50,
                60: 0.50
            }};
            const orderedIsoFeatures = isochronesData.features.slice().sort(function(a, b) {{
                const pa = a.properties || {{}};
                const pb = b.properties || {{}};
                const ra = pa.sort_order !== undefined ? Number(pa.sort_order) : -(Number(pa.isochrone_min || 999));
                const rb = pb.sort_order !== undefined ? Number(pb.sort_order) : -(Number(pb.isochrone_min || 999));
                return ra - rb;
            }});
            const isoGeoLayer = L.geoJSON({{ type: 'FeatureCollection', features: orderedIsoFeatures }}, {{
                pane: 'isochronesPane',
                style: function(feat) {{
                    const p = feat.properties || {{}};
                    const m = p.isochrone_min || 60;
                    const baseColor = p.color || legacyBandColors[m] || '#DC2626';
                    const baseFillOpacity = p.fill_opacity !== undefined ? Number(p.fill_opacity) : (legacyBandOpacities[m] || 0.45);
                    return {{
                        color: baseColor,
                        weight: 1.6,
                        opacity: 0.9,
                        fillColor: baseColor,
                        fillOpacity: baseFillOpacity
                    }};
                }},
                onEachFeature: function(feat, layer) {{
                    const p = feat.properties || {{}};
                    const seuil = p.isochrone_min || '60';
                    const bandLabel = p.band_label || ('Accès ≤ ' + seuil + ' min');
                    const baseFillOpacity = p.fill_opacity !== undefined ? Number(p.fill_opacity) : (legacyBandOpacities[seuil] || 0.45);
                    const comCount = p.nb_communes_couvertes !== undefined && p.nb_communes_couvertes !== null ? Number(p.nb_communes_couvertes) : 0;
                    const comWord = comCount > 1 ? 'communes' : 'commune';
                    const pop = (p.population_couverte !== undefined && p.population_couverte !== null)
                        ? Number(p.population_couverte).toLocaleString('fr-FR') + ' hab.'
                        : 'Non renseigné';
                    const pct = (p.pct_population_regionale !== undefined && p.pct_population_regionale !== null)
                        ? p.pct_population_regionale + ' %'
                        : '';
                    const cat = p.threshold_category || 'Accessibilité hospitalière';
                    const headColor = p.color || legacyBandColors[seuil] || '#DC2626';
                    const totalScope = p.total_communes_scope || 146;

                    layer.bindTooltip(
                        `<b>${{bandLabel}}</b> · ${{comCount}} ${{comWord}} · ${{pop}}`,
                        {{ sticky: true }}
                    );
                    layer.bindPopup(`
                        <div class="popup-card">
                            <div class="popup-head" style="background:${{headColor}};">
                                <h4>${{bandLabel}}</h4>
                                <div class="sub">${{cat}}</div>
                            </div>
                            <div class="popup-body">
                                <div class="popup-row"><span class="lbl">Communes dans cette classe :</span><span class="val">${{comCount}} / ${{totalScope}}</span></div>
                                <div class="popup-row"><span class="lbl">Population concernée :</span><span class="val">${{pop}}${{pct ? ' (' + pct + ')' : ''}}</span></div>
                                <div class="popup-row"><span class="lbl">Source :</span><span class="val">ORS v2 &amp; RGPH 2024</span></div>
                            </div>
                        </div>
                    `);
                    layer.on('mouseover', function() {{
                        layer.setStyle({{
                            weight: 3,
                            color: '#0F172A',
                            fillOpacity: Math.min(0.82, baseFillOpacity + 0.22)
                        }});
                    }});
                    layer.on('mouseout', function() {{
                        isoGeoLayer.resetStyle(layer);
                    }});
                }}
            }});
            isoGeoLayer.addTo(layers.isochrones);
        }}

        // Couche Communes (Polygones)
        let communeLayersByCode = {{}};
        if (communesData && communesData.features) {{
            L.geoJSON(communesData, {{
                smoothFactor: 0,
                style: function(feat) {{
                    const t = feat.properties.temps_min || 0;
                    let c = '#dc2626';
                    if (t <= 15) c = '#047857';
                    else if (t <= 30) c = '#0d9488';
                    else if (t <= 45) c = '#eab308';
                    else if (t <= 60) c = '#f97316';
                    return {{
                        color: '#475569',
                        weight: 1,
                        lineJoin: 'round',
                        lineCap: 'round',
                        fillColor: c,
                        fillOpacity: 0.35
                    }};
                }},
                onEachFeature: function(feat, layer) {{
                    const p = feat.properties;
                    const code = p.commune_code;
                    communeLayersByCode[code] = layer;

                    const nom = p.name_fr || 'Commune';
                    const prov = p.province || 'Région TTA';
                    const pop = p.population_2024 ? Number(p.population_2024).toLocaleString('fr-FR') + ' hab.' : 'Non disponible';
                    const hosp = p.hospital_canonical || p.hospital_name || 'Hôpital de référence';
                    const t = p.temps_min ? Number(p.temps_min).toFixed(1) + ' min' : 'Non renseigné';
                    const d = p.distance_km ? Number(p.distance_km).toFixed(1) + ' km' : 'Non renseigné';
                    const provType = p.is_recalculated ? 'Recalculé ORS v2' : 'Historique préservé v1';
                    const tier = p.access_tier || 'Standard';

                    layer.bindTooltip(`<b>${{nom}}</b> (${{prov}})<br/>Accès : <b>${{t}}</b> (${{d}})`, {{ sticky: true }});
                    layer.bindPopup(`
                        <div class="popup-card">
                            <div class="popup-head">
                                <h4>${{nom}}</h4>
                                <div class="sub">${{prov}} · Code HCP : ${{code}}</div>
                            </div>
                            <div class="popup-body">
                                <div class="popup-row"><span class="lbl">Population légale 2024 :</span><span class="val">${{pop}}</span></div>
                                <div class="popup-row"><span class="lbl">Hôpital de destination :</span><span class="val">${{hosp}}</span></div>
                                <div class="popup-row"><span class="lbl">Temps de trajet routier :</span><span class="val" style="color:#d97706; font-size:12.5px;">${{t}}</span></div>
                                <div class="popup-row"><span class="lbl">Distance routière :</span><span class="val">${{d}}</span></div>
                                <div class="popup-row"><span class="lbl">Palier d'urgence :</span><span class="val">${{tier}}</span></div>
                                <div class="popup-row"><span class="lbl">Provenance de l'itinéraire :</span><span class="val">${{provType}}</span></div>
                            </div>
                        </div>
                    `);
                }}
            }}).addTo(layers.communes);
        }}

        // Couche Itinéraires Routiers (Lignes)
        let routeLayers = [];
        if (routesData && routesData.features) {{
            L.geoJSON(routesData, {{
                pane: 'routesPane',
                style: function(feat) {{
                    const isRecalc = feat.properties.is_recalculated;
                    return {{
                        color: isRecalc ? '#1d4ed8' : '#059669', // Bleu soutenu pour recalculé v2, vert foncé pour préservé v1
                        weight: 3.5,
                        opacity: 0.85
                    }};
                }},
                onEachFeature: function(feat, layer) {{
                    const p = feat.properties;
                    routeLayers.push({{ layer: layer, properties: p }});
                    const com = p.name_fr || 'Commune';
                    const hosp = p.hospital_canonical || p.hospital_name || 'Hôpital';
                    const t = p.temps_min ? Number(p.temps_min).toFixed(1) + ' min' : 'N/A';
                    const d = p.distance_km ? Number(p.distance_km).toFixed(1) + ' km' : 'N/A';
                    const stat = p.statut_calcul || (p.is_recalculated ? 'Recalculé ORS v2' : 'Historique préservé v1');

                    layer.bindTooltip(`<b>${{com}}</b> → <b>${{hosp}}</b> (${{t}})`, {{ sticky: true }});
                    layer.bindPopup(`
                        <div class="popup-card">
                            <div class="popup-head" style="background:#1e293b;">
                                <h4>Itinéraire d'Évacuation</h4>
                                <div class="sub">${{com}} → ${{hosp}}</div>
                            </div>
                            <div class="popup-body">
                                <div class="popup-row"><span class="lbl">Temps de parcours estimé :</span><span class="val" style="color:#2563eb;">${{t}}</span></div>
                                <div class="popup-row"><span class="lbl">Distance routière :</span><span class="val">${{d}}</span></div>
                                <div class="popup-row"><span class="lbl">Vitesse moyenne estimée :</span><span class="val">~${{p.speed_kmh || (Number(d)/Math.max(0.01, Number(t)/60)).toFixed(1)}} km/h</span></div>
                                <div class="popup-row"><span class="lbl">Statut de validation :</span><span class="val">${{stat}}</span></div>
                            </div>
                        </div>
                    `);
                }}
            }}).addTo(layers.routes);
        }}

        // Couche Hôpitaux Publics (Marqueurs SVG Vectoriels Nets)
        if (hospitalsData && hospitalsData.features) {{
            L.geoJSON(hospitalsData, {{
                pointToLayer: function(feat, latlng) {{
                    const cat = feat.properties.category || 'CHP';
                    return L.marker(latlng, {{ icon: getHospitalSvgIcon(cat) }});
                }},
                onEachFeature: function(feat, layer) {{
                    const p = feat.properties;
                    const nom = p.name || 'Hôpital public';
                    const cat = p.category || 'CHP';
                    const catLbl = p.category_label || 'Centre Hospitalier';
                    const prov = p.province || 'Région TTA';
                    const com = p.commune || p.commune_name_official || 'Région TTA';

                    let coords = 'Non renseigné';
                    if (feat.geometry && feat.geometry.coordinates && feat.geometry.coordinates.length >= 2) {{
                        coords = feat.geometry.coordinates[1].toFixed(4) + ', ' + feat.geometry.coordinates[0].toFixed(4);
                    }} else if (layer.getLatLng) {{
                        const ll = layer.getLatLng();
                        coords = ll.lat.toFixed(4) + ', ' + ll.lng.toFixed(4);
                    }}

                    const beds = p.capacity_beds_est ? p.capacity_beds_est + ' lits (Estimation publique non certifiée)' : 'Non certifié dans la base locale';

                    layer.bindTooltip(`<b>${{nom}}</b> [${{cat}}]`, {{ sticky: true }});
                    layer.bindPopup(`
                        <div class="popup-card">
                            <div class="popup-head" style="background:#b91c1c;">
                                <h4>${{nom}}</h4>
                                <div class="sub">${{catLbl}} [${{cat}}]</div>
                            </div>
                            <div class="popup-body">
                                <div class="popup-row"><span class="lbl">Catégorie officielle :</span><span class="val">${{cat}}</span></div>
                                <div class="popup-row"><span class="lbl">Province / Préfecture :</span><span class="val">${{prov}}</span></div>
                                <div class="popup-row"><span class="lbl">Commune d'implantation :</span><span class="val">${{com}}</span></div>
                                <div class="popup-row"><span class="lbl">Statut juridique :</span><span class="val">Établissement Public (MSPS)</span></div>
                                <div class="popup-row"><span class="lbl">Capacité indicative :</span><span class="val">${{beds}}</span></div>
                                <div class="popup-row"><span class="lbl">Coordonnées GPS :</span><span class="val">${{coords}}</span></div>
                            </div>
                        </div>
                    `);
                }}
            }}).addTo(layers.hospitals);
        }}

        // Couche Chefs-lieux communaux
        if (routesData && routesData.features) {{
            routesData.features.forEach(function(f) {{
                const p = f.properties;
                if (f.geometry && f.geometry.coordinates && f.geometry.coordinates.length > 0) {{
                    const pt = f.geometry.coordinates[0]; // [lon, lat]
                    const marker = L.circleMarker([pt[1], pt[0]], {{
                        radius: 4,
                        fillColor: '#1e293b',
                        color: '#ffffff',
                        weight: 1.5,
                        fillOpacity: 0.9
                    }});
                    marker.bindTooltip(`Chef-lieu : ${{p.name_fr}}`);
                    layers.origins.addLayer(marker);
                }}
            }});
        }}

        // Activer exactement les couches cochées
        Object.keys(activeLayerFlags).forEach(function(k) {{
            try {{
                if (activeLayerFlags[k] && layers[k]) {{
                    layers[k].addTo(map);
                }}
            }} catch(err) {{
                console.warn("Erreur couche " + k + " :", err);
            }}
        }});
        if (selectedCommuneCode && communeLayersByCode[selectedCommuneCode]) {{
            setTimeout(function() {{
                try {{
                    map.fitBounds(communeLayersByCode[selectedCommuneCode].getBounds(), {{ padding: [50, 50], maxZoom: 11 }});
                }} catch(err) {{}}
            }}, 250);
        }}

        // 5. Fonctions d'interaction UI
        function togglePanel(open) {{
            const p = document.getElementById('sig-panel');
            const btn = document.getElementById('panel-toggle-btn');
            if (open) {{
                p.classList.remove('collapsed');
                btn.style.display = 'none';
            }} else {{
                p.classList.add('collapsed');
                btn.style.display = 'flex';
            }}
        }}

        function toggleAcc(btn) {{
            const content = btn.nextElementSibling;
            const arrow = btn.querySelector('.acc-arrow');
            if (content.classList.contains('hidden')) {{
                content.classList.remove('hidden');
                arrow.innerText = '▼';
            }} else {{
                content.classList.add('hidden');
                arrow.innerText = '▶';
            }}
        }}

        function toggleLayer(layerKey) {{
            const chk = document.getElementById('chk-' + layerKey);
            if (chk.checked) {{
                map.addLayer(layers[layerKey]);
            }} else {{
                map.removeLayer(layers[layerKey]);
            }}
            updateLegend();
        }}

        // 6. Remplissage dynamique des filtres
        function populateFilters() {{
            const provSet = new Set();
            const comSelect = document.getElementById('flt-commune');
            const provSelect = document.getElementById('flt-province');
            const hospSelect = document.getElementById('flt-hospital');
            const hospSet = new Set();

            if (!comSelect || !provSelect || !hospSelect) return;
            if (routesData && routesData.features) {{
                // Trier par nom
                const sortedFeats = routesData.features.slice().sort((a,b) => (a.properties.name_fr || '').localeCompare(b.properties.name_fr || ''));
                sortedFeats.forEach(f => {{
                    const p = f.properties;
                    if (p.province) provSet.add(p.province);
                    if (p.hospital_canonical) hospSet.add(p.hospital_canonical);

                    const opt = document.createElement('option');
                    opt.value = p.commune_code;
                    opt.innerText = `${{p.name_fr}} (${{p.province}})`;
                    comSelect.appendChild(opt);
                }});

                Array.from(provSet).sort().forEach(pr => {{
                    const opt = document.createElement('option');
                    opt.value = pr;
                    opt.innerText = pr;
                    provSelect.appendChild(opt);
                }});

                Array.from(hospSet).sort().forEach(h => {{
                    const opt = document.createElement('option');
                    opt.value = h;
                    opt.innerText = h;
                    hospSelect.appendChild(opt);
                }});
            }}
        }}
        try {{
            populateFilters();
        }} catch(err) {{
            console.error("Erreur lors de populateFilters :", err);
        }}

        function applyFilters() {{
            const prov = document.getElementById('flt-province').value;
            const hosp = document.getElementById('flt-hospital').value;
            const dur = document.getElementById('flt-duration').value;
            const provType = document.getElementById('flt-provenance').value;

            // Filtrer routes
            routeLayers.forEach(item => {{
                const p = item.properties;
                let show = true;
                if (prov && p.province !== prov) show = false;
                if (hosp && p.hospital_canonical !== hosp) show = false;
                if (provType === 'recalc' && !p.is_recalculated) show = false;
                if (provType === 'prot' && p.is_recalculated) show = false;
                if (dur) {{
                    const t = Number(p.temps_min);
                    if (dur === '15' && t > 15) show = false;
                    else if (dur === '30' && (t <= 15 || t > 30)) show = false;
                    else if (dur === '45' && (t <= 30 || t > 45)) show = false;
                    else if (dur === '60' && (t <= 45 || t > 60)) show = false;
                    else if (dur === '999' && t <= 60) show = false;
                }}

                if (show) {{
                    item.layer.setStyle({{ opacity: 0.85, weight: 3.5 }});
                }} else {{
                    item.layer.setStyle({{ opacity: 0, weight: 0 }});
                }}
            }});
        }}

        function applyCommuneFocus() {{
            const code = document.getElementById('flt-commune').value;
            if (!code) {{
                map.setView([35.35, -5.35], 8);
                return;
            }}
            const layer = communeLayersByCode[code];
            if (layer) {{
                map.fitBounds(layer.getBounds(), {{ padding: [60, 60], maxZoom: 12 }});
                layer.openPopup();
            }}
        }}

        // 7. Légende Cartographique Dynamique
        function toggleLegendCollapse() {{
            const panel = document.getElementById('floating-dynamic-legend');
            const btn = document.getElementById('legend-collapse-btn');
            if (!panel || !btn) return;
            const isCollapsed = panel.classList.toggle('collapsed');
            btn.textContent = isCollapsed ? '+' : '−';
        }}

        function updateLegend() {{
            const container = document.getElementById('legend-content');
            let html = '';

            const isOn = function(key) {{
                const el = document.getElementById('chk-' + key);
                return el ? el.checked : Boolean(activeLayerFlags[key]);
            }};
            const chkRoutes = isOn('routes');
            const chkHosp = isOn('hospitals');
            const chkHydro = isOn('hydro');
            const chkHazards = isOn('hazards');
            const chkIso = isOn('isochrones');
            const chkCommunes = isOn('communes');
            const chkTerrain = isOn('terrain');
            const chkOrigins = isOn('origins');

            if (chkRoutes) {{
                html += `
                    <div style="font-weight:700; color:#0f172a; margin:2px 0 4px;">Itinéraires routiers :</div>
                    <div class="legend-grid">
                        <div class="legend-item"><span class="legend-box" style="background:#1d4ed8; height:4px;"></span> <span>ORS v2 (50)</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#059669; height:4px;"></span> <span>Préservé v1 (96)</span></div>
                    </div>
                `;
            }}

            if (chkHosp) {{
                html += `
                    <div style="font-weight:700; color:#0f172a; margin:6px 0 4px;">Hôpitaux publics :</div>
                    <div class="legend-grid">
                        <div class="legend-item"><span class="legend-icon"><svg width="13" height="13" viewBox="0 0 28 28"><polygon points="14,2 26,14 14,26 2,14" fill="#b91c1c"/><path d="M14,8 L14,20 M8,14 L20,14" stroke="#fff" stroke-width="3"/></svg></span> <span>CHU (Tanger)</span></div>
                        <div class="legend-item"><span class="legend-icon"><svg width="13" height="13" viewBox="0 0 28 28"><rect x="3" y="3" width="22" height="22" rx="4" fill="#1d4ed8"/><path d="M14,7 L14,21 M7,14 L21,14" stroke="#fff" stroke-width="3"/></svg></span> <span>CHR (Tétouan)</span></div>
                        <div class="legend-item"><span class="legend-icon"><svg width="13" height="13" viewBox="0 0 28 28"><circle cx="14" cy="14" r="11" fill="#2563eb"/><path d="M14,8 L14,20 M8,14 L20,14" stroke="#fff" stroke-width="3"/></svg></span> <span>CHP (8)</span></div>
                        <div class="legend-item"><span class="legend-icon"><svg width="13" height="13" viewBox="0 0 28 28"><polygon points="14,3 24,8 24,20 14,25 4,20 4,8" fill="#7c3aed"/><path d="M14,8 L14,20 M8,14 L20,14" stroke="#fff" stroke-width="3"/></svg></span> <span>HPr (4)</span></div>
                    </div>
                `;
            }}

            if (chkCommunes) {{
                html += `
                    <div style="font-weight:700; color:#0f172a; margin:6px 0 4px;">Délais communaux :</div>
                    <div class="legend-grid">
                        <div class="legend-item"><span class="legend-box" style="background:#047857;"></span> <span>≤ 15 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#0d9488;"></span> <span>15–30 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#eab308;"></span> <span>30–45 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#f97316;"></span> <span>45–60 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#dc2626;"></span> <span>&gt; 60 min (Critique)</span></div>
                    </div>
                `;
            }}

            if (chkHydro) {{
                html += `
                    <div style="font-weight:700; color:#0f172a; margin:6px 0 4px;">Hydrographie :</div>
                    <div class="legend-grid">
                        <div class="legend-item"><span class="legend-box" style="background:#0284c7; height:4px;"></span> <span>Oueds majeurs</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#38bdf8; height:2px;"></span> <span>Rivières sec.</span></div>
                    </div>
                `;
            }}

            if (chkHazards) {{
                html += `
                    <div style="font-weight:700; color:#0f172a; margin:6px 0 4px;">Contraintes ABHL :</div>
                    <div class="legend-grid">
                        <div class="legend-item"><span class="legend-box" style="background:#0284c7; opacity:0.65;"></span> <span>Crues</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#ea580c; opacity:0.65;"></span> <span>Glissements</span></div>
                    </div>
                `;
            }}

            if (chkIso) {{
                html += `
                    <div style="font-weight:700; color:#0f172a; margin:6px 0 4px;">Isochrones d'urgence :</div>
                    <div class="legend-grid">
                        <div class="legend-item"><span class="legend-box" style="background:#059669; opacity:0.75;"></span> <span>≤ 15 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#14B8A6; opacity:0.75;"></span> <span>15–30 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#F59E0B; opacity:0.75;"></span> <span>30–45 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#EA580C; opacity:0.75;"></span> <span>45–60 min</span></div>
                        <div class="legend-item"><span class="legend-box" style="background:#DC2626; opacity:0.70;"></span> <span>&gt; 60 min (Critique)</span></div>
                    </div>
                `;
            }}

            if (chkTerrain) {{
                html += `<div class="legend-item" style="margin-top:6px;"><span class="legend-box" style="background:linear-gradient(90deg,#1E3A52,#8BE3E0);"></span> <span>Relief MNT (Copernicus)</span></div>`;
            }}
            if (chkOrigins) {{
                html += `<div class="legend-item"><span class="legend-icon" style="background:#1E3A52;width:9px;height:9px;border-radius:50%;"></span> <span>Chefs-lieux communaux</span></div>`;
            }}
            container.innerHTML = html || '<div style="color:#7C8B99;font-size:11px;">Aucune couche active</div>';
        }}
        try {{
            updateLegend();
        }} catch(err) {{
            console.error("Erreur lors de updateLegend :", err);
        }}

    </script>
</body>
</html>
"""
    return html_content
