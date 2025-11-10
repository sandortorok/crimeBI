"""
USA Crime Intelligence Platform - Streamlit Dashboard
======================================================
Main application entry point

Features:
- Multi-page dashboard
- Interactive visualizations
- Real-time filtering
- KPI monitoring
"""

import sys
from pathlib import Path
import streamlit as st

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / 'src'))

from utils.config_loader import get_config
from utils.logger import get_logger
from utils.db_connector import get_db


# Page configuration
st.set_page_config(
    page_title="USA Crime Intelligence Platform",
    page_icon="🚨",
    layout="wide",
    initial_sidebar_state="expanded"
)


class DashboardApp:
    """Main dashboard application"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('dashboard')
        self.db = get_db()
        self.cache_ttl = self.config.get('dashboard.cache.ttl_seconds', 3600)

    def render_sidebar(self):
        """Render sidebar with filters"""
        st.sidebar.title("🚨 Crime Intelligence")
        st.sidebar.markdown("---")
        
        # Date range filter
        st.sidebar.subheader("📅 Date Range")
        years = self.get_available_years()
        
        if len(years) > 0:
            year_range = st.sidebar.slider(
                "Select Year Range",
                min_value=int(min(years)),
                max_value=int(max(years)),
                value=(int(min(years)), int(max(years)))
            )
        else:
            st.sidebar.warning("No data available")
            year_range = (2020, 2024)
        
        # State filter
        st.sidebar.subheader("🗺️ Location")
        states = self.get_available_states()
        selected_states = st.sidebar.multiselect(
            "Select States",
            options=states,
            default=[]
        )
        
        # Offense category filter
        st.sidebar.subheader("🔍 Crime Type")
        offense_categories = self.get_offense_categories()
        selected_offenses = st.sidebar.multiselect(
            "Select Offense Categories",
            options=offense_categories,
            default=[]
        )
        
        st.sidebar.markdown("---")
        
        # Store filters in session state
        st.session_state['filters'] = {
            'year_range': year_range,
            'states': selected_states,
            'offense_categories': selected_offenses
        }
        
        # Info section
        st.sidebar.info(
            """
            **About this Dashboard**
            
            Real-time crime analytics powered by:
            - FBI NIBRS data
            - DuckDB analytics engine
            - Streamlit + Plotly
            """
        )

    @st.cache_data(ttl=3600)
    def get_available_years(_self):
        """Get available years from database"""
        query = """
        SELECT DISTINCT year 
        FROM dim_date
        ORDER BY year
        """
        result = _self.db.execute(query).fetchall()
        return [row[0] for row in result]

    @st.cache_data(ttl=3600)
    def get_available_states(_self):
        """Get available states from database"""
        query = """
        SELECT DISTINCT state_code 
        FROM dim_location
        WHERE state_code IS NOT NULL
        ORDER BY state_code
        """
        result = _self.db.execute(query).fetchall()
        return [row[0] for row in result]

    @st.cache_data(ttl=3600)
    def get_offense_categories(_self):
        """Get offense categories"""
        query = """
        SELECT DISTINCT offense_category
        FROM dim_offense_type
        WHERE offense_category IS NOT NULL
        ORDER BY offense_category
        """
        result = _self.db.execute(query).fetchall()
        return [row[0] for row in result]

    def render_header(self):
        """Render main page header"""
        st.title("🚨 USA Crime Intelligence Platform")
        st.markdown("**Real-time analytics and insights from FBI NIBRS data**")
        st.markdown("---")

    def render_footer(self):
        """Render footer"""
        st.markdown("---")
        st.markdown(
            """
            <div style='text-align: center; color: #666; padding: 20px;'>
                <p>© 2024 USA Crime Intelligence Platform | Data: FBI NIBRS</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    def run(self):
        """Run the dashboard"""
        # Render sidebar
        self.render_sidebar()
        
        # Render main content
        self.render_header()
        
        st.markdown("""
        ### 📊 Welcome to the Crime Intelligence Dashboard
        
        Select a page from the sidebar to explore:
        
        - **📊 Crime Overview**: Key metrics, trends, and geographic analysis
        - **👥 Victim & Offender Analytics**: Demographics and relationship patterns
        - **🔮 Predictive Analytics**: Forecasting and risk prediction
        """)
        
        # Quick stats
        st.markdown("### 🔢 Quick Stats")
        
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            total_incidents = self.db.execute("SELECT COUNT(*) FROM fact_crime_incidents").fetchone()[0]
            st.metric("Total Incidents", f"{total_incidents:,}")
        
        with col2:
            locations = self.db.execute("SELECT COUNT(DISTINCT location_key) FROM fact_crime_incidents").fetchone()[0]
            st.metric("Unique Locations", f"{locations:,}")
        
        with col3:
            years_count = self.db.execute("SELECT COUNT(DISTINCT year) FROM dim_date").fetchone()[0]
            st.metric("Years of Data", years_count)
        
        with col4:
            offense_types = self.db.execute("SELECT COUNT(DISTINCT offense_category) FROM dim_offense_type").fetchone()[0]
            st.metric("Offense Categories", offense_types)
        
        # Render footer
        self.render_footer()


# Initialize and run app
app = DashboardApp()
app.run()
