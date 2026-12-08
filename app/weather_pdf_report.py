"""Générateur de rapport analytique PDF multi-pages pour Weather & Vulnerability (GeoVulnera TTA)."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import PatchCollection
from matplotlib.patches import Polygon as MplPolygon
from weather_data_loader import RISK_SCORE_COLORS, UNAVAILABLE_COLOR


def _libelle_score_row(row) -> str:
    """Libellé du score affiché (D-021) : « 87,3/100 (rouge) » ou repli explicite."""
    try:
        from score_provider import libelle_score

        return libelle_score(row)
    except Exception:
        try:
            from app.score_provider import libelle_score

            return libelle_score(row)
        except Exception:
            score = row.get("score")
            if score is None or pd.isna(score):
                return "Indisp."
            return f"{int(score)}/9"


def _niveau_et_couleur_row(row) -> tuple[str, str]:
    """Retourne `(niveau_texte, hex_color)` cohérents avec l'échelle réellement affichée."""
    try:
        from score_provider import couleur_affichee, echelle_affichee, niveau_affiche
    except Exception:
        try:
            from app.score_provider import couleur_affichee, echelle_affichee, niveau_affiche
        except Exception:
            echelle = None
            niveau_affiche = couleur_affichee = None  # type: ignore

    if echelle_affichee is not None and niveau_affiche is not None and couleur_affichee is not None:
        echelle = echelle_affichee(row)
        if echelle is not None:
            niv = niveau_affiche(row)
            col = couleur_affichee(row)
            return str(niv or row.get("data_status") or ""), col

    if row.get("data_status") == "DATA_AVAILABLE" and pd.notna(row.get("score")):
        return str(row.get("niveau") or ""), RISK_SCORE_COLORS.get(int(row["score"]), UNAVAILABLE_COLOR)
    return str(row.get("data_status") or "DATA_UNAVAILABLE"), UNAVAILABLE_COLOR
def _fmt_num(val: Any, suffix: str = "", digits: int = 1) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "Indisp."
    if isinstance(val, (int, float)):
        if digits == 0:
            return f"{int(round(val))}{suffix}"
        return f"{val:.{digits}f}{suffix}"
    return f"{val}{suffix}"


def _extract_polygon_patches(
    geojson: dict[str, Any] | None,
    color_lookup: dict[str, str] | None = None,
    default_color: str = UNAVAILABLE_COLOR,
) -> tuple[list[MplPolygon], list[str]]:
    patches: list[MplPolygon] = []
    colors: list[str] = []
    if not geojson:
        return patches, colors

    for feat in geojson.get("features", []):
        geom = feat.get("geometry") or {}
        props = feat.get("properties") or {}
        code = str(props.get("commune_code") or "").strip()
        fill = (color_lookup or {}).get(code, default_color)
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []

        rings_list: list[list[list[float]]] = []
        if gtype == "Polygon" and coords:
            rings_list = [coords[0]]
        elif gtype == "MultiPolygon":
            rings_list = [poly[0] for poly in coords if poly and poly[0]]

        for ring in rings_list:
            if len(ring) >= 3:
                patches.append(MplPolygon(ring, closed=True))
                colors.append(fill)
    return patches, colors


