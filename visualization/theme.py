from __future__ import annotations

import html
from dataclasses import dataclass


@dataclass(frozen=True)
class DarkPalette:
    bg: str = "#090D0B"
    surface: str = "#111914"
    surface_alt: str = "#17231C"
    border: str = "#2D4F3B"
    border_hover: str = "#4ADE80"
    text: str = "#F3FAF5"
    text_muted: str = "#A7C4B2"
    primary: str = "#22C55E"
    primary_hover: str = "#16A34A"
    primary_text: str = "#052E16"
    accent: str = "#4ADE80"
    badge_bg: str = "#122B1C"
    badge_text: str = "#86EFAC"


PALETTE = DarkPalette()


def get_theme_css() -> str:
    p = PALETTE
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

:root {{
    --sp-bg: {p.bg};
    --sp-surface: {p.surface};
    --sp-surface-alt: {p.surface_alt};
    --sp-border: {p.border};
    --sp-border-hover: {p.border_hover};
    --sp-text: {p.text};
    --sp-muted: {p.text_muted};
    --sp-primary: {p.primary};
    --sp-primary-hover: {p.primary_hover};
    --sp-primary-text: {p.primary_text};
    --sp-accent: {p.accent};
    --sp-badge-bg: {p.badge_bg};
    --sp-badge-text: {p.badge_text};
}}

/* Strict 0px corners everywhere */
*, *::before, *::after {{
    border-radius: 0px !important;
}}

/* Crisp IBM Plex Sans without breaking Streamlit Material Symbols icons */
html, body, [data-testid="stAppViewContainer"], .stApp,
[data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"],
button, input, select, textarea,
[data-baseweb="tab"], [data-baseweb="select"],
.sp-header, .sp-kpi-grid, .sp-legend, .sp-processing-banner, .sp-weight-sum {{
    font-family: 'IBM Plex Sans', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif !important;
}}

[data-testid="stIconMaterial"],
span[translate="no"] {{
    font-family: 'Material Symbols Rounded', 'Material Icons' !important;
}}

html, body, [data-testid="stAppViewContainer"], .stApp {{
    background-color: var(--sp-bg) !important;
    color: var(--sp-text) !important;
    font-size: clamp(13px, 0.9vw, 15px);
}}

[data-testid="stHeader"] {{
    background-color: var(--sp-bg) !important;
    border-bottom: 1px solid var(--sp-border) !important;
}}

/* Ensure all text, labels, markdown, captions are high-contrast visible */
p, span, label, li, h1, h2, h3, h4, strong, small,
[data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"] label {{
    color: var(--sp-text) !important;
}}

[data-testid="stSidebar"] {{
    background-color: var(--sp-surface) !important;
    border-right: 1px solid var(--sp-border) !important;
}}

[data-testid="stSidebar"] > div:first-child {{
    padding-top: 0.9rem;
}}

.block-container {{
    padding-top: clamp(2.4rem, 3.2vw, 3.2rem) !important;
    padding-left: clamp(1rem, 2vw, 2.4rem) !important;
    padding-right: clamp(1rem, 2vw, 2.4rem) !important;
    padding-bottom: 2rem !important;
    max-width: 100% !important;
}}

/* Primary buttons */
.stButton > button,
.stDownloadButton > button,
[data-testid="stFormSubmitButton"] > button {{
    background-color: var(--sp-primary) !important;
    color: var(--sp-primary-text) !important;
    border: 1px solid var(--sp-primary) !important;
    font-weight: 700 !important;
    font-size: clamp(0.76rem, 0.85vw, 0.9rem) !important;
    line-height: 1.25 !important;
    padding: 0.48rem 0.75rem !important;
    white-space: normal !important;
    word-break: break-word !important;
    text-overflow: clip !important;
    overflow: visible !important;
    min-height: 2.3rem !important;
}}

.stButton > button p,
.stDownloadButton > button p,
[data-testid="stFormSubmitButton"] > button p {{
    color: var(--sp-primary-text) !important;
    font-weight: 700 !important;
}}

.stButton > button:hover,
.stDownloadButton > button:hover,
[data-testid="stFormSubmitButton"] > button:hover {{
    background-color: var(--sp-accent) !important;
    border-color: var(--sp-accent) !important;
}}

/* Secondary buttons (Reset AHP, minimal Lang switch) */
button[kind="secondary"] {{
    background-color: var(--sp-surface-alt) !important;
    color: var(--sp-text) !important;
    border: 1px solid var(--sp-border) !important;
}}

