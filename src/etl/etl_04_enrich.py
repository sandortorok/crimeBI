"""
ETL-4: Enrich Job
==================
Enriches crime data with Census Bureau demographics

Features:
- Fetch demographic data from Census API
- Merge with crime data by state/county
- Calculate crime rates (per 100k population)
- Add socioeconomic indicators
"""

import sys
import json
from pathlib import Path
from typing import Dict, List, Optional
import time
import requests
from tenacity import retry, stop_after_attempt, wait_exponential
import pandas as pd
import duckdb

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger, log_etl_start, log_etl_end
from utils.db_connector import get_db


class CensusAPIClient:
    """Client for US Census Bureau API"""

    def __init__(self, api_key: str):
        self.config = get_config()
        self.log = get_logger('etl.enrich.census')
        self.api_key = api_key
        self.base_url = self.config.get('census.base_url', 'https://api.census.gov/data')
        self.session = requests.Session()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=4, max=10))
    def fetch_acs_data(self, year: int, variables: List[str], geography: str = 'state:*') -> pd.DataFrame:
        """
        Fetch American Community Survey data

        Args:
            year: Census year (e.g., 2023)
            variables: List of variable codes (e.g., ['B01003_001E'])
            geography: Geographic level (e.g., 'state:*', 'county:*')

        Returns:
            DataFrame with census data
        """
        self.log.info(f"Fetching ACS data for year {year}, geography: {geography}")

        # Build API URL
        dataset = 'acs/acs5'  # 5-year estimates
        url = f"{self.base_url}/{year}/{dataset}"

        params = {
            'get': ','.join(['NAME'] + variables),
            'for': geography,
            'key': self.api_key
        }

        try:
            response = self.session.get(url, params=params, timeout=30)
            response.raise_for_status()

            data = response.json()

            # Convert to DataFrame
            df = pd.DataFrame(data[1:], columns=data[0])

            self.log.info(f"Successfully fetched {len(df)} records")
            return df

        except requests.exceptions.RequestException as e:
            self.log.error(f"Census API error: {e}")
            raise

    def get_state_demographics(self, year: int) -> pd.DataFrame:
        """Get state-level demographic data"""

        variables = [
            'B01003_001E',  # Total population
            'B19013_001E',  # Median household income
            'B23025_005E',  # Unemployment count
            'B23025_003E',  # In labor force
            'B15003_022E',  # Bachelor's degree
            'B15003_001E',  # Total population 25+
            'B03002_003E',  # White alone, not Hispanic
            'B03002_004E',  # Black alone, not Hispanic
            'B03002_012E',  # Hispanic or Latino
        ]

        df = self.fetch_acs_data(year, variables, geography='state:*')

        # Rename columns
        df = df.rename(columns={
            'NAME': 'state_name',
            'state': 'state_code',
            'B01003_001E': 'population',
            'B19013_001E': 'median_income',
            'B23025_005E': 'unemployed',
            'B23025_003E': 'labor_force',
            'B15003_022E': 'bachelor_degree',
            'B15003_001E': 'pop_25_plus',
            'B03002_003E': 'white_alone',
            'B03002_004E': 'black_alone',
            'B03002_012E': 'hispanic_latino',
        })

        # Calculate derived metrics
        df['unemployment_rate'] = (pd.to_numeric(df['unemployed']) /
                                   pd.to_numeric(df['labor_force']) * 100)
        df['education_rate'] = (pd.to_numeric(df['bachelor_degree']) /
                                pd.to_numeric(df['pop_25_plus']) * 100)

        # Convert numeric columns
        numeric_cols = ['population', 'median_income', 'unemployed', 'labor_force',
                        'bachelor_degree', 'pop_25_plus', 'white_alone', 'black_alone',
                        'hispanic_latino']
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors='coerce')

        df['year'] = year

        return df

    def get_county_demographics(self, year: int, state_code: str = '*') -> pd.DataFrame:
        """Get county-level demographic data"""

        variables = [
            'B01003_001E',  # Total population
            'B19013_001E',  # Median household income
        ]

        geography = f'county:*&in=state:{state_code}'
        df = self.fetch_acs_data(year, variables, geography=geography)

        # Rename columns
        df = df.rename(columns={
            'NAME': 'county_name',
            'state': 'state_code',
            'county': 'county_code',
            'B01003_001E': 'population',
            'B19013_001E': 'median_income',
        })

        # Convert numeric
        df['population'] = pd.to_numeric(df['population'], errors='coerce')
        df['median_income'] = pd.to_numeric(df['median_income'], errors='coerce')
        df['year'] = year

        return df


