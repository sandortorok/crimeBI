"""
USA Crime Intelligence Platform — main entry point
"""

import sys
from pathlib import Path
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger
from utils.db_connector import get_db
from dashboard.theme import apply_theme


st.set_page_config(
    page_title="Crime Intelligence Platform",
    page_icon="assets/favicon.png" if Path("assets/favicon.png").exists() else None,
    layout="wide",
    initial_sidebar_state="expanded",
)


class DashboardApp:

    def __init__(self):
        self.config = get_config()
        self.log    = get_logger("dashboard")
        self.db     = get_db()

    def render_sidebar(self):
        with st.sidebar:
            st.markdown('<p class="sidebar-title">Crime Intelligence</p>', unsafe_allow_html=True)

            st.markdown(
                '<p style="font-size:0.7rem;color:#475569;line-height:1.6">'
                "FBI NIBRS · US Census Bureau<br>DuckDB · Streamlit · Plotly"
                "</p>",
                unsafe_allow_html=True,
            )

    @st.cache_data(ttl=3600)
    def get_available_years(_self):
        return [r[0] for r in _self.db.execute(
            "SELECT DISTINCT year FROM dim_date ORDER BY year").fetchall()]

    @st.cache_data(ttl=3600)
    def get_available_states(_self):
        return [r[0] for r in _self.db.execute(
            "SELECT DISTINCT state_code FROM dim_location "
            "WHERE state_code IS NOT NULL ORDER BY state_code").fetchall()]

    @st.cache_data(ttl=3600)
    def get_offense_categories(_self):
        return [r[0] for r in _self.db.execute(
            "SELECT DISTINCT offense_category FROM dim_offense_type "
            "WHERE offense_category IS NOT NULL ORDER BY offense_category").fetchall()]

    def run(self):
        apply_theme()
        self.render_sidebar()

        st.title("USA Crime Intelligence Platform")
        st.markdown(
            '<p style="color:#64748B;font-size:0.875rem;margin-top:-0.5rem;margin-bottom:1.5rem">'
            "FBI NIBRS incident data · US Census demographics · 2020 – 2024"
            "</p>",
            unsafe_allow_html=True,
        )

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            n = self.db.execute("SELECT COUNT(*) FROM fact_crime_incidents").fetchone()[0]
            st.metric("Total incidents", f"{n:,}")
        with col2:
            n = self.db.execute(
                "SELECT COUNT(DISTINCT location_key) FROM fact_crime_incidents").fetchone()[0]
            st.metric("Unique locations", f"{n:,}")
        with col3:
            n = self.db.execute(
                "SELECT COUNT(DISTINCT year) FROM dim_date").fetchone()[0]
            st.metric("Years of data", n)
        with col4:
            n = self.db.execute(
                "SELECT COUNT(DISTINCT offense_category) FROM dim_offense_type").fetchone()[0]
            st.metric("Offense categories", n)

        st.markdown("---")
        st.markdown(
            '<p class="section-header">Navigate</p>',
            unsafe_allow_html=True,
        )

        c1, c2, c3, c4 = st.columns(4)
        for col, title, desc in [
            (c1, "Crime Overview",            "Trends, KPIs, state map"),
            (c2, "Victim & Offender",         "Demographics, age, race, sex"),
            (c3, "Predictive Analytics",      "Forecast, anomalies, risk scores"),
            (c4, "Demographic Correlation",   "Census indicators vs crime rate"),
        ]:
            with col:
                st.markdown(
                    f'<div style="background:#1E293B;border:1px solid #334155;'
                    f'border-radius:10px;padding:1rem 1.25rem">'
                    f'<p style="font-weight:600;font-size:0.875rem;color:#F1F5F9;margin:0 0 0.25rem">'
                    f'{title}</p>'
                    f'<p style="font-size:0.75rem;color:#64748B;margin:0">{desc}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

        st.markdown(
            '<p style="font-size:0.7rem;color:#334155;margin-top:3rem;text-align:center">'
            "Data: FBI NIBRS · US Census Bureau ACS5</p>",
            unsafe_allow_html=True,
        )


def main():
    app = DashboardApp()
    app.run()


if __name__ == "__main__":
    main()
