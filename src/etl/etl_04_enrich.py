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
from utils.schema_ddl import CREATE_DIM_DEMOGRAPHICS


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

        # Convert numeric columns first so derived metrics use coerced values.
        numeric_cols = ['population', 'median_income', 'unemployed', 'labor_force',
                        'bachelor_degree', 'pop_25_plus', 'white_alone', 'black_alone',
                        'hispanic_latino']
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors='coerce')

        # Derived metrics with explicit divide-by-zero / NaN guards.
        labor_force = df['labor_force'].where(df['labor_force'] > 0)
        pop_25_plus = df['pop_25_plus'].where(df['pop_25_plus'] > 0)
        df['unemployment_rate'] = (df['unemployed'] / labor_force * 100)
        df['education_rate'] = (df['bachelor_degree'] / pop_25_plus * 100)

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

        self.db.execute(CREATE_DIM_DEMOGRAPHICS)

        schema = self.db.get_schema('dim_demographics')
        required_columns = [
            'demographics_key',
            'state_code',
            'county_code',
            'year',
            'total_population',
            'median_household_income',
            'unemployment_rate',
            'bachelors_degree_rate',
            'percent_white',
            'percent_black',
            'percent_hispanic',
            'data_source',
            'last_updated_date',
        ]
        missing_columns = [col for col in required_columns if col not in schema]
        if missing_columns:
            raise RuntimeError(
                "dim_demographics schema is incompatible. "
                f"Missing columns: {', '.join(missing_columns)}"
            )

        self.log.info("dim_demographics table created")

    def _next_demographics_key(self) -> int:
        """Get the next demographics surrogate key from the existing table."""
        try:
            result = self.db.execute(
                "SELECT COALESCE(MAX(demographics_key), 999999) + 1 FROM dim_demographics"
            ).fetchone()
            return int(result[0])
        except Exception:
            return 1000000

    def _state_name_to_code(self) -> Dict[str, str]:
        """Build state name -> USPS code lookup from loaded locations or NIBRS refs."""
        lookup: Dict[str, str] = {}

        try:
            locations = self.db.query_df("""
                SELECT DISTINCT state_name, state_code
                FROM dim_location
                WHERE state_name IS NOT NULL
                  AND state_code IS NOT NULL
            """)
            lookup.update(dict(zip(locations['state_name'], locations['state_code'])))
        except Exception as e:
            self.log.debug(f"Could not read state lookup from dim_location: {e}")

        if lookup:
            return lookup

        try:
            raw_dir = Path(self.config.get_path('paths.raw.nibrs_extracted'))
            ref_files = list(raw_dir.rglob("REF_STATE.csv"))
            if ref_files:
                ref_states = pd.read_csv(ref_files[0], dtype=str)
                lookup.update(
                    dict(zip(ref_states['state_name'], ref_states['state_postal_abbr']))
                )
        except Exception as e:
            self.log.debug(f"Could not read REF_STATE lookup: {e}")

        return lookup

    def load_state_demographics(self, year: int):
        """Load state-level demographics into DWH (idempotent)."""

        self.log.info(f"Loading state demographics for year {year}")

        if not self.census_client:
            self.log.warning("Skipping - no Census API client")
            return

        # Fetch from Census API
        df = self.census_client.get_state_demographics(year)

        # Prepare for loading
        state_lookup = self._state_name_to_code()
        if state_lookup:
            df['state_code'] = df['state_name'].map(state_lookup).fillna(df['state_code'])

        # Calculate percentages with safe denominator handling.
        total_pop = pd.to_numeric(df['population'], errors='coerce').where(
            pd.to_numeric(df['population'], errors='coerce') > 0
        )
        df['white_pct'] = (df['white_alone'] / total_pop * 100).round(2)
        df['black_pct'] = (df['black_alone'] / total_pop * 100).round(2)
        df['hispanic_pct'] = (df['hispanic_latino'] / total_pop * 100).round(2)

        # Look up existing keys for (state, year) at state level so we can update in
        # place instead of DELETE-then-INSERT (which would orphan fact_crime_incidents
        # demographics_key FKs that already point at these rows).
        try:
            existing = self.db.query_df(
                """
                SELECT state_code, demographics_key
                FROM dim_demographics
                WHERE year = ? AND county_code IS NULL
                """,
                (year,),
            )
            existing_keys = dict(zip(existing['state_code'], existing['demographics_key'])) \
                if not existing.empty else {}
        except Exception as e:
            self.log.debug(f"Could not read existing demographics: {e}")
            existing_keys = {}

        # Assign keys: reuse existing where present, allocate new otherwise.
        next_key = self._next_demographics_key()
        keys: List[int] = []
        new_state_codes: List[str] = []
        for state_code in df['state_code']:
            if state_code in existing_keys:
                keys.append(int(existing_keys[state_code]))
            else:
                keys.append(next_key)
                new_state_codes.append(state_code)
                next_key += 1
        df['demographics_key'] = keys

        df_full = pd.DataFrame({
            'demographics_key': df['demographics_key'],
            'state_code': df['state_code'],
            'county_code': None,
            'year': df['year'],
            'total_population': df['population'],
            'median_household_income': df['median_income'],
            'unemployment_rate': df['unemployment_rate'].round(2),
            'poverty_rate': None,
            'bachelors_degree_rate': df['education_rate'].round(2),
            'population_density': None,
            'percent_white': df['white_pct'],
            'percent_black': df['black_pct'],
            'percent_hispanic': df['hispanic_pct'],
            'percent_asian': None,
            'percent_other': None,
            'median_age': None,
            'urban_rural_code': None,
            'data_source': f'Census ACS 5-year {year}',
            'last_updated_date': pd.Timestamp.now('UTC').date(),
        })

        # UPDATE existing rows in place (preserves demographics_key references).
        existing_mask = df_full['state_code'].isin(existing_keys.keys())
        update_rows = df_full[existing_mask]
        if not update_rows.empty:
            update_cols = [
                'total_population', 'median_household_income', 'unemployment_rate',
                'bachelors_degree_rate', 'percent_white', 'percent_black',
                'percent_hispanic', 'data_source', 'last_updated_date',
            ]
            set_clause = ", ".join(f"{c} = ?" for c in update_cols)
            sql = f"UPDATE dim_demographics SET {set_clause} WHERE demographics_key = ?"
            for _, row in update_rows.iterrows():
                params = tuple(row[c] for c in update_cols) + (int(row['demographics_key']),)
                self.db.execute(sql, params)

        # INSERT only the genuinely new (state, year) rows.
        insert_rows = df_full[~existing_mask]
        if not insert_rows.empty:
            self.db.insert_dataframe('dim_demographics', insert_rows)

        self.stats['states_enriched'] = len(df_full)
        self.log.info(
            f"Loaded {len(df_full)} state demographics records "
            f"({len(insert_rows)} inserted, {len(update_rows)} updated)"
        )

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

        self.db.execute("""
            UPDATE fact_crime_incidents
            SET demographics_key = sub.demographics_key
            FROM (
                SELECT f.incident_key, d.demographics_key
                FROM fact_crime_incidents f
                JOIN dim_location l ON f.location_key = l.location_key
                JOIN dim_demographics d
                    ON l.state_code = d.state_code
                   AND d.county_code IS NULL
                   AND YEAR(f.incident_date) = d.year
                WHERE d.demographics_key IS NOT NULL
            ) sub
            WHERE fact_crime_incidents.incident_key = sub.incident_key
              AND fact_crime_incidents.demographics_key IS NULL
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
