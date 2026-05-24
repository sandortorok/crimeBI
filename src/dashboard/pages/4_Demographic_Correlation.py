"""
Page 4 â€” Demographic Correlation
"""

import sys
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from src.utils.db_connector import get_db
from src.utils.logger import get_logger
from src.dashboard.filters import render_global_filters
from src.dashboard.theme import apply_theme, CAT_COLORS

st.set_page_config(page_title="Demographic Correlation", layout="wide")


class DemographicCorrelationDashboard:

    def __init__(self):
        self.db  = get_db()
        self.log = get_logger("dashboard.demographic_correlation")

    def get_filters(self):
        return st.session_state.get("filters", {
            "year_range": (2020, 2024), "states": [], "offense_categories": []
        })

    @staticmethod
    def _sql_quote(v):
        return "'" + str(v).replace("'", "''") + "'"

    @staticmethod
    def region_sql():
        return """
            CASE
                WHEN l.state_code IN ('CT','ME','MA','NH','RI','VT','NJ','NY','PA') THEN 'Northeast'
                WHEN l.state_code IN ('IL','IN','MI','OH','WI','IA','KS','MN','MO','NE','ND','SD') THEN 'Midwest'
                WHEN l.state_code IN ('DE','DC','FL','GA','MD','NC','SC','VA','WV','AL','KY','MS','TN','AR','LA','OK','TX') THEN 'South'
                WHEN l.state_code IN ('AZ','CO','ID','MT','NV','NM','UT','WY','AK','CA','HI','OR','WA') THEN 'West'
                ELSE 'Other'
            END
        """

    def build_where_clause(self, f):
        conds = [f"d.year BETWEEN {int(f['year_range'][0])} AND {int(f['year_range'][1])}"]
        if f["states"]:
            conds.append("l.state_code IN (%s)" % ", ".join(self._sql_quote(s) for s in f["states"]))
        if f["offense_categories"]:
            conds.append("ot.offense_category IN (%s)" % ", ".join(self._sql_quote(c) for c in f["offense_categories"]))
        return "WHERE " + " AND ".join(conds)

    @st.cache_data(ttl=3600)
    def load_state_metrics(_self, where):
        return _self.db.execute(f"""
            SELECT
                l.state_code, l.state_name,
                {_self.region_sql()} AS region,
                COUNT(DISTINCT f.incident_id)                              AS incident_count,
                SUM(f.offense_count)                                        AS offense_count,
                SUM(f.victim_count)                                         AS victim_count,
                SUM(CASE WHEN f.is_cleared THEN 1 ELSE 0 END)               AS cleared_rows,
                SUM(CASE WHEN ot.severity_level='High' THEN 1 ELSE 0 END)   AS high_severity_count,
                AVG(dem.total_population)                                   AS population,
                AVG(dem.median_household_income)                            AS median_income,
                AVG(dem.unemployment_rate)                                  AS unemployment_rate,
                AVG(dem.bachelors_degree_rate)                              AS education_rate,
                CASE WHEN AVG(dem.total_population)>0
                     THEN COUNT(DISTINCT f.incident_id)::DOUBLE / AVG(dem.total_population) * 100000
                     ELSE NULL END                                          AS crime_rate_per_100k,
                CASE WHEN COUNT(DISTINCT f.incident_id)>0
                     THEN SUM(CASE WHEN ot.severity_level='High' THEN 1 ELSE 0 END)::DOUBLE
                          / COUNT(DISTINCT f.incident_id) * 100
                     ELSE NULL END                                          AS high_severity_pct,
                CASE WHEN COUNT(*)>0
                     THEN SUM(CASE WHEN f.is_cleared THEN 1 ELSE 0 END)::DOUBLE / COUNT(*) * 100
                     ELSE NULL END                                          AS clearance_rate_pct
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT  JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key
            {where}
            GROUP BY l.state_code, l.state_name, region
            HAVING AVG(dem.total_population) IS NOT NULL
            ORDER BY crime_rate_per_100k DESC
        """).df()

    @st.cache_data(ttl=3600)
    def load_drilldown(_self, where, state_code):
        extra = f"{where} AND l.state_code = {_self._sql_quote(state_code)}"
        return _self.db.execute(f"""
            SELECT ot.offense_category, ot.severity_level,
                   COUNT(DISTINCT f.incident_id)  AS incident_count,
                   SUM(f.offense_count)            AS offense_count,
                   SUM(f.victim_count)             AS victim_count,
                   SUM(f.property_loss_amount)     AS property_loss,
                   ROUND(100.0 * COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_id END)
                       / NULLIF(COUNT(DISTINCT f.incident_id),0), 2) AS clearance_rate_pct
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {extra}
            GROUP BY ot.offense_category, ot.severity_level
            ORDER BY incident_count DESC
        """).df()

    @staticmethod
    def render_kpis(df):
        c1, c2, c3, c4 = st.columns(4)
        if df.empty:
            for c in [c1,c2,c3,c4]:
                with c: st.metric("â€”", "N/A")
            return
        top  = df.sort_values("crime_rate_per_100k", ascending=False).iloc[0]
        corr = df[["median_income","crime_rate_per_100k"]].dropna().corr().iloc[0,1]
        with c1: st.metric("Highest crime-rate state", top["state_name"],
                           f"{top['crime_rate_per_100k']:,.1f} / 100k")
        with c2: st.metric("Income vs crime corr.",
                           f"{corr:+.2f}" if pd.notna(corr) else "N/A")
        with c3: st.metric("Avg high-severity share", f"{df['high_severity_pct'].mean():.1f}%")
        with c4: st.metric("Avg clearance rate",      f"{df['clearance_rate_pct'].mean():.1f}%")

    @staticmethod
    def scatter(df, x, y, title, x_lbl, y_lbl):
        if df.empty:
            st.warning("No data.")
            return
        fig = px.scatter(df, x=x, y=y, size="incident_count", color="region",
                         hover_name="state_name",
                         hover_data={"state_code":True,"incident_count":":,",
                                     x:":,.2f", y:":,.2f"},
                         labels={x: x_lbl, y: y_lbl, "region": "Region"},
                         color_discrete_sequence=["#3B82F6","#10B981","#F59E0B","#EF4444"])
        fig.update_layout(title=title, height=400)
        st.plotly_chart(fig, use_container_width=True)

    @staticmethod
    def render_region_bars(df):
        if df.empty:
            st.warning("No data.")
            return
        rdf = (df.groupby("region", as_index=False)
                 .agg(incident_count=("incident_count","sum"),
                      crime_rate_per_100k=("crime_rate_per_100k","mean"),
                      median_income=("median_income","mean"))
                 .sort_values("crime_rate_per_100k", ascending=False))
        fig = px.bar(rdf, x="region", y="crime_rate_per_100k",
                     color="median_income", text="incident_count",
                     labels={"region":"Region","crime_rate_per_100k":"Avg crime rate / 100k",
                             "median_income":"Median income","incident_count":"Incidents"},
                     color_continuous_scale=["#1E3A5F","#3B82F6"])
        fig.update_traces(texttemplate="%{text:,}", textposition="outside")
        fig.update_layout(title="Crime Rate by Region", height=400,
                          coloraxis_showscale=False)
        st.plotly_chart(fig, use_container_width=True)

    @staticmethod
    def render_state_drilldown_graphs(drilldown, state_label):
        if drilldown.empty:
            st.warning("No drill-down data available for the selected state.")
            return

        top_offenses = drilldown.sort_values("incident_count", ascending=False).head(10)
        loss_df = (
            drilldown[drilldown["property_loss"].fillna(0) > 0]
            .sort_values("property_loss", ascending=False)
            .head(10)
        )
        severity_df = (
            drilldown.groupby("severity_level", as_index=False)
            .agg(incident_count=("incident_count", "sum"))
            .sort_values("incident_count", ascending=False)
        )

        total_incidents = drilldown["incident_count"].sum()
        total_loss_b = drilldown["property_loss"].sum() / 1_000_000_000
        top_category = top_offenses.iloc[0]["offense_category"] if len(top_offenses) else "N/A"
        avg_clearance = (
            (drilldown["clearance_rate_pct"] * drilldown["incident_count"]).sum()
            / total_incidents
            if total_incidents else 0
        )

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            st.metric("Selected state", state_label)
        with k2:
            st.metric("Top category", top_category)
        with k3:
            st.metric("Property loss", f"${total_loss_b:.2f}B")
        with k4:
            st.metric("Weighted clearance", f"{avg_clearance:.1f}%")

        c1, c2 = st.columns(2)
        with c1:
            fig = px.bar(
                top_offenses,
                x="incident_count",
                y="offense_category",
                color="severity_level",
                orientation="h",
                title=f"Top Offense Categories - {state_label}",
                labels={
                    "incident_count": "Unique incidents",
                    "offense_category": "Offense category",
                    "severity_level": "Severity",
                },
                color_discrete_sequence=CAT_COLORS,
            )
            fig.update_layout(height=430, yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig, use_container_width=True)

        with c2:
            if loss_df.empty:
                st.info("No property loss values for this state/filter selection.")
            else:
                fig = px.bar(
                    loss_df,
                    x="property_loss",
                    y="offense_category",
                    orientation="h",
                    title=f"Property Loss Drivers - {state_label}",
                    labels={
                        "property_loss": "Property loss ($)",
                        "offense_category": "Offense category",
                    },
                    color="property_loss",
                    color_continuous_scale=["#1E3A5F", "#EF4444"],
                )
                fig.update_layout(height=430, yaxis={"categoryorder": "total ascending"},
                                  coloraxis_showscale=False)
                st.plotly_chart(fig, use_container_width=True)

        c3, c4 = st.columns(2)
        with c3:
            fig = px.pie(
                severity_df,
                values="incident_count",
                names="severity_level",
                title=f"Severity Mix - {state_label}",
                color="severity_level",
                color_discrete_sequence=CAT_COLORS,
            )
            fig.update_traces(
                textinfo="label+percent",
                textposition="inside",
                hovertemplate="<b>%{label}</b><br>Incidents: %{value:,}<br>Share: %{percent}<extra></extra>",
            )
            fig.update_layout(height=390)
            st.plotly_chart(fig, use_container_width=True)

        with c4:
            fig = px.scatter(
                drilldown,
                x="incident_count",
                y="clearance_rate_pct",
                size="victim_count",
                color="severity_level",
                hover_name="offense_category",
                title=f"Clearance vs Volume - {state_label}",
                labels={
                    "incident_count": "Unique incidents",
                    "clearance_rate_pct": "Clearance rate (%)",
                    "victim_count": "Victim count",
                    "severity_level": "Severity",
                },
                color_discrete_sequence=CAT_COLORS,
            )
            fig.update_layout(height=390)
            st.plotly_chart(fig, use_container_width=True)

    def run(self):
        apply_theme()
        st.title("Demographic Correlation")
        st.markdown(
            '<p style="color:#64748B;font-size:0.875rem;margin-top:-0.5rem;margin-bottom:1.5rem">'
            "State-level links between Census indicators and crime patterns</p>",
            unsafe_allow_html=True,
        )

        filters = render_global_filters(self.db)
        where   = self.build_where_clause(filters)

        with st.spinner("Loadingâ€¦"):
            metrics = self.load_state_metrics(where)

        self.render_kpis(metrics)
        st.markdown("---")

        c1, c2 = st.columns(2)
        with c1: self.scatter(metrics, "median_income", "crime_rate_per_100k",
                              "Median Income vs Crime Rate",
                              "Median household income", "Crime rate per 100k")
        with c2: self.scatter(metrics, "unemployment_rate", "high_severity_pct",
                              "Unemployment vs High-Severity Share",
                              "Unemployment rate", "High-severity incidents (%)")

        c3, c4 = st.columns(2)
        with c3: self.scatter(metrics, "education_rate", "clearance_rate_pct",
                              "Education Rate vs Clearance Rate",
                              "Bachelor's degree rate", "Clearance rate (%)")
        with c4: self.render_region_bars(metrics)

        st.markdown("---")
        st.markdown('<p class="section-header">State Drill-Down</p>', unsafe_allow_html=True)

        if metrics.empty:
            st.warning("No state data available.")
            return

        options  = {f"{r.state_name} ({r.state_code})": r.state_code
                    for r in metrics.itertuples(index=False)}
        selected = st.selectbox("Select state", list(options.keys()))

        with st.spinner("Loadingâ€¦"):
            drilldown = self.load_drilldown(where, options[selected])

        self.render_state_drilldown_graphs(drilldown, selected)


def main():
    DemographicCorrelationDashboard().run()


if __name__ == "__main__":
    main()
