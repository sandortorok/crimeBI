"""
ML Module: Anomaly Detection
==============================
Isolation Forest for crime anomaly detection

Features:
- Detect unusual crime spikes
- Identify outlier incidents
- Real-time alerting
- Anomaly scoring
"""

import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pandas as pd
import numpy as np
from datetime import datetime
import joblib

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger
from utils.db_connector import get_db

# Scikit-learn imports
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


class AnomalyDetector:
    """Detect anomalies in crime data"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('ml.anomaly')
        self.db = get_db()

        # Model storage
        self.models_dir = Path(self.config.get_path('ml.models.path'))
        self.models_dir.mkdir(parents=True, exist_ok=True)

        self.model = None
        self.scaler = None

    def load_features(self, state: Optional[str] = None) -> pd.DataFrame:
        """
        Load feature data for anomaly detection

        Args:
            state: Filter by state (optional)

        Returns:
            DataFrame with features
        """

        self.log.info(f"Loading features for anomaly detection (state={state})")

        where_sql = f"WHERE l.state_name = '{state}'" if state else ""

        sql = f"""
            SELECT
                f.incident_key,
                d.full_date,
                d.day_of_week,
                d.is_weekend,
                l.state_name,
                ot.offense_category,
                ot.severity_level,

                -- Features
                f.offense_count,
                f.victim_count,
                f.property_loss_amount,
                f.is_gang_related::INT AS gang_related,
                f.is_hate_crime::INT AS hate_crime,
                f.is_cleared::INT AS cleared,

                -- Demographics
                dem.total_population AS population,
                dem.median_household_income AS median_income,
                dem.unemployment_rate

            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key
            {where_sql}
        """

        df = self.db.execute(sql).df()

        self.log.info(f"Loaded {len(df):,} records")

        return df

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """
        Prepare features for modeling

        Args:
            df: Raw DataFrame

        Returns:
            Tuple of (features DataFrame, feature names)
        """

        self.log.info("Preparing features")

        # Encode categorical variables
        df['day_of_week_num'] = df['day_of_week'].astype('category').cat.codes
        df['severity_num'] = df['severity_level'].astype('category').cat.codes

        # Select features
        feature_cols = [
            'offense_count',
            'victim_count',
            'property_loss_amount',
            'gang_related',
            'hate_crime',
            'cleared',
            'day_of_week_num',
            'severity_num',
            'population',
            'median_income',
            'unemployment_rate'
        ]

        # Handle missing values
        X = df[feature_cols].fillna(0)

        # Log transform for skewed features
        for col in ['property_loss_amount', 'population', 'median_income']:
            if col in X.columns:
                X[col] = np.log1p(X[col])

        return X, feature_cols

    def train_model(self, X: pd.DataFrame, model_name: str = 'default') -> IsolationForest:
        """
        Train Isolation Forest model

        Args:
            X: Features DataFrame
            model_name: Name to save model under

        Returns:
            Trained model
        """

        self.log.info(f"Training Isolation Forest model: {model_name}")

        # Get config
        contamination = self.config.get('ml.isolation_forest.contamination', 0.05)
        n_estimators = self.config.get('ml.isolation_forest.n_estimators', 100)
        random_state = self.config.get('ml.isolation_forest.random_state', 42)

        # Scale features
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)

        # Train Isolation Forest
        self.model = IsolationForest(
            contamination=contamination,
            n_estimators=n_estimators,
            random_state=random_state,
            n_jobs=-1
        )

        self.model.fit(X_scaled)

        # Save model and scaler
        model_file = self.models_dir / f'{model_name}_isolation_forest.pkl'
        scaler_file = self.models_dir / f'{model_name}_scaler.pkl'

        joblib.dump(self.model, model_file)
        joblib.dump(self.scaler, scaler_file)

        self.log.info(f"Model saved to: {model_file}")

        return self.model

    def predict_anomalies(self, X: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """
        Predict anomalies

        Args:
            X: Features DataFrame

        Returns:
            Tuple of (predictions, anomaly_scores)
            predictions: 1 for normal, -1 for anomaly
            anomaly_scores: Continuous score (lower = more anomalous)
        """

        if self.model is None or self.scaler is None:
            raise ValueError("Model not trained. Call train_model() first.")

        self.log.info("Detecting anomalies")

        # Scale features
        X_scaled = self.scaler.transform(X)

        # Predict
        predictions = self.model.predict(X_scaled)
        anomaly_scores = self.model.score_samples(X_scaled)

        # Normalize scores to 0-1 (higher = more anomalous)
        anomaly_scores_norm = 1 - ((anomaly_scores - anomaly_scores.min()) /
                                   (anomaly_scores.max() - anomaly_scores.min()))

        anomaly_count = (predictions == -1).sum()
        self.log.info(f"Detected {anomaly_count:,} anomalies ({anomaly_count/len(predictions)*100:.2f}%)")

        return predictions, anomaly_scores_norm

    def load_model(self, model_name: str):
        """Load saved model"""

        model_file = self.models_dir / f'{model_name}_isolation_forest.pkl'
        scaler_file = self.models_dir / f'{model_name}_scaler.pkl'

        if not model_file.exists() or not scaler_file.exists():
            raise FileNotFoundError(f"Model files not found: {model_file}")

        self.log.info(f"Loading model: {model_file}")

        self.model = joblib.load(model_file)
        self.scaler = joblib.load(scaler_file)

    def detect_and_save(self, df: pd.DataFrame, predictions: np.ndarray,
                        anomaly_scores: np.ndarray, output_file: str = 'anomalies.csv'):
        """
        Save detected anomalies to file

        Args:
            df: Original DataFrame
            predictions: Anomaly predictions
            anomaly_scores: Anomaly scores
            output_file: Output filename
        """

        # Add predictions to DataFrame
        df['is_anomaly'] = (predictions == -1).astype(int)
        df['anomaly_score'] = anomaly_scores

        # Filter anomalies
        anomalies = df[df['is_anomaly'] == 1].copy()

        # Sort by score (highest first)
        anomalies = anomalies.sort_values('anomaly_score', ascending=False)

        # Save to CSV
        output_path = self.models_dir.parent / output_file
        anomalies.to_csv(output_path, index=False)

        self.log.info(f"Saved {len(anomalies):,} anomalies to: {output_path}")

        return anomalies

    def get_anomaly_summary(self, df: pd.DataFrame, predictions: np.ndarray,
                            anomaly_scores: np.ndarray) -> Dict:
        """
        Generate anomaly summary statistics

        Args:
            df: Original DataFrame with predictions
            predictions: Anomaly predictions
            anomaly_scores: Anomaly scores

        Returns:
            Dict with summary stats
        """

        df_temp = df.copy()
        df_temp['is_anomaly'] = (predictions == -1).astype(int)
        df_temp['anomaly_score'] = anomaly_scores

        anomalies = df_temp[df_temp['is_anomaly'] == 1]

        summary = {
            'total_records': len(df_temp),
            'anomaly_count': len(anomalies),
            'anomaly_pct': len(anomalies) / len(df_temp) * 100,
            'avg_anomaly_score': anomaly_scores[predictions == -1].mean(),
            'top_states': anomalies['state_name'].value_counts().head(5).to_dict() if 'state_name' in anomalies else {},
            'top_offenses': anomalies['offense_category'].value_counts().head(5).to_dict() if 'offense_category' in anomalies else {},
            'avg_property_loss': anomalies['property_loss_amount'].mean() if 'property_loss_amount' in anomalies else 0,
        }

        return summary


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='Crime anomaly detection')
    parser.add_argument('--state', type=str, help='State to analyze (default: all)')
    parser.add_argument('--train', action='store_true', help='Train new model')
    parser.add_argument('--load', type=str, help='Load existing model')
    parser.add_argument('--save-anomalies', action='store_true', help='Save detected anomalies to CSV')

    args = parser.parse_args()

    detector = AnomalyDetector()

    # Load data
    df = detector.load_features(state=args.state)

    if len(df) == 0:
        print("ERROR: No data loaded")
        exit(1)

    # Prepare features
    X, feature_cols = detector.prepare_features(df)

    print(f"\nDataset: {len(df):,} records, {len(feature_cols)} features")
    print(f"Features: {', '.join(feature_cols)}")

    # Train or load model
    if args.train:
        print("\nTraining new model...")
        detector.train_model(X, model_name='crime_anomaly')
    elif args.load:
        print(f"\nLoading model: {args.load}")
        detector.load_model(args.load)
    else:
        print("\nTraining new model (use --load to load existing)...")
        detector.train_model(X, model_name='crime_anomaly')

    # Detect anomalies
    predictions, anomaly_scores = detector.predict_anomalies(X)

    # Summary
    summary = detector.get_anomaly_summary(df, predictions, anomaly_scores)

    print("\n" + "="*60)
    print("Anomaly Detection Results")
    print("="*60)
    print(f"Total records:     {summary['total_records']:,}")
    print(f"Anomalies found:   {summary['anomaly_count']:,} ({summary['anomaly_pct']:.2f}%)")
    print(f"Avg anomaly score: {summary['avg_anomaly_score']:.3f}")

    if summary['top_states']:
        print("\nTop states with anomalies:")
        for state, count in list(summary['top_states'].items())[:5]:
            print(f"  {state}: {count}")

    if summary['top_offenses']:
        print("\nTop offense types:")
        for offense, count in list(summary['top_offenses'].items())[:5]:
            print(f"  {offense}: {count}")

    print("="*60)

    # Save anomalies
    if args.save_anomalies:
        detector.detect_and_save(df, predictions, anomaly_scores)
        print("\nAnomalies saved to CSV")


if __name__ == '__main__':
    main()
