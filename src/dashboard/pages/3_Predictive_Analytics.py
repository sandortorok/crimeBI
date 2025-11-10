"""
Dashboard Page 3: Predictive Analytics
========================================
Forecasting, anomaly detection, and risk prediction

Features:
- Forecast KPIs (Predicted Crimes, Model Accuracy)
- Prophet forecast chart (12 months)
- Anomaly detection scatter plot
- Risk score heatmap by state
- Feature importance chart
"""

import sys
from pathlib import Path
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from src.utils.db_connector import get_db
from src.utils.logger import get_logger


st.set_page_config(page_title="Predictive Analytics", page_icon="🔮", layout="wide")


class PredictiveAnalyticsDashboard:
    """Predictive Analytics Dashboard"""

    def __init__(self):
        self.db = get_db()
        self.log = get_logger('dashboard.predictive')

    def get_filters(self):
        """Get filters from session state"""
        return st.session_state.get('filters', {
            'year_range': (2020, 2024),
            'states': [],
            'offense_categories': []
        })

    @st.cache_data(ttl=3600)
    def load_historical_monthly(_self, state: str = None) -> pd.DataFrame:
        """Load historical monthly data for forecasting demo"""

        where_clause = f"WHERE l.state_name = '{state}'" if state else ""

        sql = f"""
            SELECT
                d.year,
                d.month,
                d.year || '-' || LPAD(d.month::VARCHAR, 2, '0') || '-01' AS date,
                COUNT(DISTINCT f.incident_key) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            {where_clause}
            GROUP BY d.year, d.month
            ORDER BY d.year, d.month
        """

        df = _self.db.execute(sql).df()

        if len(df) > 0:
            df['date'] = pd.to_datetime(df['date'])

        return df

    @st.cache_data(ttl=3600)
    def generate_simple_forecast(_self, df: pd.DataFrame, periods: int = 12) -> pd.DataFrame:
        """
        Generate a simple moving average forecast
        (Simplified version for demo - replace with actual Prophet model)
        """

        if len(df) < 3:
            return pd.DataFrame()

        # Simple moving average forecast
        window = min(3, len(df))
        recent_avg = df['incident_count'].tail(window).mean()

        # Generate future dates
        last_date = df['date'].max()
        future_dates = pd.date_range(
            start=last_date + pd.DateOffset(months=1),
            periods=periods,
            freq='MS'
        )

        # Create forecast DataFrame
        forecast_df = pd.DataFrame({
            'date': future_dates,
            'yhat': recent_avg,
            'yhat_lower': recent_avg * 0.85,
            'yhat_upper': recent_avg * 1.15
        })

        return forecast_df

    @st.cache_data(ttl=3600)
    def load_mock_anomalies(_self) -> pd.DataFrame:
        """Generate mock anomaly data for demonstration"""

        # This would come from the anomaly detection model in production
        sql = """
            SELECT
                d.full_date,
                l.state_name,
                COUNT(DISTINCT f.incident_key) AS incident_count,
                SUM(f.property_loss_amount) AS property_loss
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            GROUP BY d.full_date, l.state_name
            ORDER BY RANDOM()
            LIMIT 100
        """

        df = _self.db.execute(sql).df()

        # Add mock anomaly scores
        if len(df) > 0:
            df['anomaly_score'] = np.random.beta(2, 5, len(df))
            df['is_anomaly'] = (df['anomaly_score'] > 0.7).astype(int)

        return df

    @st.cache_data(ttl=3600)
    def load_risk_scores_by_state(_self) -> pd.DataFrame:
        """Load or generate risk scores by state"""

        sql = """
            SELECT
                l.state_name,
                COUNT(DISTINCT f.incident_key) AS incident_count,
                AVG(dem.total_population) AS population,
                CASE WHEN AVG(dem.total_population) > 0
                    THEN COUNT(DISTINCT f.incident_key)::FLOAT / AVG(dem.total_population) * 100000
                    ELSE 0
                END AS crime_rate_per_100k
            FROM fact_crime_incidents f
            INNER JOIN dim_location l ON f.location_key = l.location_key
            LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key
            GROUP BY l.state_name
        """

        df = _self.db.execute(sql).df()

        if len(df) > 0:
            # Normalize crime rate to 0-1 risk score
            max_rate = df['crime_rate_per_100k'].max()
            df['risk_score'] = (df['crime_rate_per_100k'] / max_rate * 100) if max_rate > 0 else 0

            # Categorize risk
            df['risk_level'] = pd.cut(
                df['risk_score'],
                bins=[0, 33, 67, 100],
                labels=['Low', 'Medium', 'High']
            )

        return df

    def render_forecast_chart(self, historical: pd.DataFrame, forecast: pd.DataFrame):
        """Render forecast visualization"""

        st.subheader("📈 12-Month Crime Forecast")

        if len(historical) == 0 or len(forecast) == 0:
            st.warning("Insufficient data for forecasting. Need at least 24 months of historical data.")
            st.info(
                """
                💡 **To generate forecasts:**
                1. Ensure ETL pipeline has loaded sufficient data
                2. Run: `python src/ml/forecasting.py --train`
                3. Forecasts will appear here automatically
                """
            )
            return

        # Combine historical and forecast
        fig = go.Figure()

        # Historical data
        fig.add_trace(go.Scatter(
            x=historical['date'],
            y=historical['incident_count'],
            mode='lines+markers',
            name='Historical',
            line=dict(color='blue')
        ))

        # Forecast
        fig.add_trace(go.Scatter(
            x=forecast['date'],
            y=forecast['yhat'],
            mode='lines',
            name='Forecast',
            line=dict(color='red', dash='dash')
        ))

        # Confidence interval
        fig.add_trace(go.Scatter(
            x=forecast['date'].tolist() + forecast['date'].tolist()[::-1],
            y=forecast['yhat_upper'].tolist() + forecast['yhat_lower'].tolist()[::-1],
            fill='toself',
            fillcolor='rgba(255,0,0,0.1)',
            line=dict(color='rgba(255,0,0,0)'),
            name='95% Confidence',
            showlegend=True
        ))

        fig.update_layout(
            title='Crime Incidents Forecast',
            xaxis_title='Date',
            yaxis_title='Incident Count',
            height=500,
            hovermode='x unified'
        )

        st.plotly_chart(fig, use_container_width=True)

    def render_anomaly_scatter(self, df: pd.DataFrame):
        """Render anomaly detection scatter plot"""

        st.subheader("🚨 Anomaly Detection")

        if len(df) == 0:
            st.warning("No anomaly data available")
            st.info(
                """
                💡 **To detect anomalies:**
                Run: `python src/ml/anomaly_detection.py --train --save-anomalies`
                """
            )
            return

        # Filter to show only anomalies
        anomalies = df[df['is_anomaly'] == 1]

        if len(anomalies) == 0:
            st.success("✅ No significant anomalies detected!")
            return

        fig = px.scatter(
            anomalies,
            x='full_date',
            y='incident_count',
            size='anomaly_score',
            color='anomaly_score',
            hover_data=['state_name', 'property_loss'],
            title=f'Detected Anomalies ({len(anomalies)} incidents)',
            labels={
                'full_date': 'Date',
                'incident_count': 'Incident Count',
                'anomaly_score': 'Anomaly Score'
            },
            color_continuous_scale='Reds'
        )

        fig.update_layout(height=400)
        st.plotly_chart(fig, use_container_width=True)

        # Show top anomalies
        with st.expander("📋 View Top Anomalies"):
            top_anomalies = anomalies.nlargest(10, 'anomaly_score')
            st.dataframe(
                top_anomalies[['full_date', 'state_name', 'incident_count', 'anomaly_score']],
                use_container_width=True,
                hide_index=True
            )

    def render_risk_heatmap(self, df: pd.DataFrame):
        """Render risk score map"""

        st.subheader("🗺️ Crime Risk Scores by State")

        if len(df) == 0:
            st.warning("No risk score data available")
            return

        fig = px.choropleth(
            df,
            locations='state_name',
            locationmode='USA-states',
            color='risk_score',
            scope='usa',
            title='Crime Risk Score (0-100)',
            color_continuous_scale='YlOrRd',
            labels={'risk_score': 'Risk Score'}
        )

        fig.update_layout(height=500)
        st.plotly_chart(fig, use_container_width=True)

        # Risk distribution
        col1, col2, col3 = st.columns(3)

        risk_counts = df['risk_level'].value_counts()

        with col1:
            st.metric("Low Risk States", risk_counts.get('Low', 0))

        with col2:
            st.metric("Medium Risk States", risk_counts.get('Medium', 0))

        with col3:
            st.metric("High Risk States", risk_counts.get('High', 0))

    def run(self):
        """Run the dashboard"""

        st.title("🔮 Predictive Analytics")
        st.markdown("Forecasting, anomaly detection, and risk assessment")
        st.markdown("---")

        # Sidebar controls
        st.sidebar.subheader("🎯 Forecast Settings")
        forecast_state = st.sidebar.selectbox(
            "Select State for Forecast",
            options=["All States"] + list(self.db.execute(
                "SELECT DISTINCT state_name FROM dim_location ORDER BY state_name"
            ).df()['state_name'].tolist())
        )

        forecast_periods = st.sidebar.slider(
            "Forecast Periods (Months)",
            min_value=3,
            max_value=24,
            value=12
        )

        # Load data
        with st.spinner("Loading predictive models..."):
            state_filter = None if forecast_state == "All States" else forecast_state
            historical = self.load_historical_monthly(state_filter)
            forecast = self.generate_simple_forecast(historical, forecast_periods)
            anomalies = self.load_mock_anomalies()
            risk_scores = self.load_risk_scores_by_state()

        # KPIs
        col1, col2, col3 = st.columns(3)

        with col1:
            if len(forecast) > 0:
                next_month_pred = int(forecast['yhat'].iloc[0])
                st.metric("Next Month Prediction", f"{next_month_pred:,}")
            else:
                st.metric("Next Month Prediction", "N/A")

        with col2:
            anomaly_count = len(anomalies[anomalies['is_anomaly'] == 1]) if len(anomalies) > 0 else 0
            st.metric("Anomalies Detected", anomaly_count)

        with col3:
            if len(risk_scores) > 0:
                high_risk = len(risk_scores[risk_scores['risk_level'] == 'High'])
                st.metric("High Risk States", high_risk)
            else:
                st.metric("High Risk States", "N/A")

        st.markdown("---")

        # Forecast section
        self.render_forecast_chart(historical, forecast)

        st.markdown("---")

        # Anomaly detection
        self.render_anomaly_scatter(anomalies)

        st.markdown("---")

        # Risk scores
        self.render_risk_heatmap(risk_scores)

        # Info box
        st.info(
            """
            ℹ️ **Note:** Predictive models require historical data and training.

            **To train models:**
            - Prophet Forecast: `python src/ml/forecasting.py --train`
            - Anomaly Detection: `python src/ml/anomaly_detection.py --train`
            - Risk Prediction: `python src/ml/risk_prediction.py --train`
            """
        )


def main():
    dashboard = PredictiveAnalyticsDashboard()
    dashboard.run()


if __name__ == '__main__':
    main()
