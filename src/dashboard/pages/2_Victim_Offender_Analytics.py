"""
Page 2 â€” Victim & Offender Analytics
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
from src.dashboard.theme import apply_theme, CAT_COLORS

st.set_page_config(page_title="Victim & Offender Analytics", layout="wide")


class VictimOffenderDashboard:

    UNKNOWN_LABELS = {"", "Unknown", "Not Specified", "Not Reported", "Not Available", "N/A", "None"}
    AGE_ORDER = ["Under 18", "18-24", "25-34", "35-44", "45-54", "55-64", "65+"]

    def __init__(self):
        self.db  = get_db()
        self.log = get_logger("dashboard.victim_offender")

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
        return "WHERE " + " AND ".join(conds)

    @st.cache_data(ttl=3600)
    def load_kpis(_self, where):
        def top(table, key, col):
            sql = f"""
                WITH demo AS (
                    SELECT e.{col} AS label
                    FROM fact_crime_incidents f
                    INNER JOIN dim_date d         ON f.date_key         = d.date_key
                    INNER JOIN dim_location l     ON f.location_key     = l.location_key
                    INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
                    INNER JOIN {table} e ON f.{key} = e.{key}
                    {where}
                ),
                known AS (SELECT label FROM demo WHERE label IS NOT NULL AND TRIM(label)<>'' AND label<>'Unknown'),
                ranked AS (SELECT label, COUNT(*) cnt FROM known GROUP BY label ORDER BY cnt DESC LIMIT 1)
                SELECT COALESCE(r.label,'N/A'), COALESCE(r.cnt,0),
                       COALESCE((SELECT COUNT(*) FROM known),0)
                FROM (SELECT 1) s LEFT JOIN ranked r ON TRUE
            """
            lbl, cnt, tot = _self.db.execute(sql).fetchone()
            return lbl, cnt, (cnt/tot*100 if tot else 0)

        v_age,  v_age_n,  v_age_pct  = top("dim_victim",   "victim_key",   "age_range")
        v_race, v_race_n, v_race_pct = top("dim_victim",   "victim_key",   "race_name")
        o_sex,  o_sex_n,  o_sex_pct  = top("dim_offender", "offender_key", "sex_name")

        cov = _self.db.execute(f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN off.sex_name IS NOT NULL AND off.sex_name<>'Unknown' THEN 1 ELSE 0 END)
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT  JOIN dim_offender off   ON f.offender_key     = off.offender_key
            {where}
        """).fetchone()

        return dict(
            top_victim_age=v_age, top_victim_age_share=v_age_pct,
            top_victim_race=v_race, top_victim_race_share=v_race_pct,
            top_offender_sex=o_sex, top_offender_sex_share=o_sex_pct,
            known_offender_sex_share=(cov[1]/cov[0]*100 if cov[0] else 0),
        )

    @st.cache_data(ttl=3600)
    def load_demographics(_self, where, entity="victim"):
        tbl = "dim_victim" if entity == "victim" else "dim_offender"
        key = "victim_key" if entity == "victim" else "offender_key"
        return _self.db.execute(f"""
            SELECT e.age_range, e.sex_name AS sex, e.race_name AS race, COUNT(*) AS count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            INNER JOIN {tbl} e ON f.{key} = e.{key}
            {where}
            GROUP BY e.age_range, e.sex_name, e.race_name
        """).df()

    @st.cache_data(ttl=3600)
    def load_severity(_self, where):
        return _self.db.execute(f"""
            SELECT ot.severity_level, COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d         ON f.date_key         = d.date_key
            INNER JOIN dim_location l     ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where}
            GROUP BY ot.severity_level
            ORDER BY CASE ot.severity_level WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END
        """).df()

    def _bar(self, df, col, title):
        if df.empty:
            st.warning("No data.")
            return
        agg = (
            df[df[col].notna()]
            .groupby(col, as_index=False)["count"]
            .sum()
            .sort_values("count", ascending=False)
            .head(10)
        )
        agg[col] = agg[col].replace("", "Unknown")
        fig = px.bar(agg, x=col, y="count",
                     labels={col: col.replace("_", " ").title(), "count": "Records"},
                     color="count", color_continuous_scale=["#1E3A5F", "#3B82F6"])
        fig.update_layout(title=title, height=360, showlegend=False, coloraxis_showscale=False)
        st.plotly_chart(fig, use_container_width=True)

    def _donut(self, df, col, title):
        if df.empty:
            st.warning("No data.")
            return
        agg = (
            df[df[col].notna()]
            .groupby(col, as_index=False)["count"]
            .sum()
            .sort_values("count", ascending=False)
        )
        agg[col] = agg[col].replace("", "Unknown")
        fig = px.pie(
            agg,
            values="count",
            names=col,
            hole=0.48,
            title=title,
            color_discrete_sequence=CAT_COLORS,
        )
        fig.update_traces(
            textinfo="label+percent",
            textposition="inside",
            hovertemplate="<b>%{label}</b><br>Records: %{value:,}<br>Share: %{percent}<extra></extra>",
        )
        fig.update_layout(height=390, legend=dict(orientation="h", y=-0.15))
        st.plotly_chart(fig, use_container_width=True)

    def _heatmap(self, df, title):
        if df.empty:
            st.warning("No data.")
            return

        clean = df.assign(
            age_range=df["age_range"].fillna("Unknown").replace("", "Unknown"),
            race=df["race"].fillna("Unknown").replace("", "Unknown"),
        )
        total_records = clean["count"].sum()
        known = clean[
            ~clean["age_range"].isin(self.UNKNOWN_LABELS)
            & ~clean["race"].isin(self.UNKNOWN_LABELS)
        ]
        known_records = known["count"].sum()

        if known.empty:
            st.info("No known age/race combinations available for this filter selection.")
            return

        piv = known.groupby(["age_range", "race"], as_index=False)["count"].sum()
        top_races = piv.groupby("race")["count"].sum().sort_values(ascending=False).head(6).index
        piv = piv[piv["race"].isin(top_races)]
        matrix = piv.pivot(index="age_range", columns="race", values="count").fillna(0)
        ordered_ages = [age for age in self.AGE_ORDER if age in matrix.index]
        ordered_ages += [age for age in matrix.index if age not in ordered_ages]
        matrix = matrix.loc[ordered_ages]
        zmax = float(matrix.stack().quantile(0.95)) if not matrix.empty else 1.0
        zmax = max(zmax, 1.0)

        fig = go.Figure(
            data=go.Heatmap(
                z=matrix.values,
                x=matrix.columns,
                y=matrix.index,
                colorscale=[[0, "#0F172A"], [0.55, "#3B82F6"], [1, "#EF4444"]],
                zmin=0,
                zmax=zmax,
                hovertemplate="Age: %{y}<br>Race: %{x}<br>Records: %{z:,}<extra></extra>",
            )
        )
        fig.update_layout(
            title=title,
            height=440,
            xaxis_title="Race",
            yaxis_title="Age range",
            xaxis_tickangle=-25,
            margin=dict(l=70, r=40, t=70, b=120),
        )
        st.plotly_chart(fig, use_container_width=True)
        excluded_pct = (1 - known_records / total_records) * 100 if total_records else 0
        st.caption(
            f"Known age/race combinations shown. Unknown or not specified values excluded: {excluded_pct:.1f}%."
        )

    def _combo_bar(self, df, title):
        if df.empty:
            st.warning("No data.")
            return
        combo = (
            df.assign(
                age_range=df["age_range"].fillna("Unknown").replace("", "Unknown"),
                sex=df["sex"].fillna("Unknown").replace("", "Unknown"),
                race=df["race"].fillna("Unknown").replace("", "Unknown"),
            )
            .groupby(["age_range", "sex", "race"], as_index=False)["count"]
            .sum()
            .sort_values("count", ascending=False)
            .head(12)
        )
        combo["segment"] = combo["age_range"] + " | " + combo["sex"] + " | " + combo["race"]
        fig = px.bar(
            combo,
            x="count",
            y="segment",
            orientation="h",
            color="sex",
            title=title,
            labels={"count": "Records", "segment": "Demographic segment", "sex": "Sex"},
            color_discrete_sequence=CAT_COLORS,
        )
        fig.update_layout(height=460, yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig, use_container_width=True)

    def render_kpis(self, d):
        c1, c2, c3 = st.columns(3)
        with c1: st.metric("Top victim age group",   d["top_victim_age"],
                           f"{d['top_victim_age_share']:.1f}% of known")
        with c2: st.metric("Top victim race",         d["top_victim_race"],
                           f"{d['top_victim_race_share']:.1f}% of known")
        with c3: st.metric("Top offender sex",        d["top_offender_sex"],
                           f"{d['top_offender_sex_share']:.1f}% of known")

    def render_severity(self, df):
        if df.empty:
            st.warning("No data.")
            return
        colors = {"High": "#EF4444", "Medium": "#F59E0B", "Low": "#10B981"}
        fig = px.pie(df, values="incident_count", names="severity_level",
                     color="severity_level", color_discrete_map=colors,
                     hole=0.45)
        fig.update_layout(title="Severity Distribution", height=360,
                          legend=dict(orientation="h", y=-0.1))
        fig.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(fig, use_container_width=True)

    def run(self):
        apply_theme()
        st.title("Victim & Offender Analytics")
        st.markdown(
            '<p style="color:#64748B;font-size:0.875rem;margin-top:-0.5rem;margin-bottom:1.5rem">'
            "Demographics, patterns, and severity breakdown</p>",
            unsafe_allow_html=True,
        )

        filters = render_global_filters(self.db)
        where   = self.build_where_clause(filters)

        with st.spinner("Loadingâ€¦"):
            kpis       = self.load_kpis(where)
            victim_dem = self.load_demographics(where, "victim")
            offend_dem = self.load_demographics(where, "offender")
            severity   = self.load_severity(where)

        self.render_kpis(kpis)
        st.markdown("---")

        tab1, tab2 = st.tabs(["Victims", "Offenders"])

        with tab1:
            c1, c2 = st.columns(2)
            with c1: self._bar(victim_dem, "age_range", "Victims by age range")
            with c2: self._bar(victim_dem, "race",      "Victims by race")
            c3, c4 = st.columns(2)
            with c3: self._donut(victim_dem, "sex", "Victims by sex")
            with c4: self._combo_bar(victim_dem, "Top victim demographic segments")
            self._heatmap(victim_dem, "Victim age range x race concentration")

        with tab2:
            c1, c2 = st.columns(2)
            with c1: self._bar(offend_dem, "age_range", "Offenders by age range")
            with c2: self._bar(offend_dem, "race",      "Offenders by race")
            c3, c4 = st.columns(2)
            with c3: self._donut(offend_dem, "sex", "Offenders by sex")
            with c4: self._combo_bar(offend_dem, "Top offender demographic segments")
            self._heatmap(offend_dem, "Offender age range x race concentration")

        st.markdown("---")
        self.render_severity(severity)




def main():
    VictimOffenderDashboard().run()


if __name__ == "__main__":
    main()