def generate_weather_pdf_report(
    *,
    dataset: dict[str, Any],
    df_date: pd.DataFrame,
    kpis: dict[str, Any],
    distributions: dict[str, Any],
    spatial_summary: dict[str, Any],
    quality: dict[str, Any],
    selected_date: str | None,
) -> bytes:
    """Génère un rapport PDF A4 contenant KPIs, graphiques, carte synthétique et communes prioritaires."""
    buf = io.BytesIO()
    issued_on = dataset.get("forecast_issued_on") or "Non disponible"
    src_status = dataset.get("source_status") or "EMPTY"
    generated_utc = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    with PdfPages(buf) as pdf:
        # ── Page 1 : Synthèse exécutive, KPIs, Niveaux & Top 10 prioritaires ──
        fig1 = plt.figure(figsize=(8.27, 11.69), facecolor="#FFFFFF")
        try:
            fig1.text(0.06, 0.955, "GEOVULNERA TTA — RAPPORT ANALYTIQUE MÉTÉO & VULNÉRABILITÉ",
                      fontsize=13, fontweight="bold", color="#0F172A")
            fig1.text(
                0.06,
                0.933,
                (
                    f"Date analysée : {selected_date or 'Aucune'}  |  "
                    f"Prévision émise le : {issued_on}  |  "
                    f"PostgreSQL : {src_status}  |  Généré : {generated_utc}"
                ),
                fontsize=8.5,
                color="#475569",
            )
            fig1.text(
                0.06,
                0.914,
                "Source météo : Open-Meteo (prévisions J/J+1/J+2, non assimilées à des observations) · 146 communes HCP",
                fontsize=8,
                color="#0D5C75",
            )

            # Bloc KPIs
            ax_kpi = fig1.add_axes([0.06, 0.77, 0.88, 0.12])
            ax_kpi.axis("off")
            kpi_rows = [
                ["Communes couvertes", f"{kpis.get('covered_communes', 0)} / {kpis.get('total_communes', 146)}",
                 "Pluie moyenne prévue", _fmt_num(kpis.get("avg_precip_mm"), " mm", 2)],
                ["Tmax moyenne prévue", _fmt_num(kpis.get("avg_tmax_c"), " °C", 1),
                 "Communes en alerte (dépassement P90)", _fmt_num(kpis.get("alerted_communes"), "", 0)],
                ["Dépassements P65 / P80 / P90",
                 f"{kpis.get('p65_exceedances', 0)} / {kpis.get('p80_exceedances', 0)} / {kpis.get('p90_exceedances', 0)}",
                 "Population des communes rouges", _fmt_num(kpis.get("exposed_population_rouge"), " hab.", 0)],
                ["Données insuffisantes / indisp.",
                 f"{kpis.get('insufficient_communes', 0)} / {kpis.get('unavailable_communes', 0)}",
                 "Recoupement zones inondables ABHL", f"{spatial_summary.get('flood_overlap_count', 0)} communes"],
            ]
            tbl_kpi = ax_kpi.table(cellText=kpi_rows, cellLoc="left", loc="center", colWidths=[0.28, 0.22, 0.30, 0.20])
            tbl_kpi.auto_set_font_size(False)
            tbl_kpi.set_fontsize(8.3)
            tbl_kpi.scale(1, 1.55)
            for (r, c), cell in tbl_kpi.get_celld().items():
                cell.set_edgecolor("#CBD5E1")
                cell.set_facecolor("#F8FAFC" if c in (0, 2) else "#FFFFFF")
                if c in (0, 2):
                    cell.set_text_props(weight="bold", color="#334155")

            # Bloc Répartition niveaux & qualité
            fig1.text(0.06, 0.735, "1. Répartition des communes par niveau de risque et qualité",
                      fontsize=10.5, fontweight="bold", color="#0F172A")
            ax_lvl = fig1.add_axes([0.06, 0.565, 0.88, 0.155])
            ax_lvl.axis("off")
            lvl_rows = [["Niveau / Statut", "Communes", "Population (HCP 2024)", "Qualité / Remarque"]]
            for item in distributions.get("risk_level_summary") or []:
                note = "Score validé PostgreSQL" if item["niveau"] in ("rouge", "orange", "jaune", "vert") else "Non calculable (jamais mis à 0)"
                lvl_rows.append([
                    item["label"],
                    str(item["communes"]),
                    f"{item['population_2024']:,}".replace(",", " "),
                    note,
                ])
            tbl_lvl = ax_lvl.table(cellText=lvl_rows, cellLoc="left", loc="center", colWidths=[0.34, 0.14, 0.22, 0.30])
            tbl_lvl.auto_set_font_size(False)
            tbl_lvl.set_fontsize(8)
            tbl_lvl.scale(1, 1.35)
            for (r, _c), cell in tbl_lvl.get_celld().items():
                cell.set_edgecolor("#CBD5E1")
                if r == 0:
                    cell.set_facecolor("#0F172A")
                    cell.set_text_props(color="#FFFFFF", weight="bold")
                else:
                    cell.set_facecolor("#FFFFFF" if r % 2 else "#F8FAFC")

            # Bloc Communes prioritaires (Top 10)
            fig1.text(0.06, 0.525, "2. Communes prioritaires et exposées (Top 10)",
                      fontsize=10.5, fontweight="bold", color="#0F172A")
            ax_top = fig1.add_axes([0.06, 0.08, 0.88, 0.43])
            ax_top.axis("off")
            top10_df = distributions.get("top10_exposed")
            if top10_df is not None and not top10_df.empty:
                top_rows = [["Commune", "Province", "Pluie (mm)", "Tmax (°C)", "Score", "Niveau / Statut", "ABHL"]]
                for _, row in top10_df.iterrows():
                    niv_coherent, _ = _niveau_et_couleur_row(row)
                    top_rows.append([
                        str(row.get("name_fr") or ""),
                        str(row.get("province") or ""),
                        _fmt_num(row.get("precip_mm"), "", 1),
                        _fmt_num(row.get("tmax_c"), "", 1),
                        _libelle_score_row(row),
                        niv_coherent,
                        "Oui" if row.get("flood_zone_overlap") else "Non",
                    ])
                tbl_top = ax_top.table(cellText=top_rows, cellLoc="left", loc="upper center",
                                       colWidths=[0.21, 0.16, 0.11, 0.11, 0.10, 0.21, 0.10])
                tbl_top.auto_set_font_size(False)
                tbl_top.set_fontsize(7.8)
                tbl_top.scale(1, 1.45)
                for (r, _c), cell in tbl_top.get_celld().items():
                    cell.set_edgecolor("#CBD5E1")
                    if r == 0:
                        cell.set_facecolor("#0D5C75")
                        cell.set_text_props(color="#FFFFFF", weight="bold")
                    else:
                        cell.set_facecolor("#FFFFFF" if r % 2 else "#F8FAFC")
            else:
                ax_top.text(
                    0.5,
                    0.65,
                    f"Aucune commune prioritaire mesurable pour la date sélectionnée ({src_status}).\n"
                    f"Statut qualité : {quality.get('freshness_label', 'Indisponible')}.",
                    ha="center",
                    va="center",
                    fontsize=9.5,
                    color="#475569",
                )

            pdf.savefig(fig1)
        finally:
            plt.close(fig1)

        # ── Page 2 : Graphiques analytiques, Carte spatiale et Territoires ──
        fig2 = plt.figure(figsize=(8.27, 11.69), facecolor="#FFFFFF")
        try:
            fig2.text(0.06, 0.955, "GEOVULNERA TTA — ANALYSE SPATIALE & GRAPHIQUES",
                      fontsize=13, fontweight="bold", color="#0F172A")
            fig2.text(0.06, 0.935, f"Périmètre : 146 communes · Date : {selected_date or 'Aucune'} · Zones inondables ABHL & réseau hydrographique",
                      fontsize=8.5, color="#475569")

            # Subplot 1 : Série temporelle pluie & Tmax
            ax_ts = fig2.add_axes([0.08, 0.70, 0.39, 0.19])
            dates = dataset.get("dates") or []
            by_date = dataset.get("records_by_date") or {}
            rain_series = []
            tmax_series = []
            for d in dates:
                recs = list((by_date.get(d) or {}).values())
                r_vals = [float(r["precip_mm"]) for r in recs if r.get("precip_mm") is not None]
                t_vals = [float(r["tmax_c"]) for r in recs if r.get("tmax_c") is not None]
                rain_series.append(sum(r_vals) / len(r_vals) if r_vals else None)
                tmax_series.append(sum(t_vals) / len(t_vals) if t_vals else None)

            ax_ts.set_title("Évolution temporelle prévue", fontsize=9.5, fontweight="bold", color="#0F172A")
            if dates and any(v is not None for v in rain_series):
                clean_x = [d for d, v in zip(dates, rain_series, strict=False) if v is not None]
                clean_y = [v for v in rain_series if v is not None]
                ax_ts.bar(clean_x, clean_y, color="#FACC15", alpha=0.85, label="Pluie moy (mm)")
                ax_ts.set_ylabel("Pluie (mm)", fontsize=8)
                ax_ts.tick_params(axis="x", labelsize=7, rotation=15)
                ax_ts.tick_params(axis="y", labelsize=7)
            else:
                ax_ts.text(0.5, 0.5, "Série temporelle indisponible", ha="center", va="center", fontsize=8.5, color="#64748B")
                ax_ts.set_xticks([])
                ax_ts.set_yticks([])

            # Subplot 2 : Distribution des scores (0–100 ou 0–9 selon échelle active)
            ax_sc = fig2.add_axes([0.55, 0.70, 0.39, 0.19])
            is_v3_dist = distributions.get("score_scale") == "0-100"
            ax_sc.set_title(
                "Distribution du score global (0–100)" if is_v3_dist else "Distribution du score combiné (0–9)",
                fontsize=9.5,
                fontweight="bold",
                color="#0F172A",
            )
            score_dist = distributions.get("score_distribution") or []
            if score_dist and any(item["communes"] > 0 for item in score_dist):
                labels = [item["score"] for item in score_dist]
                counts = [item["communes"] for item in score_dist]
                bar_colors = [item["color"] for item in score_dist]
                ax_sc.bar(labels, counts, color=bar_colors)
                ax_sc.set_ylabel("Communes", fontsize=8)
                ax_sc.tick_params(axis="x", labelsize=7, rotation=20)
                ax_sc.tick_params(axis="y", labelsize=7)
            else:
                ax_sc.text(0.5, 0.5, "Scores combinés indisponibles", ha="center", va="center", fontsize=8.5, color="#64748B")
                ax_sc.set_xticks([])
                ax_sc.set_yticks([])

            # Subplot 3 : Carte vectorielle des 146 communes (cohérente avec le score affiché)
            ax_map = fig2.add_axes([0.08, 0.33, 0.43, 0.31])
            ax_map.set_title("Carte synthétique — Risque combiné & ABHL", fontsize=9.5, fontweight="bold", color="#0F172A")
            color_by_code: dict[str, str] = {}
            if not df_date.empty:
                for _, row in df_date.iterrows():
                    code = str(row["commune_code"])
                    _, color_by_code[code] = _niveau_et_couleur_row(row)

            c_patches, c_colors = _extract_polygon_patches(dataset.get("geojson"), color_by_code, UNAVAILABLE_COLOR)
            if c_patches:
                pc = PatchCollection(c_patches, facecolor=c_colors, edgecolor="#475569", linewidths=0.35, alpha=0.85)
                ax_map.add_collection(pc)
                f_patches, _ = _extract_polygon_patches((dataset.get("aux_layers") or {}).get("flood_geojson"), None, "#0284C7")
                if f_patches:
                    fpc = PatchCollection(f_patches, facecolor="none", edgecolor="#0284C7", linewidths=0.9, linestyle="--")
                    ax_map.add_collection(fpc)
                ax_map.autoscale_view()
                ax_map.set_aspect("equal", adjustable="datalim")
            else:
                ax_map.text(0.5, 0.5, "Géométries GeoJSON non disponibles", ha="center", va="center", fontsize=8.5, color="#64748B")
            ax_map.set_xticks([])
            ax_map.set_yticks([])

            # Subplot 4 : Synthèse par province
            ax_prov = fig2.add_axes([0.55, 0.33, 0.39, 0.31])
            ax_prov.axis("off")
            ax_prov.set_title("Analyse territoriale par province", fontsize=9.5, fontweight="bold", color="#0F172A")
            prov_df = spatial_summary.get("by_province")
            if prov_df is not None and not prov_df.empty:
                p_rows = [["Province", "Com.", "Pluie moy", "Alerte", "ABHL"]]
                for _, prow in prov_df.head(10).iterrows():
                    p_rows.append([
                        str(prow.get("province") or ""),
                        str(prow.get("communes") or 0),
                        _fmt_num(prow.get("pluie_moy_mm"), " mm", 1),
                        _fmt_num(prow.get("communes_alerte"), "", 0),
                        str(prow.get("zones_inondables_abhl") or 0),
                    ])
                tbl_prov = ax_prov.table(cellText=p_rows, cellLoc="left", loc="upper center",
                                         colWidths=[0.36, 0.12, 0.22, 0.15, 0.15])
                tbl_prov.auto_set_font_size(False)
                tbl_prov.set_fontsize(7.4)
                tbl_prov.scale(1, 1.35)
                for (r, _c), cell in tbl_prov.get_celld().items():
                    cell.set_edgecolor("#CBD5E1")
                    if r == 0:
                        cell.set_facecolor("#0F172A")
                        cell.set_text_props(color="#FFFFFF", weight="bold")
                    else:
                        cell.set_facecolor("#FFFFFF" if r % 2 else "#F8FAFC")

            # Footer contrôle qualité
            fig2.text(
                0.06,
                0.08,
                (
                    f"Contrôle qualité : {quality.get('data_available', 0)} communes DATA_AVAILABLE · "
                    f"{quality.get('data_insufficient', 0)} DATA_INSUFFICIENT · "
                    f"{quality.get('data_unavailable', 0)} DATA_UNAVAILABLE · "
                    f"NULL pluie : {quality.get('null_precip_count', 0)} · "
                    f"NULL Tmax : {quality.get('null_tmax_count', 0)} · "
                    f"Seuils pluie manquants : {quality.get('missing_rain_thresholds', 0)}"
                ),
                fontsize=7.8,
                color="#475569",
            )

            pdf.savefig(fig2)
        finally:
            plt.close(fig2)

    buf.seek(0)
    return buf.getvalue()
