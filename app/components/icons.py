"""Système unifié d'icônes vectorielles Lucide (trait fin monochrome) pour GeoVulnera TTA."""

from __future__ import annotations

import base64
import html

ICON_COLOR_TOKENS: dict[str, str] = {
    "navy": "#1E3A52",
    "aqua": "#8BE3E0",
    "muted": "#7C8B99",
    "white": "#FFFFFF",
}

ICON_TILE_BACKGROUNDS: dict[str, str] = {
    "blue": "#EAF1F7",
    "aqua": "#E8F8F6",
    "grey": "#F0F3F5",
    "navy": "#1E3A52",
}

LUCIDE_ICON_PATHS: dict[str, str] = {
    "layout-dashboard": (
        '<rect x="3" y="3" width="7" height="9" rx="1"/>'
        '<rect x="14" y="3" width="7" height="5" rx="1"/>'
        '<rect x="14" y="12" width="7" height="9" rx="1"/>'
        '<rect x="3" y="16" width="7" height="5" rx="1"/>'
    ),
    "heart-pulse": (
        '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2'
        '-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>'
        '<path d="M3.22 12H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27"/>'
    ),
    "map": (
        '<path d="M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.83A1 1 0 0 1 21 4.619v12.764'
        'a1 1 0 0 1-.553.894l-4.553 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0'
        '-1.788 0l-3.659 1.83A1 1 0 0 1 3 19.381V6.618a1 1 0 0 1 .553-.894l4.553'
        '-2.277a2 2 0 0 1 1.788 0z"/>'
        '<path d="M15 5.764v15"/><path d="M9 3.236v15"/>'
    ),
    "hospital": (
        '<path d="M12 6v4"/><path d="M14 14h-4"/><path d="M14 18h-4"/><path d="M14 8h-4"/>'
        '<path d="M18 12h2a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2h2"/>'
        '<path d="M18 22V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v18"/>'
    ),
    "route": (
        '<circle cx="6" cy="19" r="3"/>'
        '<path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/>'
        '<circle cx="18" cy="5" r="3"/>'
    ),
    "cloud-sun": (
        '<path d="M12 2v2"/><path d="m4.93 4.93 1.41 1.41"/>'
        '<path d="M20 12h2"/><path d="m19.07 4.93-1.41 1.41"/>'
        '<path d="M15.947 12.65a4 4 0 0 0-5.925-4.128"/>'
        '<path d="M13 22H7a5 5 0 1 1 4.9-6H13a3 3 0 0 1 0 6Z"/>'
    ),
    "cloud-rain": (
        '<path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/>'
        '<path d="M16 14v6"/><path d="M8 14v6"/><path d="M12 16v6"/>'
    ),
    "thermometer": (
        '<path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z"/>'
    ),
    "shield-alert": (
        '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6'
        'a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5'
        'a1 1 0 0 1 1 1z"/>'
        '<path d="M12 8v4"/><path d="M12 16h.01"/>'
    ),
    "users": (
        '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/>'
        '<circle cx="9" cy="7" r="4"/>'
        '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>'
    ),
    "chart-no-axes-combined": (
        '<path d="M12 16v5"/><path d="M16 14v7"/><path d="M20 10v11"/>'
        '<path d="m22 3-8.646 8.646a.5.5 0 0 1-.708 0L9.354 8.354a.5.5 0 0 0-.707 0L2 15"/>'
        '<path d="M4 18v3"/><path d="M8 14v7"/>'
    ),
    "sliders-horizontal": (
        '<line x1="21" x2="14" y1="4" y2="4"/><line x1="10" x2="3" y1="4" y2="4"/>'
        '<line x1="21" x2="12" y1="12" y2="12"/><line x1="8" x2="3" y1="12" y2="12"/>'
        '<line x1="21" x2="16" y1="20" y2="20"/><line x1="12" x2="3" y1="20" y2="20"/>'
        '<line x1="14" x2="14" y1="2" y2="6"/><line x1="8" x2="8" y1="10" y2="14"/>'
        '<line x1="16" x2="16" y1="18" y2="22"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'
    ),
    "bell": (
        '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/>'
        '<path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>'
    ),
    "info": (
        '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>'
    ),
    "download": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/>'
    ),
    "settings": (
        '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0'
        'l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72'
        'v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73'
        'l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2'
        'v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73'
        'l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74'
        'l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0'
        'l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "map-pin": (
        '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0'
        'C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/>'
        '<circle cx="12" cy="10" r="3"/>'
    ),
    "building-2": (
        '<path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z"/>'
        '<path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"/>'
        '<path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2"/>'
        '<path d="M10 6h4"/><path d="M10 10h4"/><path d="M10 14h4"/><path d="M10 18h4"/>'
    ),
    "trees": (
        '<path d="M10 10v.2A3 3 0 0 1 8.9 16H5a3 3 0 0 1-1-5.8V10a3 3 0 0 1 6 0Z"/>'
        '<path d="M7 16v6"/><path d="M13 19v3"/>'
        '<path d="M12 19h8.3a1 1 0 0 0 .7-1.7L18 14h.3a1 1 0 0 0 .7-1.7L16 9h.2'
        'a1 1 0 0 0 .8-1.7L13 3l-1.4 1.5"/>'
    ),
    "home": (
        '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/>'
        '<path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999'
        'A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    "file-text": (
        '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>'
        '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
        '<path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>'
    ),
    "table": (
        '<path d="M12 3v18"/>'
        '<rect width="18" height="18" x="3" y="3" rx="2"/>'
        '<path d="M3 9h18"/><path d="M3 15h18"/>'
    ),
    "award": (
        '<path d="m15.477 12.89 1.515 8.526a.5.5 0 0 1-.81.47l-3.58-2.687a1 1 0 0 0-1.197 0'
        'l-3.586 2.686a.5.5 0 0 1-.81-.469l1.514-8.526"/>'
        '<circle cx="12" cy="8" r="6"/>'
    ),
    "layers": (
        '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91'
        'a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>'
        '<path d="m2 12 8.58 3.91a2 2 0 0 0 1.66 0L21 12"/>'
        '<path d="m2 17 8.58 3.91a2 2 0 0 0 1.66 0L21 17"/>'
    ),
    "alert-triangle": (
        '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
        '<path d="M12 9v4"/><path d="M12 17h.01"/>'
    ),
    "flask-conical": (
        '<path d="M14 2v6a2 2 0 0 0 .245.96l5.51 10.08A2 2 0 0 1 18 22H6'
        'a2 2 0 0 1-1.755-2.96l5.51-10.08A2 2 0 0 0 10 8V2"/>'
        '<path d="M6.453 15h11.094"/><path d="M8.5 2h7"/>'
    ),
    "user": (
        '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/>'
        '<circle cx="12" cy="7" r="4"/>'
    ),
    "activity": (
        '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0'
        'L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>'
    ),
    "compass": (
        '<path d="m16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5.411'
        'a2 2 0 0 1 1.265-1.265z"/>'
        '<circle cx="12" cy="12" r="10"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>'
    ),
    "waves": (
        '<path d="M2 6c.6.5 1.2 1 2.5 1C7 7 7 5 9.5 5c2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>'
        '<path d="M2 12c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>'
        '<path d="M2 18c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>'
    ),
    "mountain": (
        '<path d="m8 3 4 8 5-5 5 15H2L8 3z"/>'
    ),
}


