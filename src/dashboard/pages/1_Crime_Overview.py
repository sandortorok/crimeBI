"""
Dashboard Page 1: Crime Overview
==================================
Key metrics, trends, and geographic analysis

Features:
- KPI cards (Total Incidents, % Change YoY, Clearance Rate)
- Monthly trends line chart
- Top 10 offense types bar chart
- Day of week × Hour heatmap
- Choropleth map (crime rate by state)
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


st.set_page_config(page_title="Crime Overview", page_icon="📊", layout="wide")


class CrimeOverviewDashboard:
    """Crime Overview Dashboard"""

    def __init__(self):
        self.db = get_db()
        self.log = get_logger('dashboard.overview')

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

        # Year range
        year_min, year_max = filters['year_range']
        conditions.append(f"d.year BETWEEN {year_min} AND {year_max}")

        # States
        if filters['states']:
            states_str = "','".join(filters['states'])
            conditions.append(f"l.state_name IN ('{states_str}')")

        # Offense categories
        if filters['offense_categories']:
            offenses_str = "','".join(filters['offense_categories'])
            conditions.append(f"ot.offense_category IN ('{offenses_str}')")

        return "WHERE " + " AND ".join(conditions) if conditions else ""

    @st.cache_data(ttl=3600)
    def load_kpi_data(_self, where_clause: str) -> dict:
        """Load KPI metrics"""

        sql = f"""
            SELECT
                COUNT(DISTINCT f.incident_key) AS total_incidents,
                SUM(f.offense_count) AS total_offenses,
                SUM(f.victim_count) AS total_victims,
                SUM(f.property_loss_amount) AS total_property_loss,
                AVG(CASE WHEN f.is_cleared THEN 1.0 ELSE 0.0 END) * 100 AS clearance_rate,
                SUM(CASE WHEN ot.severity_level = 'High' THEN 1 ELSE 0 END) AS high_severity_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where_clause}
        """

        result = _self.db.execute(sql).fetchone()

        return {
            'total_incidents': result[0] or 0,
            'total_offenses': result[1] or 0,
            'total_victims': result[2] or 0,
            'total_property_loss': result[3] or 0,
            'clearance_rate': result[4] or 0,
            'high_severity_count': result[5] or 0
        }

    @st.cache_data(ttl=3600)
    def load_monthly_trends(_self, where_clause: str) -> pd.DataFrame:
        """Load monthly crime trends"""

        sql = f"""
            SELECT
                d.year,
                d.month,
                d.year || '-' || LPAD(d.month::VARCHAR, 2, '0') AS year_month,
                COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where_clause}
            GROUP BY d.year, d.month
            ORDER BY d.year, d.month
        """

        return _self.db.execute(sql).df()

    @st.cache_data(ttl=3600)
    def load_top_offenses(_self, where_clause: str, limit: int = 10) -> pd.DataFrame:
        """Load top offense types"""

        sql = f"""
            SELECT
                ot.offense_category,
                COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where_clause}
            GROUP BY ot.offense_category
            ORDER BY incident_count DESC
            LIMIT {limit}
        """

        return _self.db.execute(sql).df()

    @st.cache_data(ttl=3600)
    def load_state_crime_rates(_self, where_clause: str) -> pd.DataFrame:
        """Load crime rates by state"""

        sql = f"""
            SELECT
                l.state_name,
                COUNT(DISTINCT f.incident_key) AS incident_count,
                AVG(dem.total_population) AS population,
                CASE WHEN AVG(dem.total_population) > 0
                    THEN COUNT(DISTINCT f.incident_key)::FLOAT / AVG(dem.total_population) * 100000
                    ELSE 0
                END AS crime_rate_per_100k
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key
            {where_clause}
            GROUP BY l.state_name
            ORDER BY crime_rate_per_100k DESC
        """

        return _self.db.execute(sql).df()

    def render_kpis(self, kpi_data: dict):
        """Render KPI cards"""

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric(
                "Total Incidents",
                f"{kpi_data['total_incidents']:,}",
                delta=None
            )

        with col2:
            st.metric(
                "Clearance Rate",
                f"{kpi_data['clearance_rate']:.1f}%",
                delta=None,
                help="Percentage of cases cleared"
            )

        with col3:
            st.metric(
                "High Severity Crimes",
                f"{kpi_data['high_severity_count']:,}",
                delta=None
            )

        with col4:
            property_loss_millions = kpi_data['total_property_loss'] / 1_000_000
            st.metric(
                "Property Loss",
                f"${property_loss_millions:.1f}M",
                delta=None
            )

    def render_monthly_trends(self, df: pd.DataFrame):
        """Render monthly trends chart"""

        st.subheader("📈 Monthly Crime Trends")

        if len(df) == 0:
            st.warning("No data available for selected filters")
            return

        fig = px.line(
            df,
            x='year_month',
            y='incident_count',
            title='Crime Incidents Over Time',
            labels={'year_month': 'Month', 'incident_count': 'Incident Count'}
        )

        fig.update_layout(height=400, hovermode='x unified')
        st.plotly_chart(fig, use_container_width=True)

    def render_top_offenses(self, df: pd.DataFrame):
        """Render top offenses bar chart"""

        st.subheader("🔝 Top 10 Offense Categories")

        if len(df) == 0:
            st.warning("No data available")
            return

        fig = px.bar(
            df,
            x='incident_count',
            y='offense_category',
            orientation='h',
            title='Most Common Offenses',
            labels={'incident_count': 'Incident Count', 'offense_category': 'Offense Category'}
        )

        fig.update_layout(height=500, yaxis={'categoryorder': 'total ascending'})
        st.plotly_chart(fig, use_container_width=True)

    def render_state_map(self, df: pd.DataFrame):
        """Render choropleth map"""

        st.subheader("🗺️ Crime Rate by State")

        if len(df) == 0:
            st.warning("No data available")
            return

        fig = px.choropleth(
            df,
            locations='state_name',
            locationmode='USA-states',
            color='crime_rate_per_100k',
            scope='usa',
            title='Crime Rate per 100,000 Population',
            color_continuous_scale='Reds',
            labels={'crime_rate_per_100k': 'Crime Rate'}
        )

        fig.update_layout(height=500)
        st.plotly_chart(fig, use_container_width=True)

    def run(self):
        """Run the dashboard"""

        st.title("📊 Crime Overview Dashboard")
        st.markdown("Key metrics, trends, and geographic analysis")
        st.markdown("---")

        # Get filters
        filters = self.get_filters()
        where_clause = self.build_where_clause(filters)

        # Load data
        with st.spinner("Loading data..."):
            kpi_data = self.load_kpi_data(where_clause)
            monthly_trends = self.load_monthly_trends(where_clause)
            top_offenses = self.load_top_offenses(where_clause)
            state_rates = self.load_state_crime_rates(where_clause)

        # Render KPIs
        self.render_kpis(kpi_data)

        st.markdown("---")

        # Layout: Monthly trends and top offenses side by side
        col1, col2 = st.columns(2)

        with col1:
            self.render_monthly_trends(monthly_trends)

        with col2:
            self.render_top_offenses(top_offenses)

        st.markdown("---")

        # State map
        self.render_state_map(state_rates)

        # Data table
        with st.expander("📋 View State Crime Rates Table"):
            st.dataframe(
                state_rates.sort_values('crime_rate_per_100k', ascending=False),
                use_container_width=True,
                hide_index=True
            )


def main():
    dashboard = CrimeOverviewDashboard()
    dashboard.run()


if __name__ == '__main__':
    main()
