"""
Page 1 â€” Crime Overview
"""

import sys
from pathlib import Path
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from src.utils.db_connector import get_db
from src.utils.logger import get_logger
from src.dashboard.filters import render_global_filters
from src.dashboard.theme import apply_theme, CAT_COLORS, SEQ_RED

st.set_page_config(page_title="Crime Overview", layout="wide")


class CrimeOverviewDashboard:

    def __init__(self):
        self.db  = get_db()
        self.log = get_logger("dashboard.overview")

    def get_filters(self):
        return st.session_state.get("filters", {
            "year_range": (2020, 2024), "states": [], "offense_categories": []
        })

    @staticmethod
    def _sql_quote(v):
        return "'" + str(v).replace("'", "''") + "'"

    def build_where_clause(self, f):
        conds = [f"d.year BETWEEN {int(f['year_range'][0])} AND {int(f['year_range'][1])}"]
        if f["states"]:
            conds.append("l.state_code IN (%s)" % ", ".join(self._sql_quote(s) for s in f["states"]))
        if f["offense_categories"]:
            conds.append("ot.offense_category IN (%s)" % ", ".join(self._sql_quote(c) for c in f["offense_categories"]))
        return "WHERE " + " AND ".join(conds) if conds else ""

    @st.cache_data(ttl=3600)
    def load_kpi_data(_self, where):
        row = _self.db.execute(f"""
            SELECT
                COUNT(DISTINCT f.incident_id)                                              AS total_incidents,
                SUM(f.offense_count)                                                       AS total_offenses,
                SUM(f.victim_count)                                                        AS total_victims,
                SUM(f.property_loss_amount)                                                AS total_property_loss,
                AVG(CASE WHEN f.is_cleared THEN 1.0 ELSE 0.0 END) * 100                   AS clearance_rate,
                COUNT(DISTINCT CASE WHEN ot.severity_level='High' THEN f.incident_id END) AS high_severity_count,
                COUNT(DISTINCT CASE WHEN ot.severity_level='High' THEN f.incident_id END)::DOUBLE
                    / NULLIF(COUNT(DISTINCT f.incident_id),0) * 100                        AS high_severity_share,
                SUM(f.property_loss_amount) / NULLIF(COUNT(DISTINCT f.incident_id),0)     AS avg_property_loss
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where}
        """).fetchone()
        keys = ["total_incidents","total_offenses","total_victims","total_property_loss",
                "clearance_rate","high_severity_count","high_severity_share","avg_property_loss"]
        return {k: (row[i] or 0) for i, k in enumerate(keys)}

    @st.cache_data(ttl=3600)
    def load_monthly_trends(_self, where):
        return _self.db.execute(f"""
            SELECT d.year, d.month,
                   d.year || '-' || LPAD(d.month::VARCHAR,2,'0') AS year_month,
                   COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where}
            GROUP BY d.year, d.month ORDER BY d.year, d.month
        """).df()

    @st.cache_data(ttl=3600)
    def load_top_offenses(_self, where, limit=10):
        return _self.db.execute(f"""
            SELECT ot.offense_category,
                   COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where}
            GROUP BY ot.offense_category
            ORDER BY incident_count DESC LIMIT {limit}
        """).df()

    @st.cache_data(ttl=3600)
    def load_state_crime_rates(_self, where):
        return _self.db.execute(f"""
            SELECT l.state_code, l.state_name,
                   COUNT(DISTINCT f.incident_key) AS incident_count,
                   AVG(dem.total_population) AS population,
                   CASE WHEN AVG(dem.total_population) > 0
                        THEN COUNT(DISTINCT f.incident_key)::FLOAT / AVG(dem.total_population) * 100000
                        ELSE 0 END AS crime_rate_per_100k
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT  JOIN dim_demographics dem
                ON l.state_code = dem.state_code AND d.year = dem.year AND dem.county_code IS NULL
            {where}
            GROUP BY l.state_code, l.state_name
            ORDER BY crime_rate_per_100k DESC
        """).df()

    def render_kpis(self, d):
        c1, c2, c3, c4 = st.columns(4)
        with c1: st.metric("Incidents", f"{d['total_incidents']:,}")
        with c2: st.metric("Clearance rate", f"{d['clearance_rate']:.1f}%")
        with c3: st.metric("High-severity share",
                           f"{d['high_severity_share']:.1f}%",
                           f"{d['high_severity_count']:,} incidents")
        with c4:
            loss_b = d["total_property_loss"] / 1_000_000_000
            st.metric("Property loss", f"${loss_b:.1f}B",
                      f"${d['avg_property_loss']:,.0f} / incident")

    def render_monthly_trends(self, df):
        if df.empty:
            st.warning("No data for selected filters.")
            return
        fig = px.line(df, x="year_month", y="incident_count",
                      labels={"year_month": "Month", "incident_count": "Incidents"})
        fig.update_traces(line_color="#3B82F6", line_width=2)
        fig.update_layout(title="Monthly Incidents", height=380, hovermode="x unified")
        st.plotly_chart(fig, use_container_width=True)

    def render_top_offenses(self, df):
        if df.empty:
            st.warning("No data for selected filters.")
            return
        fig = px.bar(df, x="incident_count", y="offense_category", orientation="h",
                     labels={"incident_count": "Incidents", "offense_category": "Offense"},
                     color="incident_count", color_continuous_scale=["#1E3A5F", "#3B82F6"])
        fig.update_layout(title="Top 10 Offense Categories", height=420,
                          yaxis={"categoryorder": "total ascending"},
                          showlegend=False, coloraxis_showscale=False)
        st.plotly_chart(fig, use_container_width=True)

    def render_state_map(self, df):
        if df.empty:
            st.warning("No data for selected filters.")
            return
        fig = px.choropleth(
            df, locations="state_code", locationmode="USA-states",
            color="crime_rate_per_100k", scope="usa",
            color_continuous_scale=SEQ_RED,
            labels={"crime_rate_per_100k": "Rate per 100k"},
        )
        fig.update_layout(title="Crime Rate per 100,000 Population", height=480,
                          geo=dict(bgcolor="rgba(0,0,0,0)", lakecolor="#0F172A",
                                   landcolor="#1E293B", subunitcolor="#334155"))
        st.plotly_chart(fig, use_container_width=True)

    def render_state_rankings(self, df):
        if df.empty:
            st.warning("No state ranking data available.")
            return
        top_states = df.sort_values("crime_rate_per_100k", ascending=False).head(12)
        fig = px.bar(
            top_states,
            x="crime_rate_per_100k",
            y="state_name",
            orientation="h",
            color="incident_count",
            title="Highest State Crime Rates",
            labels={
                "crime_rate_per_100k": "Incidents per 100k residents",
                "state_name": "State",
                "incident_count": "Incidents",
            },
            color_continuous_scale=["#1E3A5F", "#EF4444"],
        )
        fig.update_layout(height=430, yaxis={"categoryorder": "total ascending"},
                          coloraxis_showscale=False)
        st.plotly_chart(fig, use_container_width=True)

    def run(self):
        apply_theme()
        st.title("Crime Overview")
        st.markdown(
            '<p style="color:#64748B;font-size:0.875rem;margin-top:-0.5rem;margin-bottom:1.5rem">'
            "Key metrics, trends, and geographic distribution</p>",
            unsafe_allow_html=True,
        )

        filters = render_global_filters(self.db)
        where   = self.build_where_clause(filters)

        with st.spinner("Loadingâ€¦"):
            kpis         = self.load_kpi_data(where)
            monthly      = self.load_monthly_trends(where)
            top_offenses = self.load_top_offenses(where)
            state_rates  = self.load_state_crime_rates(where)

        self.render_kpis(kpis)
        st.markdown("---")

        col1, col2 = st.columns(2)
        with col1:  self.render_monthly_trends(monthly)
        with col2:  self.render_top_offenses(top_offenses)

        st.markdown("---")
        self.render_state_map(state_rates)

        self.render_state_rankings(state_rates)


def main():
    CrimeOverviewDashboard().run()


if __name__ == "__main__":
    main()
