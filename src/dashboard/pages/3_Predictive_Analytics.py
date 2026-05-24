"""
Page 3 â€” Predictive Analytics
"""

import sys
from pathlib import Path
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px

try:
    import joblib
    JOBLIB_AVAILABLE = True
except ImportError:
    JOBLIB_AVAILABLE = False

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from src.utils.db_connector import get_db
from src.utils.logger import get_logger
from src.utils.config_loader import get_config
from src.dashboard.filters import render_global_filters
from src.dashboard.theme import apply_theme, SEQ_RISK

try:
    from prophet import Prophet  # noqa: F401
    PROPHET_AVAILABLE = True
except ImportError:
    PROPHET_AVAILABLE = False


st.set_page_config(page_title="Predictive Analytics", layout="wide")


class PredictiveAnalyticsDashboard:

    def __init__(self):
        self.db  = get_db()
        self.log = get_logger("dashboard.predictive")

    def get_filters(self):
        return st.session_state.get("filters", {
            "year_range": (2020, 2024), "states": [], "offense_categories": []
        })

    @staticmethod
    def _sql_quote(v):
        return "'" + str(v).replace("'", "''") + "'"

    def build_where_clause(self, f, state_name=None):
        conds = [f"d.year BETWEEN {int(f['year_range'][0])} AND {int(f['year_range'][1])}"]
        if f["states"]:
            conds.append("l.state_code IN (%s)" % ", ".join(self._sql_quote(s) for s in f["states"]))
        if f["offense_categories"]:
            conds.append("ot.offense_category IN (%s)" % ", ".join(self._sql_quote(c) for c in f["offense_categories"]))
        if state_name:
            conds.append(f"l.state_name = {self._sql_quote(state_name)}")
        return "WHERE " + " AND ".join(conds)

    @staticmethod
    def _models_dir():
        try:
            return Path(get_config().get_path("ml.models.path"))
        except Exception:
            return Path("data_lake/MARTS/models")

    @st.cache_data(ttl=3600)
    def load_historical_monthly(_self, where):
        sql = """
            SELECT d.year, d.month,
                   d.year || '-' || LPAD(d.month::VARCHAR,2,'0') || '-01' AS date,
                   COUNT(DISTINCT f.incident_id) AS incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d          ON f.date_key         = d.date_key
            INNER JOIN dim_location l      ON f.location_key     = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where}
            GROUP BY d.year, d.month ORDER BY d.year, d.month
        """
        df = _self.db.execute(sql.format(where=where)).df()
        if len(df):
            df["date"] = pd.to_datetime(df["date"])
        return df

    def generate_forecast(self, df, periods, state=None):
        if df is None or len(df) < 3:
            return pd.DataFrame(), "none"

        prepared = pd.DataFrame({
            "ds": pd.to_datetime(df["date"]),
            "y":  df["incident_count"].astype(float),
        }).dropna().sort_values("ds")

        if PROPHET_AVAILABLE and len(prepared) >= 24:
            try:
                from prophet import Prophet
                md = self._models_dir()
                model = None
                if JOBLIB_AVAILABLE and state:
                    p = md / f"state_{state}_prophet.pkl"
                    if p.exists():
                        try: model = joblib.load(p)
                        except Exception: pass
                if model is None and JOBLIB_AVAILABLE:
                    p = md / "crime_forecast_prophet.pkl"
                    if not state and p.exists():
                        try: model = joblib.load(p)
                        except Exception: pass
                if model is None:
                    model = Prophet(seasonality_mode="multiplicative",
                                    yearly_seasonality=True, weekly_seasonality=False,
                                    daily_seasonality=False, interval_width=0.95)
                    model.fit(prepared)
                future = model.make_future_dataframe(periods=periods, freq="MS")
                fc = model.predict(future).tail(periods)
                return pd.DataFrame({"date": fc["ds"].values, "yhat": fc["yhat"].values,
                                     "yhat_lower": fc["yhat_lower"].values,
                                     "yhat_upper": fc["yhat_upper"].values}), "prophet"
            except Exception as e:
                self.log.warning(f"Prophet failed, falling back: {e}")

        x = np.arange(len(prepared), dtype=float)
        y = prepared["y"].to_numpy(dtype=float)
        slope = np.polyfit(x, y, 1)[0] if len(prepared) >= 4 else 0.0
        recent_avg = prepared["y"].tail(min(3, len(prepared))).mean()
        max_monthly_move = max(recent_avg * 0.08, 1.0)
        slope = float(np.clip(slope, -max_monthly_move, max_monthly_move))
        last_date = prepared["ds"].max()
        future_dates = pd.date_range(start=last_date + pd.DateOffset(months=1),
                                     periods=periods, freq="MS")
        steps = np.arange(1, periods + 1, dtype=float)
        yhat = np.maximum(recent_avg + slope * steps, 0)
        band = np.maximum(recent_avg * (0.12 + steps * 0.01), 1.0)
        return pd.DataFrame({
            "date": future_dates,
            "yhat": yhat,
            "yhat_lower": np.maximum(yhat - band, 0),
            "yhat_upper": yhat + band,
        }), "trend"

    @st.cache_data(ttl=3600)
    def load_anomalies(_self):
        saved = Path("data_lake/MARTS/anomalies.csv")
        if saved.exists():
            try:
                df = pd.read_csv(saved)
                if "incident_count" not in df.columns and "offense_count" in df.columns:
                    df["incident_count"] = df["offense_count"]
                if "property_loss" not in df.columns and "property_loss_amount" in df.columns:
                    df["property_loss"] = df["property_loss_amount"]
                if "full_date" in df.columns:
                    df["full_date"] = pd.to_datetime(df["full_date"], errors="coerce")
                return df
            except Exception as e:
                _self.log.warning(f"Could not load anomalies: {e}")

        if not JOBLIB_AVAILABLE:
            return pd.DataFrame()
        md = _self._models_dir()
        if not (md / "crime_anomaly_isolation_forest.pkl").exists():
            return pd.DataFrame()
        try:
            model  = joblib.load(md / "crime_anomaly_isolation_forest.pkl")
            scaler = joblib.load(md / "crime_anomaly_scaler.pkl")
        except Exception:
            return pd.DataFrame()

        df = _self.db.execute("""
            SELECT d.full_date, l.state_name,
                   COUNT(DISTINCT f.incident_key)                           AS incident_count,
                   SUM(COALESCE(f.property_loss_amount,0))                  AS property_loss,
                   SUM(COALESCE(f.victim_count,0))                          AS victim_count,
                   SUM(CASE WHEN f.is_gang_related THEN 1 ELSE 0 END)       AS gang_related,
                   SUM(CASE WHEN f.is_hate_crime   THEN 1 ELSE 0 END)       AS hate_crime,
                   SUM(CASE WHEN f.is_cleared      THEN 1 ELSE 0 END)       AS cleared
            FROM fact_crime_incidents f
            INNER JOIN dim_date d     ON f.date_key     = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            GROUP BY d.full_date, l.state_name
        """).df()
        if df.empty:
            return df

        try:
            feats = df[["incident_count","victim_count","property_loss",
                        "gang_related","hate_crime","cleared"]].fillna(0).copy()
            feats["property_loss"] = np.log1p(feats["property_loss"])
            n_exp = getattr(scaler, "n_features_in_", feats.shape[1])
            if feats.shape[1] != n_exp:
                for i in range(max(0, n_exp - feats.shape[1])):
                    feats[f"_pad_{i}"] = 0.0
                feats = feats.iloc[:, :n_exp]
            scaled = scaler.transform(feats)
            preds  = model.predict(scaled)
            scores = model.score_samples(scaled)
            rng    = scores.max() - scores.min()
            df["anomaly_score"] = 1 - ((scores - scores.min()) / rng) if rng > 0 else 0
            df["is_anomaly"]    = (preds == -1).astype(int)
        except Exception as e:
            self.log.warning(f"Anomaly scoring failed: {e}")
            return pd.DataFrame()

        return df

    def filter_anomalies(self, df, filters):
        if df.empty:
            return df

        out = df.copy()
        if "full_date" in out.columns:
            dates = pd.to_datetime(out["full_date"], errors="coerce")
            out = out[dates.dt.year.between(filters["year_range"][0], filters["year_range"][1])]

        if filters["states"] and "state_name" in out.columns:
            state_names = self.db.execute("""
                SELECT DISTINCT state_code, state_name
                FROM dim_location
                WHERE state_code IS NOT NULL AND state_name IS NOT NULL
            """).df()
            selected_names = state_names[state_names["state_code"].isin(filters["states"])]["state_name"].tolist()
            out = out[out["state_name"].isin(selected_names)]

        if filters["offense_categories"] and "offense_category" in out.columns:
            out = out[out["offense_category"].isin(filters["offense_categories"])]

        return out

    @st.cache_data(ttl=3600)
    def load_crime_rates_by_state(_self, where):
        """Crime rate per 100k population by state, with national average for comparison."""
        df = _self.db.execute("""
            SELECT l.state_code, l.state_name,
                   COUNT(DISTINCT f.incident_key)  AS incident_count,
                   AVG(dem.total_population)       AS population,
                   CASE WHEN AVG(dem.total_population) > 0
                        THEN COUNT(DISTINCT f.incident_key)::FLOAT
                             / AVG(dem.total_population) * 100000
                        ELSE NULL END              AS crime_rate_per_100k
            FROM fact_crime_incidents f
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_date d     ON f.date_key     = d.date_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT  JOIN dim_demographics dem
                ON l.state_code = dem.state_code
               AND d.year       = dem.year
               AND dem.county_code IS NULL
            {where}
            GROUP BY l.state_code, l.state_name
            HAVING AVG(dem.total_population) IS NOT NULL
        """.format(where=where)).df()

        if not df.empty:
            national_avg = df["crime_rate_per_100k"].mean()
            df["vs_avg_pct"] = (df["crime_rate_per_100k"] - national_avg) / national_avg * 100
            df["national_avg"] = national_avg

        return df

    def render_forecast(self, historical, forecast, mode):
        if mode == "prophet":
            label = "Forecast - Prophet"
        elif mode == "trend":
            label = "Forecast - Trend baseline"
        else:
            label = "Forecast"

        if historical.empty or forecast.empty:
            st.info("Insufficient data. Run `python src/ml/forecasting.py --train` "
                    "after loading at least 24 months of data.")
            return

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=historical["date"], y=historical["incident_count"],
                                 mode="lines", name="Historical",
                                 line=dict(color="#3B82F6", width=2)))
        fig.add_trace(go.Scatter(x=forecast["date"], y=forecast["yhat"],
                                 mode="lines",
                                 name="Forecast" if mode == "prophet" else "Trend baseline",
                                 line=dict(color="#10B981", width=2, dash="dash")))
        fig.add_trace(go.Scatter(
            x=forecast["date"].tolist() + forecast["date"].tolist()[::-1],
            y=forecast["yhat_upper"].tolist() + forecast["yhat_lower"].tolist()[::-1],
            fill="toself", fillcolor="rgba(16,185,129,0.1)",
            line=dict(color="rgba(0,0,0,0)"),
            name="95% CI" if mode == "prophet" else "Trend uncertainty band",
        ))
        fig.update_layout(title=label, height=460, hovermode="x unified")
        st.plotly_chart(fig, use_container_width=True)

    def render_anomaly_scatter(self, df):
        if df.empty:
            st.info("No anomaly data. Run `python src/ml/anomaly_detection.py --train --save-anomalies`")
            return

        anomalies = df[df["is_anomaly"] == 1]
        if anomalies.empty:
            st.success("No significant anomalies detected.")
            return

        daily = (anomalies
                 .assign(full_date=pd.to_datetime(anomalies["full_date"], errors="coerce"))
                 .dropna(subset=["full_date"])
                 .groupby(["full_date","state_name"], as_index=False)
                 .agg(anomaly_count=("is_anomaly","sum"),
                      avg_score=("anomaly_score","mean"),
                      max_score=("anomaly_score","max"),
                      property_loss=("property_loss","sum")))

        fig = px.scatter(daily, x="full_date", y="anomaly_count",
                         size="anomaly_count", color="max_score",
                         hover_data={"state_name": True, "anomaly_count": ":,",
                                     "avg_score": ":.3f", "property_loss": ":,.0f"},
                         labels={"full_date": "Date", "anomaly_count": "Flagged records",
                                 "max_score": "Peak score"},
                         color_continuous_scale=["#1E293B","#EF4444"])
        fig.update_layout(title="Anomaly Hotspots", height=420)
        st.plotly_chart(fig, use_container_width=True)


        chart_cols = st.columns(2)
        with chart_cols[0]:
            top_states = (
                anomalies.groupby("state_name", as_index=False)
                .agg(flags=("is_anomaly", "sum"), peak_score=("anomaly_score", "max"))
                .sort_values("flags", ascending=False)
                .head(10)
            )
            fig = px.bar(
                top_states,
                x="flags",
                y="state_name",
                orientation="h",
                color="peak_score",
                title="Top Anomaly States",
                labels={"flags": "Flagged records", "state_name": "State", "peak_score": "Peak score"},
                color_continuous_scale=["#1E293B", "#EF4444"],
            )
            fig.update_layout(height=390, yaxis={"categoryorder": "total ascending"},
                              coloraxis_showscale=False)
            st.plotly_chart(fig, use_container_width=True)

        with chart_cols[1]:
            if "offense_category" in anomalies.columns:
                top_offenses = (
                    anomalies.groupby("offense_category", as_index=False)
                    .agg(flags=("is_anomaly", "sum"), property_loss=("property_loss", "sum"))
                    .sort_values("flags", ascending=False)
                    .head(10)
                )
                fig = px.bar(
                    top_offenses,
                    x="flags",
                    y="offense_category",
                    orientation="h",
                    color="property_loss",
                    title="Top Anomaly Offense Categories",
                    labels={
                        "flags": "Flagged records",
                        "offense_category": "Offense category",
                        "property_loss": "Property loss",
                    },
                    color_continuous_scale=["#1E3A5F", "#F59E0B"],
                )
                fig.update_layout(height=390, yaxis={"categoryorder": "total ascending"},
                                  coloraxis_showscale=False)
                st.plotly_chart(fig, use_container_width=True)

    def render_crime_rate_map(self, df):
        if df.empty:
            st.warning("No crime rate data available.")
            return

        national_avg = df["national_avg"].iloc[0]

        # Choropleth: actual crime rate per 100k
        fig = px.choropleth(
            df, locations="state_code", locationmode="USA-states",
            color="crime_rate_per_100k", scope="usa",
            color_continuous_scale=SEQ_RISK,
            labels={"crime_rate_per_100k": "Incidents per 100k"},
            hover_data={
                "state_name": True,
                "crime_rate_per_100k": ":,.0f",
                "incident_count": ":,",
                "vs_avg_pct": ":+.1f",
            },
        )
        fig.update_layout(
            title="Crime Rate per 100,000 Residents",
            height=460,
            geo=dict(bgcolor="rgba(0,0,0,0)", lakecolor="#0F172A",
                     landcolor="#1E293B", subunitcolor="#334155"),
        )
        st.plotly_chart(fig, use_container_width=True)

        # Meaningful KPIs
        top         = df.sort_values("crime_rate_per_100k", ascending=False).iloc[0]
        above_avg   = int((df["crime_rate_per_100k"] > national_avg).sum())
        total_states = len(df)

        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric(
                "Highest crime rate",
                top["state_name"],
                f"{top['crime_rate_per_100k']:,.0f} per 100k  "
                f"({top['vs_avg_pct']:+.0f}% vs avg)",
            )
        with c2:
            st.metric(
                "National average",
                f"{national_avg:,.0f} per 100k",
                help="Mean crime rate across all states with Census population data",
            )
        with c3:
            st.metric(
                "States above average",
                f"{above_avg} of {total_states}",
                help="Number of states whose crime rate exceeds the national average",
            )

    def run(self):
        apply_theme()
        st.title("Predictive Analytics")
        st.markdown(
            '<p style="color:#64748B;font-size:0.875rem;margin-top:-0.5rem;margin-bottom:1.5rem">'
            "Forecast, anomaly detection, and risk assessment</p>",
            unsafe_allow_html=True,
        )

        with st.sidebar:
            filters = render_global_filters(self.db)
            st.markdown("---")
            st.markdown('<p class="sidebar-title">Forecast settings</p>', unsafe_allow_html=True)
            forecast_state   = st.selectbox(
                "Forecast state",
                ["All States"] + list(self.db.execute(
                    "SELECT DISTINCT state_name FROM dim_location ORDER BY state_name"
                ).df()["state_name"].tolist()),
            )
            forecast_periods = st.slider("Periods (months)", 3, 24, 12)

        state_filter = None if forecast_state == "All States" else forecast_state
        forecast_where = self.build_where_clause(filters, state_filter)
        report_where = self.build_where_clause(filters)

        with st.spinner("Loadingâ€¦"):
            historical          = self.load_historical_monthly(forecast_where)
            forecast, fc_mode   = self.generate_forecast(historical, forecast_periods, state_filter)
            anomalies           = self.filter_anomalies(self.load_anomalies(), filters)
            risk                = self.load_crime_rates_by_state(report_where)

        # KPIs
        c1, c2, c3 = st.columns(3)
        with c1:
            if len(forecast):
                lbl = "Next month forecast" if fc_mode == "prophet" else "Next month trend"
                st.metric(lbl, f"{int(forecast['yhat'].iloc[0]):,}")
            else:
                st.metric("Next month forecast", "N/A")
        with c2:
            if not anomalies.empty and "is_anomaly" in anomalies.columns:
                flagged = anomalies[anomalies["is_anomaly"] == 1]
                if len(flagged) and "state_name" in flagged.columns:
                    top_s = flagged["state_name"].value_counts().idxmax()
                    cnt_s = int(flagged["state_name"].value_counts().max())
                    st.metric("Top anomaly state", top_s, f"{cnt_s:,} flags")
                else:
                    st.metric("Top anomaly state", "N/A")
            else:
                st.metric("Top anomaly state", "N/A")
        with c3:
            if not risk.empty:
                top = risk.sort_values("crime_rate_per_100k", ascending=False).iloc[0]
                st.metric(
                    "Highest crime rate",
                    top["state_name"],
                    f"{top['crime_rate_per_100k']:,.0f} per 100k",
                )
            else:
                st.metric("Highest crime rate", "N/A")

        st.markdown("---")
        self.render_forecast(historical, forecast, fc_mode)
        st.markdown("---")

        st.markdown('<p class="section-header">Anomaly Detection</p>', unsafe_allow_html=True)
        self.render_anomaly_scatter(anomalies)
        st.markdown("---")

        st.markdown('<p class="section-header">Crime Rate by State</p>', unsafe_allow_html=True)
        self.render_crime_rate_map(risk)

        st.markdown("---")
        st.markdown('<p class="section-header">Model Status</p>', unsafe_allow_html=True)
        md = self._models_dir()
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Forecast model",
                      "Prophet" if (md/"crime_forecast_prophet.pkl").exists() and fc_mode=="prophet"
                      else "Trend baseline")
        with c2:
            ready = (md/"crime_anomaly_isolation_forest.pkl").exists()
            st.metric("Anomaly detection", "Trained" if ready else "Not trained")
        with c3:
            st.metric("Crime rate map",
                      "XGBoost-adjusted" if (md/"crime_risk_xgboost.pkl").exists() else "Population-adjusted")


def main():
    PredictiveAnalyticsDashboard().run()


if __name__ == "__main__":
    main()