class DataEnricher:
    """Enrich crime data with demographics"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.enrich')
        self.db = get_db()

        # Census API
        api_key = self.config.get('etl.enrich.census_api_key')
        if not api_key or api_key.startswith('${'):
            self.log.warning("Census API key not configured. Using mock data.")
            self.census_client = None
        else:
            self.census_client = CensusAPIClient(api_key)

        self.stats = {
            'states_enriched': 0,
            'counties_enriched': 0,
            'records_updated': 0,
        }

    def create_demographics_dimension(self):
        """Create dim_demographics table in DWH"""

        self.log.info("Creating dim_demographics table")

        ddl = """
        CREATE TABLE IF NOT EXISTS dim_demographics (
            demographics_key INTEGER PRIMARY KEY,
            state_code VARCHAR(2),
            county_code VARCHAR(3),
            state_name VARCHAR(100),
            county_name VARCHAR(100),
            year INTEGER,

            -- Population
            population INTEGER,
            population_density FLOAT,

            -- Economic
            median_income INTEGER,
            poverty_rate FLOAT,
            unemployment_rate FLOAT,

            -- Education
            education_rate FLOAT,

            -- Demographics
            white_pct FLOAT,
            black_pct FLOAT,
            hispanic_pct FLOAT,

            -- Metadata
            valid_from DATE,
            valid_to DATE,
            is_current BOOLEAN,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """

        self.db.execute(ddl)
        self.log.info("dim_demographics table created")

    def load_state_demographics(self, year: int):
        """Load state-level demographics into DWH"""

        self.log.info(f"Loading state demographics for year {year}")

        if not self.census_client:
            self.log.warning("Skipping - no Census API client")
            return

        # Fetch from Census API
        df = self.census_client.get_state_demographics(year)

        # Prepare for loading
        df['demographics_key'] = range(1000000, 1000000 + len(df))
        df['valid_from'] = f'{year}-01-01'
        df['valid_to'] = '9999-12-31'
        df['is_current'] = True

        # Calculate percentages
        total_pop = df['population']
        df['white_pct'] = (df['white_alone'] / total_pop * 100).round(2)
        df['black_pct'] = (df['black_alone'] / total_pop * 100).round(2)
        df['hispanic_pct'] = (df['hispanic_latino'] / total_pop * 100).round(2)

        # Select columns for insert
        insert_cols = [
            'demographics_key', 'state_code', 'state_name', 'year',
            'population', 'median_income', 'unemployment_rate', 'education_rate',
            'white_pct', 'black_pct', 'hispanic_pct', 'valid_from', 'valid_to', 'is_current'
        ]

        df_insert = df[insert_cols].copy()

        # Insert into DuckDB
        self.db.execute("DELETE FROM dim_demographics WHERE year = ? AND county_code IS NULL",
                       [year])
        self.db.register('temp_demographics', df_insert)
        self.db.execute("""
            INSERT INTO dim_demographics
            SELECT * FROM temp_demographics
        """)

        self.stats['states_enriched'] = len(df)
        self.log.info(f"Loaded {len(df)} state demographics records")

    def calculate_crime_rates(self):
        """Calculate crime rates per 100k population"""

        self.log.info("Calculating crime rates")

        sql = """
        -- Create or replace crime_rates mart
        CREATE OR REPLACE TABLE crime_rates AS
        SELECT
            f.incident_key,
            f.date_key,
            l.state_name,
            l.county_name,
            d.total_population AS population,
            f.offense_count,

            -- Crime rate per 100k population
            CASE
                WHEN d.total_population > 0 THEN
                    (f.offense_count::FLOAT / d.total_population * 100000)
                ELSE NULL
            END AS crime_rate_per_100k,

            -- Property loss per capita
            CASE
                WHEN d.total_population > 0 THEN
                    (f.property_loss_amount::FLOAT / d.total_population)
                ELSE NULL
            END AS property_loss_per_capita,

            d.median_household_income AS median_income,
            d.unemployment_rate,
            d.bachelors_degree_rate AS education_rate

        FROM fact_crime_incidents f
        INNER JOIN dim_location l ON f.location_key = l.location_key
        LEFT JOIN dim_demographics d
            ON l.state_code = d.state_code
            AND YEAR(f.incident_date) = d.year
        WHERE f.offense_count > 0
        """

        self.db.execute(sql)

        count = self.db.execute("SELECT COUNT(*) FROM crime_rates").fetchone()[0]
        self.stats['records_updated'] = count
        self.log.info(f"Calculated crime rates for {count} incidents")

    def enrich_fact_table(self):
        """Add demographics_key foreign key to fact table"""

        self.log.info("Enriching fact_crime_incidents with demographics")

        # Add demographics_key column if not exists
        self.db.execute("""
            ALTER TABLE fact_crime_incidents
            ADD COLUMN IF NOT EXISTS demographics_key INTEGER
        """)

        # Update with demographics key
        # Note: Since demographics table is empty (no Census API key), this won't update anything yet
        self.db.execute("""
            UPDATE fact_crime_incidents f
            SET demographics_key = d.demographics_key
            FROM dim_location l
            LEFT JOIN dim_demographics d
                ON l.state_code = d.state_code
            WHERE f.location_key = l.location_key
              AND f.demographics_key IS NULL
              AND d.demographics_key IS NOT NULL
        """)

        self.log.info("Fact table enriched with demographics")

    def run(self, years: List[int] = None):
        """Run enrichment pipeline"""

        log_etl_start('ETL-4: Enrich')

        try:
            # Default to config years
            if not years:
                years = self.config.get('etl.extract.years', [2024])

            self.log.info(f"Starting enrichment for years: {years}")

            # Step 1: Create demographics dimension
            self.create_demographics_dimension()

            # Step 2: Load state demographics
            if self.census_client:
                for year in years:
                    self.load_state_demographics(year)
            else:
                self.log.warning("Skipping Census data fetch - no API key")

            # Step 3: Enrich fact table
            self.enrich_fact_table()

            # Step 4: Calculate crime rates
            self.calculate_crime_rates()

            log_etl_end('ETL-4: Enrich')

            return self.stats

        except Exception as e:
            self.log.error(f"Enrichment failed: {e}", exc_info=True)
            raise


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='ETL-4: Enrich crime data with demographics')
    parser.add_argument('--years', type=str, help='Comma-separated years (e.g., 2020,2021,2022)')
    parser.add_argument('--skip-census', action='store_true', help='Skip Census API calls')

    args = parser.parse_args()

    # Parse years
    years = None
    if args.years:
        years = [int(y.strip()) for y in args.years.split(',')]

    # Run enrichment
    enricher = DataEnricher()

    if args.skip_census:
        enricher.census_client = None

    stats = enricher.run(years=years)

    print("\n" + "="*60)
    print("ETL-4: Enrich - Completed Successfully")
    print("="*60)
    print(f"States enriched:   {stats['states_enriched']}")
    print(f"Counties enriched: {stats['counties_enriched']}")
    print(f"Records updated:   {stats['records_updated']}")
    print("="*60)


if __name__ == '__main__':
    main()
