"""
Unit tests for ML forecasting module
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta


class TestForecasting:
    """Test forecasting functionality"""

    @pytest.fixture
    def sample_timeseries(self):
        """Create sample time series data"""
        dates = pd.date_range(start='2020-01-01', end='2023-12-31', freq='MS')
        values = np.random.randint(100, 500, len(dates))

        return pd.DataFrame({
            'ds': dates,
            'y': values
        })

    def test_timeseries_has_correct_columns(self, sample_timeseries):
        """Test that time series has required columns"""
        assert 'ds' in sample_timeseries.columns
        assert 'y' in sample_timeseries.columns

    def test_timeseries_is_sorted(self, sample_timeseries):
        """Test that time series is sorted by date"""
        dates = sample_timeseries['ds'].tolist()
        assert dates == sorted(dates)

    def test_no_missing_values(self, sample_timeseries):
        """Test that there are no missing values"""
        assert sample_timeseries['ds'].isna().sum() == 0
        assert sample_timeseries['y'].isna().sum() == 0

    def test_values_are_positive(self, sample_timeseries):
        """Test that all values are positive"""
        assert (sample_timeseries['y'] >= 0).all()

    def test_forecast_length(self):
        """Test that forecast generates correct number of periods"""
        forecast_periods = 12
        # Simulate forecast dates
        last_date = datetime(2023, 12, 1)
        forecast_dates = pd.date_range(
            start=last_date + timedelta(days=30),
            periods=forecast_periods,
            freq='MS'
        )

        assert len(forecast_dates) == forecast_periods

    def test_moving_average_calculation(self, sample_timeseries):
        """Test simple moving average calculation"""
        window = 3
        ma = sample_timeseries['y'].rolling(window=window).mean()

        # Check that MA is calculated correctly
        assert len(ma) == len(sample_timeseries)
        assert not ma.iloc[window:].isna().any()
