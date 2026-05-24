"""
ML Module: Crime Risk Prediction
==================================
XGBoost-based crime risk classification

Features:
- County-level risk scores (Low/Medium/High)
- Feature importance analysis
- Multi-class classification
- Risk mapping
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

# ML imports
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import classification_report, confusion_matrix
import xgboost as xgb


class CrimeRiskPredictor:
    """Predict crime risk levels"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('ml.risk')
        self.db = get_db()

        # Model storage
        self.models_dir = Path(self.config.get_path('ml.models.path'))
        self.models_dir.mkdir(parents=True, exist_ok=True)

        self.model = None
        self.label_encoder = None

    def load_training_data(self) -> pd.DataFrame:
        """
        Load county-level aggregated data for training

        Returns:
            DataFrame with features and target
        """

        self.log.info("Loading training data")

        sql = """
            SELECT
                l.state_name,
                l.county_name,
                d.year,

                -- Crime metrics (features)
                COUNT(DISTINCT f.incident_key) AS incident_count,
                SUM(f.offense_count) AS total_offenses,
                SUM(f.victim_count) AS total_victims,
                SUM(f.property_loss_amount) AS total_property_loss,
                SUM(CASE WHEN f.is_gang_related THEN 1 ELSE 0 END) AS gang_crimes,
                SUM(CASE WHEN f.is_hate_crime THEN 1 ELSE 0 END) AS hate_crimes,
                SUM(CASE WHEN ot.severity_level = 'High' THEN 1 ELSE 0 END) AS high_severity_count,

                -- Clearance rate
                AVG(CASE WHEN f.is_cleared THEN 1.0 ELSE 0.0 END) AS clearance_rate,

                -- Demographics (features)
                AVG(dem.total_population) AS population,
                AVG(dem.median_household_income) AS median_income,
                AVG(dem.unemployment_rate) AS unemployment_rate,
                AVG(dem.bachelors_degree_rate) AS education_rate,

                -- Crime rate (will be used to create target)
                CASE WHEN AVG(dem.total_population) > 0
                    THEN SUM(f.offense_count)::FLOAT / AVG(dem.total_population) * 100000
                    ELSE 0
                END AS crime_rate_per_100k

            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            INNER JOIN dim_location l ON f.location_key = l.location_key
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key

            WHERE dem.total_population IS NOT NULL
              AND dem.total_population > 10000  -- Filter small counties

            GROUP BY l.state_name, l.county_name, d.year

            HAVING COUNT(DISTINCT f.incident_key) >= 100  -- Min incidents threshold
        """

        df = self.db.execute(sql).df()

        self.log.info(f"Loaded {len(df):,} county-year records")

        return df

    def create_risk_labels(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create risk level labels based on crime rate

        Args:
            df: DataFrame with crime_rate_per_100k

        Returns:
            DataFrame with 'risk_level' column
        """

        self.log.info("Creating risk level labels")

        # Define risk thresholds (based on percentiles)
        low_threshold = df['crime_rate_per_100k'].quantile(0.33)
        high_threshold = df['crime_rate_per_100k'].quantile(0.67)

        def assign_risk(rate):
            if rate <= low_threshold:
                return 'Low'
            elif rate <= high_threshold:
                return 'Medium'
            else:
                return 'High'

        df['risk_level'] = df['crime_rate_per_100k'].apply(assign_risk)

        # Log distribution
        risk_dist = df['risk_level'].value_counts()
        self.log.info(f"Risk distribution: {risk_dist.to_dict()}")

        return df

    def prepare_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.Series, List[str]]:
        """
        Prepare features and target

        Args:
            df: Raw DataFrame

        Returns:
            Tuple of (X, y, feature_names)
        """

        self.log.info("Preparing features")

        # Select features
        feature_cols = [
            'incident_count',
            'total_offenses',
            'total_victims',
            'total_property_loss',
            'gang_crimes',
            'hate_crimes',
            'high_severity_count',
            'clearance_rate',
            'population',
            'median_income',
            'unemployment_rate',
            'education_rate'
        ]

        X = df[feature_cols].copy()

        # Handle missing values
        X = X.fillna(0)

        # Log transform skewed features
        for col in ['total_property_loss', 'population', 'median_income']:
            if col in X.columns:
                X[col] = np.log1p(X[col])

        # Target variable
        y = df['risk_level']

        return X, y, feature_cols

    def train_model(self, X: pd.DataFrame, y: pd.Series, model_name: str = 'default') -> xgb.XGBClassifier:
        """
        Train XGBoost classifier

        Args:
            X: Features
            y: Target (risk levels)
            model_name: Model name

        Returns:
            Trained model
        """

        self.log.info(f"Training XGBoost model: {model_name}")

        # Encode labels
        self.label_encoder = LabelEncoder()
        y_encoded = self.label_encoder.fit_transform(y)

        # Get config
        max_depth = self.config.get('ml.xgboost.max_depth', 6)
        learning_rate = self.config.get('ml.xgboost.learning_rate', 0.1)
        n_estimators = self.config.get('ml.xgboost.n_estimators', 100)
        random_state = self.config.get('ml.xgboost.random_state', 42)

        # Train/test split
        X_train, X_test, y_train, y_test = train_test_split(
            X, y_encoded, test_size=0.2, random_state=random_state, stratify=y_encoded
        )

        # Train XGBoost
        self.model = xgb.XGBClassifier(
            objective='multi:softprob',
            num_class=3,
            max_depth=max_depth,
            learning_rate=learning_rate,
            n_estimators=n_estimators,
            random_state=random_state,
            n_jobs=-1
        )

        self.model.fit(X_train, y_train)

        # Evaluate
        y_pred = self.model.predict(X_test)
        accuracy = (y_pred == y_test).mean()

        self.log.info(f"Model accuracy: {accuracy:.3f}")

        # Save model and encoder
        model_file = self.models_dir / f'{model_name}_xgboost.pkl'
        encoder_file = self.models_dir / f'{model_name}_label_encoder.pkl'

        joblib.dump(self.model, model_file)
        joblib.dump(self.label_encoder, encoder_file)

        self.log.info(f"Model saved to: {model_file}")

        # Print classification report
        y_pred_labels = self.label_encoder.inverse_transform(y_pred)
        y_test_labels = self.label_encoder.inverse_transform(y_test)

        print("\nClassification Report:")
        print(classification_report(y_test_labels, y_pred_labels))

        return self.model

    def predict_risk(self, X: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """
        Predict risk levels

        Args:
            X: Features

        Returns:
            Tuple of (predictions, probabilities)
        """

        if self.model is None or self.label_encoder is None:
            raise ValueError("Model not trained. Call train_model() first.")

        self.log.info("Predicting risk levels")

        # Predict
        predictions_encoded = self.model.predict(X)
        predictions = self.label_encoder.inverse_transform(predictions_encoded)

        # Probabilities
        probabilities = self.model.predict_proba(X)

        return predictions, probabilities

    def get_feature_importance(self, feature_names: List[str]) -> pd.DataFrame:
        """
        Get feature importance scores

        Args:
            feature_names: List of feature names

        Returns:
            DataFrame with feature importances
        """

        if self.model is None:
            raise ValueError("Model not trained")

        importance = self.model.feature_importances_

        df_importance = pd.DataFrame({
            'feature': feature_names,
            'importance': importance
        }).sort_values('importance', ascending=False)

        return df_importance

    def load_model(self, model_name: str):
        """Load saved model"""

        model_file = self.models_dir / f'{model_name}_xgboost.pkl'
        encoder_file = self.models_dir / f'{model_name}_label_encoder.pkl'

        if not model_file.exists() or not encoder_file.exists():
            raise FileNotFoundError(f"Model files not found: {model_file}")

        self.log.info(f"Loading model: {model_file}")

        self.model = joblib.load(model_file)
        self.label_encoder = joblib.load(encoder_file)


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='Crime risk prediction')
    parser.add_argument('--train', action='store_true', help='Train new model')
    parser.add_argument('--load', type=str, help='Load existing model')
    parser.add_argument('--predict', action='store_true', help='Generate predictions')

    args = parser.parse_args()

    predictor = CrimeRiskPredictor()

    # Load training data
    df = predictor.load_training_data()

    if len(df) == 0:
        print("ERROR: No training data available")
        exit(1)

    # Create risk labels
    df = predictor.create_risk_labels(df)

    # Prepare features
    X, y, feature_cols = predictor.prepare_features(df)

    print(f"\nDataset: {len(df):,} records, {len(feature_cols)} features")

    # Train or load
    if args.train:
        print("\nTraining new model...")
        predictor.train_model(X, y, model_name='crime_risk')
    elif args.load:
        print(f"\nLoading model: {args.load}")
        predictor.load_model(args.load)
    else:
        print("\nTraining new model...")
        predictor.train_model(X, y, model_name='crime_risk')

    # Feature importance
    importance = predictor.get_feature_importance(feature_cols)
    print("\nTop 10 Important Features:")
    print(importance.head(10).to_string(index=False))

    # Predictions
    if args.predict:
        predictions, probabilities = predictor.predict_risk(X)

        # Add to DataFrame
        df['predicted_risk'] = predictions
        df['risk_prob_low'] = probabilities[:, 0]
        df['risk_prob_medium'] = probabilities[:, 1]
        df['risk_prob_high'] = probabilities[:, 2]

        # Save predictions
        output_file = predictor.models_dir.parent / 'risk_predictions.csv'
        df.to_csv(output_file, index=False)

        print(f"\nPredictions saved to: {output_file}")


if __name__ == '__main__':
    main()