def lucide_svg(
    name: str,
    *,
    size: int = 19,
    color: str = ICON_COLOR_TOKENS["navy"],
    stroke_width: float = 1.75,
    label: str | None = None,
) -> str:
    """Retourne un SVG Lucide monochrome en trait fin."""
    paths = LUCIDE_ICON_PATHS.get(name, LUCIDE_ICON_PATHS["info"])
    aria = (
        f"role='img' aria-label='{html.escape(label)}'"
        if label
        else "aria-hidden='true'"
    )
    return (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' height='{size}' "
        f"viewBox='0 0 24 24' fill='none' stroke='{html.escape(color)}' "
        f"stroke-width='{stroke_width}' stroke-linecap='round' stroke-linejoin='round' "
        f"{aria}>{paths}</svg>"
    )


def icon_tile(
    name: str,
    *,
    tone: str = "blue",
    size: int = 19,
    tile_size: int = 34,
    radius: int = 11,
    color: str | None = None,
    bg: str | None = None,
    label: str | None = None,
) -> str:
    """Rend une icône Lucide centrée dans un carré à coins arrondis sur fond pastel."""
    bg_col = bg or ICON_TILE_BACKGROUNDS.get(tone, ICON_TILE_BACKGROUNDS["blue"])
    fg_col = color or (
        ICON_COLOR_TOKENS["white"] if tone == "navy" else ICON_COLOR_TOKENS["navy"]
    )
    svg = lucide_svg(name, size=size, color=fg_col, label=label)
    return (
        f"<span class='tta-icon-tile' style='display:inline-flex;flex:0 0 {tile_size}px;"
        f"width:{tile_size}px;height:{tile_size}px;align-items:center;justify-content:center;"
        f"border-radius:{radius}px;background:{bg_col};color:{fg_col};'>{svg}</span>"
    )


def icon_data_uri(
    name: str,
    *,
    size: int = 18,
    color: str = ICON_COLOR_TOKENS["muted"],
    stroke_width: float = 1.75,
) -> str:
    """Encode un SVG Lucide en URI base64 (navigation latérale)."""
    svg = lucide_svg(name, size=size, color=color, stroke_width=stroke_width)
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def title_with_icon(
    icon_name: str,
    title: str,
    *,
    subtitle: str | None = None,
    badge: str | None = None,
    tone: str = "blue",
    size: int = 19,
    tile_size: int = 34,
) -> str:
    """En-tête réutilisable de carte ou section avec carré pastel et icône Lucide."""
    tile = icon_tile(icon_name, tone=tone, size=size, tile_size=tile_size)
    sub_html = (
        f"<div style='font-size:12px;font-weight:500;color:#7C8B99;margin-top:2px;'>"
        f"{html.escape(subtitle)}</div>"
        if subtitle
        else ""
    )
    badge_html = (
        f"<span style='font-size:10.5px;background:#E8F8F6;color:#1E3A52;"
        f"padding:3px 10px;border-radius:999px;font-weight:700;white-space:nowrap;'>"
        f"{html.escape(badge)}</span>"
        if badge
        else ""
    )
    return (
        "<div style='display:flex;align-items:center;justify-content:space-between;"
        "gap:10px;padding-bottom:8px;margin-bottom:10px;border-bottom:1px solid #E6EBEF;'>"
        f"<div style='display:flex;align-items:center;gap:10px;'>{tile}"
        f"<div><div style='font-size:15px;font-weight:700;color:#1B2B3A;line-height:1.2;'>"
        f"{html.escape(title)}</div>{sub_html}</div></div>"
        f"{badge_html}</div>"
    )
