"""
ML Module: Time Series Forecasting
====================================
Prophet-based crime forecasting

Features:
- Monthly crime predictions (3, 6, 12 months)
- Seasonality analysis
- Trend detection
- Confidence intervals
"""

import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import joblib

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger
from utils.db_connector import get_db

# Prophet import (with error handling)
try:
    from prophet import Prophet
    PROPHET_AVAILABLE = True
except ImportError:
    PROPHET_AVAILABLE = False


class CrimeForecaster:
    """Time series forecasting for crime data"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('ml.forecasting')
        self.db = get_db()

        if not PROPHET_AVAILABLE:
            self.log.warning("Prophet not installed. Forecasting disabled.")

        # Model storage
        self.models_dir = Path(self.config.get_path('ml.models.path'))
        self.models_dir.mkdir(parents=True, exist_ok=True)

        self.models = {}

    def load_crime_timeseries(self, state: Optional[str] = None,
                               offense_category: Optional[str] = None) -> pd.DataFrame:
        """
        Load crime data as time series

        Args:
            state: Filter by state (optional)
            offense_category: Filter by offense category (optional)

        Returns:
            DataFrame with columns: ds (date), y (crime count)
        """

        self.log.info(f"Loading time series data (state={state}, offense={offense_category})")

        # Build query
        where_clauses = []
        if state:
            where_clauses.append(f"l.state_name = '{state}'")
        if offense_category:
            where_clauses.append(f"ot.offense_category = '{offense_category}'")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        sql = f"""
            SELECT
                d.full_date AS ds,
                COUNT(DISTINCT f.incident_key) AS y
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            {where_sql}
            GROUP BY d.full_date
            ORDER BY d.full_date
        """

        df = self.db.execute(sql).df()

        # Ensure datetime
        df['ds'] = pd.to_datetime(df['ds'])

        # Aggregate to monthly (Prophet works better with monthly data)
        df = df.set_index('ds').resample('MS').sum().reset_index()

        self.log.info(f"Loaded {len(df)} monthly data points")

        return df

    def train_model(self, df: pd.DataFrame, model_name: str = 'default') -> Prophet:
        """
        Train Prophet model

        Args:
            df: DataFrame with 'ds' and 'y' columns
            model_name: Name to save model under

        Returns:
            Trained Prophet model
        """

        if not PROPHET_AVAILABLE:
            raise ImportError("Prophet is not installed. Run: pip install prophet")

        self.log.info(f"Training Prophet model: {model_name}")

        # Get config
        seasonality_mode = self.config.get('ml.prophet.seasonality_mode', 'multiplicative')
        yearly_seasonality = self.config.get('ml.prophet.yearly_seasonality', True)
        weekly_seasonality = self.config.get('ml.prophet.weekly_seasonality', False)

        # Initialize Prophet
        model = Prophet(
            seasonality_mode=seasonality_mode,
            yearly_seasonality=yearly_seasonality,
            weekly_seasonality=weekly_seasonality,
            daily_seasonality=False,
            interval_width=0.95
        )

        # Fit model
        model.fit(df)

        # Save model
        model_file = self.models_dir / f'{model_name}_prophet.pkl'
        joblib.dump(model, model_file)
        self.log.info(f"Model saved to: {model_file}")

        self.models[model_name] = model

        return model

    def forecast(self, model: Prophet, periods: int = 12) -> pd.DataFrame:
        """
        Generate forecast

        Args:
            model: Trained Prophet model
            periods: Number of periods (months) to forecast

        Returns:
            DataFrame with forecast (ds, yhat, yhat_lower, yhat_upper)
        """

        self.log.info(f"Generating {periods}-period forecast")

        # Create future dataframe
        future = model.make_future_dataframe(periods=periods, freq='MS')

        # Predict
        forecast = model.predict(future)

        # Return relevant columns
        return forecast[['ds', 'yhat', 'yhat_lower', 'yhat_upper', 'trend',
                         'yearly', 'yearly_lower', 'yearly_upper']]

    def load_model(self, model_name: str) -> Prophet:
        """Load saved model"""

        model_file = self.models_dir / f'{model_name}_prophet.pkl'

        if not model_file.exists():
            raise FileNotFoundError(f"Model not found: {model_file}")

        self.log.info(f"Loading model: {model_file}")
        model = joblib.load(model_file)
        self.models[model_name] = model

        return model

    def evaluate_model(self, df: pd.DataFrame, model: Prophet, test_size: int = 6) -> Dict:
        """
        Evaluate model using train/test split

        Args:
            df: Full dataset
            model: Trained model
            test_size: Number of periods for test set

        Returns:
            Dict with evaluation metrics
        """

        self.log.info(f"Evaluating model (test_size={test_size})")

        # Split data
        train = df.iloc[:-test_size]
        test = df.iloc[-test_size:]

        # Retrain on train set
        eval_model = Prophet(
            seasonality_mode=model.seasonality_mode,
            yearly_seasonality=model.yearly_seasonality,
            weekly_seasonality=model.weekly_seasonality
        )
        eval_model.fit(train)

        # Predict test set
        future = eval_model.make_future_dataframe(periods=test_size, freq='MS')
        forecast = eval_model.predict(future)

        # Get predictions for test period
        predictions = forecast.iloc[-test_size:]['yhat'].values
        actuals = test['y'].values

        # Calculate metrics
        mae = np.mean(np.abs(predictions - actuals))
        rmse = np.sqrt(np.mean((predictions - actuals) ** 2))
        mape = np.mean(np.abs((actuals - predictions) / actuals)) * 100

        metrics = {
            'mae': mae,
            'rmse': rmse,
            'mape': mape,
            'test_size': test_size,
            'predictions': predictions.tolist(),
            'actuals': actuals.tolist()
        }

        self.log.info(f"Evaluation: MAE={mae:.2f}, RMSE={rmse:.2f}, MAPE={mape:.2f}%")

        return metrics

    def forecast_all_states(self, periods: int = 12) -> pd.DataFrame:
        """
        Generate forecasts for all states

        Args:
            periods: Number of periods to forecast

        Returns:
            DataFrame with forecasts for each state
        """

        self.log.info(f"Generating forecasts for all states")

        # Get list of states
        states = self.db.execute("""
            SELECT DISTINCT state_name
            FROM dim_location
            WHERE state_name IS NOT NULL
            ORDER BY state_name
        """).df()['state_name'].tolist()

        all_forecasts = []

        for state in states:
            try:
                # Load data
                df = self.load_crime_timeseries(state=state)

                if len(df) < 24:  # Need at least 2 years
                    self.log.warning(f"Insufficient data for {state}: {len(df)} months")
                    continue

                # Train model
                model = self.train_model(df, model_name=f'state_{state}')

                # Forecast
                forecast = self.forecast(model, periods=periods)

                # Add state column
                forecast['state_name'] = state

                all_forecasts.append(forecast)

            except Exception as e:
                self.log.error(f"Failed to forecast {state}: {e}")

        # Combine all forecasts
        if all_forecasts:
            result = pd.concat(all_forecasts, ignore_index=True)
            self.log.info(f"Generated forecasts for {len(states)} states")
            return result
        else:
            self.log.warning("No forecasts generated")
            return pd.DataFrame()


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='Crime forecasting with Prophet')
    parser.add_argument('--state', type=str, help='State to forecast (default: all)')
    parser.add_argument('--offense', type=str, help='Offense category to forecast')
    parser.add_argument('--periods', type=int, default=12, help='Forecast periods (months)')
    parser.add_argument('--evaluate', action='store_true', help='Evaluate model accuracy')

    args = parser.parse_args()

    forecaster = CrimeForecaster()

    if not PROPHET_AVAILABLE:
        print("ERROR: Prophet not installed. Run: pip install prophet")
        exit(1)

    # Load data
    df = forecaster.load_crime_timeseries(state=args.state, offense_category=args.offense)

    if len(df) < 24:
        print(f"ERROR: Insufficient data ({len(df)} months). Need at least 24 months.")
        exit(1)

    # Train model
    model = forecaster.train_model(df, model_name='crime_forecast')

    # Evaluate if requested
    if args.evaluate:
        metrics = forecaster.evaluate_model(df, model)
        print("\nModel Evaluation:")
        print(f"  MAE:  {metrics['mae']:.2f}")
        print(f"  RMSE: {metrics['rmse']:.2f}")
        print(f"  MAPE: {metrics['mape']:.2f}%")

    # Forecast
    forecast = forecaster.forecast(model, periods=args.periods)

    # Display results
    print(f"\n{args.periods}-Month Forecast:")
    print("="*60)
    future_forecast = forecast.iloc[-args.periods:]
    for _, row in future_forecast.iterrows():
        print(f"{row['ds'].strftime('%Y-%m')}: {row['yhat']:.0f} "
              f"({row['yhat_lower']:.0f} - {row['yhat_upper']:.0f})")

    print("="*60)


if __name__ == '__main__':
    main()
