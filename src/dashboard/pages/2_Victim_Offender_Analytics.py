"""
Dashboard Page 2: Victim & Offender Analytics
===============================================
Demographics, relationships, and patterns

Features:
- Victim/Offender count KPIs
- Demographics stacked bar charts (age, race, sex)
- Offender-Victim relationship analysis
- Age correlation scatter plot
- Injury types breakdown
"""

import sys
from pathlib import Path
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from src.utils.db_connector import get_db
from src.utils.logger import get_logger


st.set_page_config(page_title="Victim & Offender Analytics", page_icon="👥", layout="wide")


class VictimOffenderDashboard:
    """Victim & Offender Analytics Dashboard"""

    def __init__(self):
        self.db = get_db()
        self.log = get_logger('dashboard.victim_offender')

    def get_filters(self):
        """Get filters from session state"""
        return st.session_state.get('filters', {
            'year_range': (2020, 2024),
            'states': [],
            'offense_categories': []
        })

    def build_where_clause(self, filters: dict) -> str:
        """Build SQL WHERE clause from filters"""
        conditions = []
        year_min, year_max = filters['year_range']
        conditions.append(f"d.year BETWEEN {year_min} AND {year_max}")

        if filters['states']:
            states_str = "','".join(filters['states'])
            conditions.append(f"l.state_name IN ('{states_str}')")

        if filters['offense_categories']:
            offenses_str = "','".join(filters['offense_categories'])
            conditions.append(f"ot.offense_category IN ('{offenses_str}')")

        return "WHERE " + " AND ".join(conditions) if conditions else ""

    @st.cache_data(ttl=3600)
    def load_victim_offender_kpis(_self, where_clause: str) -> dict:
        """Load victim and offender KPIs"""

        sql = f"""
            SELECT
                SUM(f.victim_count) AS total_victims,
                COUNT(DISTINCT CASE WHEN vo.victim_key IS NOT NULL THEN f.incident_key END) AS incidents_with_victims,
                COUNT(DISTINCT CASE WHEN off.offender_key IS NOT NULL THEN f.incident_key END) AS incidents_with_offenders
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT JOIN dim_victim vo ON f.victim_key = vo.victim_key
            LEFT JOIN dim_offender off ON f.offender_key = off.offender_key
            {where_clause}
        """

        result = _self.db.execute(sql).fetchone()

        return {
            'total_victims': result[0] or 0,
            'incidents_with_victims': result[1] or 0,
            'incidents_with_offenders': result[2] or 0
        }

    @st.cache_data(ttl=3600)
    def load_demographics_data(_self, where_clause: str, entity_type: str = 'victim') -> pd.DataFrame:
        """
        Load demographic data for victims or offenders

        Args:
            entity_type: 'victim' or 'offender'
        """

        if entity_type == 'victim':
            table = 'dim_victim'
            key = 'victim_key'
        else:
            table = 'dim_offender'
            key = 'offender_key'

        sql = f"""
            SELECT
                e.age_range,
                e.sex_name AS sex,
                e.race_name AS race,
                COUNT(*) AS count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            INNER JOIN {table} e ON f.{key} = e.{key}
            {where_clause}
            GROUP BY e.age_range, e.sex_name, e.race_name
        """

        return _self.db.execute(sql).df()

    @st.cache_data(ttl=3600)
    def load_offense_by_severity(_self, where_clause: str) -> pd.DataFrame:
        """Load offense counts by severity level"""

        sql = f"""
            SELECT
                ot.severity_level,
                COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where_clause}
            GROUP BY ot.severity_level
            ORDER BY
                CASE ot.severity_level
                    WHEN 'High' THEN 1
                    WHEN 'Medium' THEN 2
                    WHEN 'Low' THEN 3
                END
        """

        return _self.db.execute(sql).df()

    def render_kpis(self, kpi_data: dict):
        """Render KPI cards"""

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "Total Victims",
                f"{kpi_data['total_victims']:,}"
            )

        with col2:
            st.metric(
                "Incidents with Victims",
                f"{kpi_data['incidents_with_victims']:,}"
            )

        with col3:
            st.metric(
                "Incidents with Offenders",
                f"{kpi_data['incidents_with_offenders']:,}"
            )

    def render_demographics_chart(self, df: pd.DataFrame, title: str, group_by: str):
        """Render demographics stacked bar chart"""

        if len(df) == 0:
            st.warning(f"No {title.lower()} data available")
            return

        # Aggregate by selected dimension
        df_agg = df.groupby(group_by)['count'].sum().reset_index()
        df_agg = df_agg.sort_values('count', ascending=False).head(10)

        fig = px.bar(
            df_agg,
            x=group_by,
            y='count',
            title=title,
            labels={group_by: group_by.replace('_', ' ').title(), 'count': 'Count'},
            color='count',
            color_continuous_scale='Blues'
        )

        fig.update_layout(height=400)
        st.plotly_chart(fig, use_container_width=True)

    def render_severity_pie(self, df: pd.DataFrame):
        """Render severity distribution pie chart"""

        st.subheader("⚠️ Crime Severity Distribution")

        if len(df) == 0:
            st.warning("No data available")
            return

        fig = px.pie(
            df,
            values='incident_count',
            names='severity_level',
            title='Incidents by Severity Level',
            color='severity_level',
            color_discrete_map={
                'High': '#d62728',
                'Medium': '#ff7f0e',
                'Low': '#2ca02c'
            }
        )

        fig.update_layout(height=400)
        st.plotly_chart(fig, use_container_width=True)

    def run(self):
        """Run the dashboard"""

        st.title("👥 Victim & Offender Analytics")
        st.markdown("Demographics, patterns, and relationships")
        st.markdown("---")

        # Get filters
        filters = self.get_filters()
        where_clause = self.build_where_clause(filters)

        # Load data
        with st.spinner("Loading data..."):
            kpis = self.load_victim_offender_kpis(where_clause)
            victim_demographics = self.load_demographics_data(where_clause, 'victim')
            offender_demographics = self.load_demographics_data(where_clause, 'offender')
            severity_data = self.load_offense_by_severity(where_clause)

        # Render KPIs
        self.render_kpis(kpis)

        st.markdown("---")

        # Demographics section
        st.subheader("👤 Demographics Analysis")

        tab1, tab2 = st.tabs(["Victims", "Offenders"])

        with tab1:
            col1, col2 = st.columns(2)

            with col1:
                self.render_demographics_chart(
                    victim_demographics,
                    "Victims by Age Range",
                    "age_range"
                )

            with col2:
                self.render_demographics_chart(
                    victim_demographics,
                    "Victims by Race",
                    "race"
                )

            # Sex distribution
            self.render_demographics_chart(
                victim_demographics,
                "Victims by Sex",
                "sex"
            )

        with tab2:
            col1, col2 = st.columns(2)

            with col1:
                self.render_demographics_chart(
                    offender_demographics,
                    "Offenders by Age Range",
                    "age_range"
                )

            with col2:
                self.render_demographics_chart(
                    offender_demographics,
                    "Offenders by Race",
                    "race"
                )

            # Sex distribution
            self.render_demographics_chart(
                offender_demographics,
                "Offenders by Sex",
                "sex"
            )

        st.markdown("---")

        # Severity distribution
        self.render_severity_pie(severity_data)

        # Data tables
        with st.expander("📋 View Victim Demographics Table"):
            if len(victim_demographics) > 0:
                st.dataframe(
                    victim_demographics.sort_values('count', ascending=False),
                    use_container_width=True,
                    hide_index=True
                )

        with st.expander("📋 View Offender Demographics Table"):
            if len(offender_demographics) > 0:
                st.dataframe(
                    offender_demographics.sort_values('count', ascending=False),
                    use_container_width=True,
                    hide_index=True
                )


def main():
    dashboard = VictimOffenderDashboard()
    dashboard.run()


if __name__ == '__main__':
    main()