button[kind="secondary"] p {{
    color: var(--sp-text) !important;
    font-weight: 600 !important;
}}

button[kind="secondary"]:hover {{
    border-color: var(--sp-accent) !important;
    background-color: var(--sp-badge-bg) !important;
}}

button[kind="secondary"]:hover p {{
    color: var(--sp-accent) !important;
}}

/* Tabs */
[data-baseweb="tab-list"] {{
    gap: 0.25rem !important;
    border-bottom: 2px solid var(--sp-border) !important;
    background-color: transparent !important;
    flex-wrap: wrap !important;
}}

[data-baseweb="tab"] {{
    background-color: var(--sp-surface) !important;
    color: var(--sp-muted) !important;
    border: 1px solid var(--sp-border) !important;
    border-bottom: none !important;
    padding: 0.5rem 1rem !important;
    font-weight: 600 !important;
    font-size: clamp(0.78rem, 0.88vw, 0.92rem) !important;
    white-space: nowrap !important;
}}

[data-baseweb="tab"] p {{
    color: var(--sp-muted) !important;
}}

[aria-selected="true"][data-baseweb="tab"] {{
    background-color: var(--sp-primary) !important;
    border-color: var(--sp-primary) !important;
}}

[aria-selected="true"][data-baseweb="tab"] p {{
    color: var(--sp-primary-text) !important;
    font-weight: 700 !important;
}}

[data-baseweb="tab-highlight"],
[data-baseweb="tab-border"] {{
    display: none !important;
}}

/* Inputs, selects, dropdown menus */
[data-baseweb="select"] > div,
[data-baseweb="input"] > div,
.stTextInput input,
.stNumberInput input {{
    background-color: var(--sp-surface-alt) !important;
    color: var(--sp-text) !important;
    border: 1px solid var(--sp-border) !important;
    font-size: clamp(0.78rem, 0.85vw, 0.9rem) !important;
}}

[data-baseweb="select"] span,
[data-baseweb="select"] svg {{
    color: var(--sp-text) !important;
    fill: var(--sp-text) !important;
    white-space: normal !important;
    text-overflow: clip !important;
}}

[data-baseweb="popover"] ul,
[data-baseweb="menu"] {{
    background-color: var(--sp-surface) !important;
    border: 1px solid var(--sp-border) !important;
}}

[data-baseweb="menu"] li {{
    color: var(--sp-text) !important;
    background-color: var(--sp-surface) !important;
}}

[data-baseweb="menu"] li:hover {{
    background-color: var(--sp-badge-bg) !important;
    color: var(--sp-accent) !important;
}}

/* Checkboxes & Radio */
[data-testid="stCheckbox"] label span,
[data-testid="stRadio"] label span {{
    color: var(--sp-text) !important;
    font-size: clamp(0.78rem, 0.85vw, 0.9rem) !important;
}}

/* Sliders */
[data-testid="stSlider"] [role="slider"] {{
    background-color: var(--sp-accent) !important;
    border: 2px solid var(--sp-bg) !important;
    width: 14px !important;
    height: 14px !important;
}}

[data-testid="stThumbValue"] {{
    color: var(--sp-accent) !important;
    font-weight: 600 !important;
}}

/* Forms, Expanders, DataFrames */
[data-testid="stForm"],
[data-testid="stExpander"] {{
    background-color: var(--sp-surface) !important;
    border: 1px solid var(--sp-border) !important;
}}

[data-testid="stDataFrame"] {{
    border: 1px solid var(--sp-border) !important;
}}

hr {{
    border-color: var(--sp-border) !important;
}}

/* Institutional Header */
.sp-header {{
    background-color: var(--sp-surface);
    border: 1px solid var(--sp-border);
    border-left: 5px solid var(--sp-primary);
    padding: clamp(0.7rem, 1.1vw, 1.05rem) clamp(0.9rem, 1.4vw, 1.35rem);
    margin-bottom: 0.85rem;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
}}

.sp-header-eyebrow {{
    font-size: clamp(0.65rem, 0.72vw, 0.75rem);
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--sp-accent) !important;
    margin-bottom: 0.2rem;
}}

.sp-header-title {{
    font-size: clamp(1.15rem, 1.55vw, 1.5rem);
    font-weight: 700;
    color: var(--sp-text) !important;
    line-height: 1.2;
}}

.sp-header-sub {{
    font-size: clamp(0.76rem, 0.86vw, 0.9rem);
    color: var(--sp-muted) !important;
    margin-top: 0.2rem;
}}

