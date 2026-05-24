"""
Shared visual theme for the CrimeBI dashboard.
Import apply_theme() at the top of every page's run() method.
"""

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# ── Colour palette ────────────────────────────────────────────────────────────
PALETTE = {
    "bg":          "#0F172A",
    "surface":     "#1E293B",
    "border":      "#334155",
    "primary":     "#3B82F6",
    "success":     "#10B981",
    "warning":     "#F59E0B",
    "danger":      "#EF4444",
    "text":        "#F1F5F9",
    "muted":       "#94A3B8",
}

# Sequential / diverging scales for choropleth / heat charts
SEQ_BLUE  = "Blues"
SEQ_RED   = [[0, "#1E293B"], [0.5, "#EF4444"], [1.0, "#7F1D1D"]]
SEQ_RISK  = [[0, "#1E293B"], [0.33, "#F59E0B"], [1.0, "#EF4444"]]

# Categorical colour sequence (up to 10 categories)
CAT_COLORS = [
    "#3B82F6", "#10B981", "#F59E0B", "#EF4444",
    "#8B5CF6", "#EC4899", "#06B6D4", "#84CC16",
    "#F97316", "#6366F1",
]

# ── Plotly template ───────────────────────────────────────────────────────────
_TEMPLATE = go.layout.Template()
_TEMPLATE.layout = go.Layout(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="#1E293B",
    font=dict(family="Inter, system-ui, sans-serif", color="#F1F5F9", size=12),
    title=dict(font=dict(size=14, color="#F1F5F9"), x=0, xanchor="left", pad=dict(l=0)),
    colorway=CAT_COLORS,
    xaxis=dict(
        gridcolor="#334155", gridwidth=1,
        linecolor="#334155", tickcolor="#334155",
        zerolinecolor="#334155",
    ),
    yaxis=dict(
        gridcolor="#334155", gridwidth=1,
        linecolor="#334155", tickcolor="#334155",
        zerolinecolor="#334155",
    ),
    legend=dict(
        bgcolor="rgba(0,0,0,0)",
        bordercolor="#334155",
        borderwidth=1,
        font=dict(color="#94A3B8"),
    ),
    hoverlabel=dict(
        bgcolor="#1E293B",
        bordercolor="#334155",
        font=dict(color="#F1F5F9"),
    ),
    margin=dict(l=16, r=16, t=40, b=16),
    coloraxis=dict(
        colorbar=dict(
            bgcolor="#1E293B",
            tickcolor="#94A3B8",
            tickfont=dict(color="#94A3B8"),
            outlinecolor="#334155",
        )
    ),
)
pio.templates["crimebi"] = _TEMPLATE
pio.templates.default = "crimebi"

# ── CSS ───────────────────────────────────────────────────────────────────────
_CSS = """
<style>
/* ── Page frame ─────────────────────────────── */
.block-container {
    padding-top: 1.75rem !important;
    padding-bottom: 2rem !important;
    max-width: 1400px;
}

/* ── Hide hamburger + footer ────────────────── */
#MainMenu, footer { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; }

/* ── Page title ─────────────────────────────── */
h1 {
    font-size: 1.5rem !important;
    font-weight: 600 !important;
    color: #F1F5F9 !important;
    letter-spacing: -0.01em;
    margin-bottom: 0.25rem !important;
}
h2 {
    font-size: 1.1rem !important;
    font-weight: 500 !important;
    color: #94A3B8 !important;
    margin-bottom: 0.75rem !important;
}
h3 {
    font-size: 1rem !important;
    font-weight: 500 !important;
    color: #CBD5E1 !important;
}

/* ── Metric cards ───────────────────────────── */
[data-testid="metric-container"] {
    background: #1E293B;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 1rem 1.25rem !important;
}
[data-testid="stMetricLabel"] > div {
    font-size: 0.75rem !important;
    font-weight: 500 !important;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #94A3B8 !important;
}
[data-testid="stMetricValue"] {
    font-size: 1.75rem !important;
    font-weight: 700 !important;
    color: #F1F5F9 !important;
    letter-spacing: -0.02em;
}
[data-testid="stMetricDelta"] svg { display: none; }
[data-testid="stMetricDelta"] > div {
    font-size: 0.75rem !important;
    color: #94A3B8 !important;
}

/* ── Sidebar ────────────────────────────────── */
[data-testid="stSidebar"] {
    background: #0D1526 !important;
    border-right: 1px solid #1E293B !important;
}
[data-testid="stSidebar"] .stMarkdown p {
    font-size: 0.75rem;
    color: #64748B;
}
section[data-testid="stSidebar"] > div:first-child {
    padding-top: 1.5rem;
}

/* ── Sidebar label ──────────────────────────── */
.sidebar-title {
    font-size: 0.65rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: #64748B;
    margin-bottom: 1rem;
    padding-bottom: 0.5rem;
    border-bottom: 1px solid #1E293B;
}

/* ── Tabs ───────────────────────────────────── */
.stTabs [data-baseweb="tab-list"] {
    gap: 0;
    border-bottom: 1px solid #334155;
}
.stTabs [data-baseweb="tab"] {
    font-size: 0.8rem;
    font-weight: 500;
    color: #64748B;
    padding: 0.5rem 1rem;
    border-bottom: 2px solid transparent;
    background: transparent !important;
}
.stTabs [aria-selected="true"] {
    color: #3B82F6 !important;
    border-bottom: 2px solid #3B82F6 !important;
}

/* ── Expander ───────────────────────────────── */
[data-testid="stExpander"] {
    border: 1px solid #334155 !important;
    border-radius: 8px !important;
    background: #1E293B !important;
}

/* ── Divider ────────────────────────────────── */
hr {
    border-color: #1E293B !important;
    margin: 1.5rem 0 !important;
}

/* ── Dataframe ──────────────────────────────── */
[data-testid="stDataFrame"] {
    border: 1px solid #334155;
    border-radius: 8px;
}

/* ── Spinner ────────────────────────────────── */
.stSpinner > div { border-top-color: #3B82F6 !important; }

/* ── Section header ─────────────────────────── */
.section-header {
    font-size: 0.7rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: #64748B;
    margin: 1.5rem 0 0.75rem 0;
}
</style>
"""


def apply_theme():
    """Inject CSS + set default Plotly template. Call once per page."""
    st.markdown(_CSS, unsafe_allow_html=True)