.sp-scope-badge {{
    background-color: var(--sp-badge-bg);
    color: var(--sp-badge-text) !important;
    border: 1px solid var(--sp-primary);
    padding: 0.35rem 0.65rem;
    font-size: clamp(0.72rem, 0.8vw, 0.84rem);
    font-weight: 600;
    white-space: nowrap;
}}

/* Responsive KPI Grid: 4 cols on 27", 2x2 on 14" */
.sp-kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
    gap: 0.65rem;
    margin-bottom: 0.85rem;
}}

.sp-kpi-card {{
    background-color: var(--sp-surface);
    border: 1px solid var(--sp-border);
    border-top: 3px solid var(--sp-primary);
    padding: 0.7rem 0.85rem;
}}

.sp-kpi-label {{
    font-size: clamp(0.68rem, 0.74vw, 0.78rem);
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--sp-muted) !important;
    margin-bottom: 0.25rem;
}}

.sp-kpi-value {{
    font-size: clamp(1.05rem, 1.35vw, 1.4rem);
    font-weight: 700;
    color: var(--sp-text) !important;
    line-height: 1.2;
}}

.sp-kpi-sub {{
    font-size: clamp(0.68rem, 0.74vw, 0.78rem);
    color: var(--sp-muted) !important;
    margin-top: 0.2rem;
}}

/* Legend Box */
.sp-legend {{
    background-color: var(--sp-surface);
    border: 1px solid var(--sp-border);
    padding: 0.65rem 0.85rem;
    margin-top: 0.5rem;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.85rem;
    font-size: clamp(0.74rem, 0.82vw, 0.86rem);
    color: var(--sp-text) !important;
}}

.sp-legend-bar {{
    width: clamp(140px, 16vw, 220px);
    height: 14px;
    border: 1px solid var(--sp-border);
    display: inline-block;
    vertical-align: middle;
}}

/* Processing Banner / Animation */
@keyframes sp-sweep {{
    0% {{ transform: translateX(-100%); }}
    100% {{ transform: translateX(250%); }}
}}

.sp-processing-banner {{
    background-color: var(--sp-surface);
    border: 1px solid var(--sp-primary);
    border-left: 5px solid var(--sp-accent);
    padding: 0.65rem 1rem;
    margin-bottom: 0.8rem;
}}

.sp-processing-text {{
    font-size: clamp(0.82rem, 0.92vw, 0.95rem);
    font-weight: 600;
    color: var(--sp-accent) !important;
    margin-bottom: 0.4rem;
}}

.sp-progress-track {{
    width: 100%;
    height: 6px;
    background-color: var(--sp-surface-alt);
    overflow: hidden;
    position: relative;
}}

.sp-progress-bar {{
    width: 40%;
    height: 100%;
    background-color: var(--sp-accent);
    animation: sp-sweep 1.1s infinite linear;
}}

.sp-weight-sum {{
    font-size: clamp(0.74rem, 0.82vw, 0.86rem);
    padding: 0.4rem 0.6rem;
    background-color: var(--sp-surface-alt);
    border: 1px solid var(--sp-border);
    color: var(--sp-accent) !important;
    margin-bottom: 0.5rem;
    font-weight: 600;
}}
</style>
"""


def render_header_html(eyebrow: str, title: str, subtitle: str, scope_badge: str) -> str:
    return (
        '<div class="sp-header">'
        "<div>"
        f'<div class="sp-header-eyebrow">{html.escape(eyebrow)}</div>'
        f'<div class="sp-header-title">{html.escape(title)}</div>'
        f'<div class="sp-header-sub">{html.escape(subtitle)}</div>'
        "</div>"
        f'<div class="sp-scope-badge">{html.escape(scope_badge)}</div>'
        "</div>"
    )


def render_kpi_grid_html(items: list[tuple[str, str, str]]) -> str:
    cards = []
    for label, value, sub in items:
        cards.append(
            '<div class="sp-kpi-card">'
            f'<div class="sp-kpi-label">{html.escape(label)}</div>'
            f'<div class="sp-kpi-value">{html.escape(value)}</div>'
            f'<div class="sp-kpi-sub">{html.escape(sub)}</div>'
            "</div>"
        )
    return f'<div class="sp-kpi-grid">{"".join(cards)}</div>'


def render_processing_html(message: str) -> str:
    return (
        '<div class="sp-processing-banner">'
        f'<div class="sp-processing-text">{html.escape(message)}</div>'
        '<div class="sp-progress-track"><div class="sp-progress-bar"></div></div>'
        "</div>"
    )
