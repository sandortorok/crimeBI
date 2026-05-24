"""
ETL-5: Load Marts Job
======================
Creates aggregated data marts for reporting and analytics

Features:
- Daily/Weekly/Monthly/Yearly aggregations
- Crime hotspots identification
- KPI calculations
- Top offenses and trends
"""

import sys
from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd
import duckdb
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger, log_etl_start, log_etl_end
from utils.db_connector import get_db


class MartsLoader:
    """Load aggregated data marts"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.marts')
        self.db = get_db()

        # Output directory for Parquet files
        self.marts_dir = Path(self.config.get_path('paths.marts.base'))
        self.marts_dir.mkdir(parents=True, exist_ok=True)

        self.stats = {
            'marts_created': 0,
            'total_records': 0,
        }

    def create_daily_mart(self):
        """Daily crime aggregations"""

        self.log.info("Creating daily crime mart")

        sql = """
        CREATE OR REPLACE TABLE mart_daily_crimes AS
        SELECT
            d.full_date,
            d.year,
            d.month,
            d.day,
            d.day_of_week,
            l.state_name,
            l.county_name,
            ot.offense_category,
            ot.severity_level,

            -- Metrics
            COUNT(DISTINCT f.incident_key) AS incident_count,
            COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END) AS cleared_count,
            SUM(f.offense_count) AS total_offenses,
            SUM(f.victim_count) AS total_victims,
            SUM(f.property_loss_amount) AS total_property_loss,

            -- Flags
            SUM(CASE WHEN f.is_gang_related THEN 1 ELSE 0 END) AS gang_related_count,
            SUM(CASE WHEN f.is_hate_crime THEN 1 ELSE 0 END) AS hate_crime_count,

            -- Rates
            AVG(CASE WHEN dem.total_population > 0
                THEN (f.offense_count::FLOAT / dem.total_population * 100000)
                ELSE NULL END) AS avg_crime_rate_per_100k

        FROM fact_crime_incidents f
        INNER JOIN dim_date d ON f.date_key = d.date_key
        INNER JOIN dim_location l ON f.location_key = l.location_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
        LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key

        GROUP BY
            d.full_date, d.year, d.month, d.day, d.day_of_week,
            l.state_name, l.county_name,
            ot.offense_category, ot.severity_level
        """

        self.db.execute(sql)

        # Export to Parquet
        self.db.execute(f"""
            COPY mart_daily_crimes
            TO '{self.marts_dir}/daily_crimes.parquet'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)

        count = self.db.execute("SELECT COUNT(*) FROM mart_daily_crimes").fetchone()[0]
        self.log.info(f"Created mart_daily_crimes with {count:,} records")
        self.stats['total_records'] += count
        self.stats['marts_created'] += 1

    def create_monthly_mart(self):
        """Monthly crime aggregations"""

        self.log.info("Creating monthly crime mart")

        sql = """
        CREATE OR REPLACE TABLE mart_monthly_crimes AS
        SELECT
            d.year,
            d.month,
            d.year || '-' || LPAD(d.month::VARCHAR, 2, '0') AS year_month,
            l.state_name,
            ot.offense_category,

            -- Metrics
            COUNT(DISTINCT f.incident_key) AS incident_count,
            SUM(f.offense_count) AS total_offenses,
            SUM(f.victim_count) AS total_victims,
            SUM(f.property_loss_amount) AS total_property_loss,

            -- Clearance rate
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END) /
                  NULLIF(COUNT(DISTINCT f.incident_key), 0), 2) AS clearance_rate_pct,

            -- Crime rate
            AVG(CASE WHEN dem.total_population > 0
                THEN (f.offense_count::FLOAT / dem.total_population * 100000)
                ELSE NULL END) AS avg_crime_rate_per_100k,

            -- Demographics
            AVG(dem.median_household_income) AS avg_median_income,
            AVG(dem.unemployment_rate) AS avg_unemployment_rate

        FROM fact_crime_incidents f
        INNER JOIN dim_date d ON f.date_key = d.date_key
        INNER JOIN dim_location l ON f.location_key = l.location_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
        LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key

        GROUP BY d.year, d.month, l.state_name, ot.offense_category
        ORDER BY d.year, d.month, l.state_name, ot.offense_category
        """

        self.db.execute(sql)

        # Export to Parquet
        self.db.execute(f"""
            COPY mart_monthly_crimes
            TO '{self.marts_dir}/monthly_crimes.parquet'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)

        count = self.db.execute("SELECT COUNT(*) FROM mart_monthly_crimes").fetchone()[0]
        self.log.info(f"Created mart_monthly_crimes with {count:,} records")
        self.stats['total_records'] += count
        self.stats['marts_created'] += 1

    def create_yearly_mart(self):
        """Yearly crime aggregations"""

        self.log.info("Creating yearly crime mart")

        sql = """
        CREATE OR REPLACE TABLE mart_yearly_crimes AS
        SELECT
            d.year,
            l.state_name,
            ot.offense_category,
            ot.severity_level,

            -- Metrics
            COUNT(DISTINCT f.incident_key) AS incident_count,
            SUM(f.offense_count) AS total_offenses,
            SUM(f.victim_count) AS total_victims,
            SUM(f.property_loss_amount) AS total_property_loss,

            -- Rates
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END) /
                  NULLIF(COUNT(DISTINCT f.incident_key), 0), 2) AS clearance_rate_pct,

            AVG(CASE WHEN dem.total_population > 0
                THEN (f.offense_count::FLOAT / dem.total_population * 100000)
                ELSE NULL END) AS crime_rate_per_100k,

            -- YoY Change (calculated separately)
            NULL::FLOAT AS yoy_change_pct

        FROM fact_crime_incidents f
        INNER JOIN dim_date d ON f.date_key = d.date_key
        INNER JOIN dim_location l ON f.location_key = l.location_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
        LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key

        GROUP BY d.year, l.state_name, ot.offense_category, ot.severity_level
        ORDER BY d.year, l.state_name, ot.offense_category
        """

        self.db.execute(sql)

        # Calculate YoY change
        self.db.execute("""
            UPDATE mart_yearly_crimes y
            SET yoy_change_pct = ROUND(
                100.0 * (y.incident_count - prev.incident_count) /
                NULLIF(prev.incident_count, 0), 2
            )
            FROM mart_yearly_crimes prev
            WHERE y.state_name = prev.state_name
              AND y.offense_category = prev.offense_category
              AND y.year = prev.year + 1
        """)

        # Export to Parquet
        self.db.execute(f"""
            COPY mart_yearly_crimes
            TO '{self.marts_dir}/yearly_crimes.parquet'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)

        count = self.db.execute("SELECT COUNT(*) FROM mart_yearly_crimes").fetchone()[0]
        self.log.info(f"Created mart_yearly_crimes with {count:,} records")
        self.stats['total_records'] += count
        self.stats['marts_created'] += 1

    def create_hotspots_mart(self):
        """Crime hotspots by location"""

        self.log.info("Creating crime hotspots mart")

        top_n = self.config.get('etl.load_marts.top_n_hotspots', 100)

        sql = f"""
        CREATE OR REPLACE TABLE mart_crime_hotspots AS
        SELECT
            l.state_name,
            l.county_name,
            l.agency_name,
            l.latitude,
            l.longitude,

            -- Metrics
            COUNT(DISTINCT f.incident_key) AS incident_count,
            SUM(f.offense_count) AS total_offenses,
            SUM(f.victim_count) AS total_victims,
            SUM(f.property_loss_amount) AS total_property_loss,

            -- Crime rate
            CASE WHEN dem.total_population > 0
                THEN ROUND(SUM(f.offense_count)::FLOAT / dem.total_population * 100000, 2)
                ELSE NULL
            END AS crime_rate_per_100k,

            -- Demographics
            dem.total_population AS population,
            dem.median_household_income AS median_income,
            dem.unemployment_rate,

            -- Severity distribution
            SUM(CASE WHEN ot.severity_level = 'High' THEN 1 ELSE 0 END) AS high_severity_count,
            SUM(CASE WHEN ot.severity_level = 'Medium' THEN 1 ELSE 0 END) AS medium_severity_count,
            SUM(CASE WHEN ot.severity_level = 'Low' THEN 1 ELSE 0 END) AS low_severity_count,

            -- Hotspot rank
            RANK() OVER (ORDER BY COUNT(DISTINCT f.incident_key) DESC) AS hotspot_rank

        FROM fact_crime_incidents f
        INNER JOIN dim_location l ON f.location_key = l.location_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
        LEFT JOIN dim_demographics dem ON f.demographics_key = dem.demographics_key

        GROUP BY
            l.state_name, l.county_name, l.agency_name,
            l.latitude, l.longitude,
            dem.total_population, dem.median_household_income, dem.unemployment_rate

        HAVING COUNT(DISTINCT f.incident_key) >= 10
        ORDER BY incident_count DESC
        LIMIT {top_n}
        """

        self.db.execute(sql)

        # Export to Parquet
        self.db.execute(f"""
            COPY mart_crime_hotspots
            TO '{self.marts_dir}/crime_hotspots.parquet'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)

        count = self.db.execute("SELECT COUNT(*) FROM mart_crime_hotspots").fetchone()[0]
        self.log.info(f"Created mart_crime_hotspots with {count:,} records")
        self.stats['total_records'] += count
        self.stats['marts_created'] += 1

    def create_kpi_mart(self):
        """Create KPI summary mart"""

        self.log.info("Creating KPI mart")

        sql = """
        CREATE OR REPLACE TABLE mart_kpi_summary AS
        SELECT
            'Overall' AS metric_scope,
            NULL AS scope_value,

            -- Total metrics
            COUNT(DISTINCT f.incident_key) AS total_incidents,
            SUM(f.offense_count) AS total_offenses,
            SUM(f.victim_count) AS total_victims,
            SUM(f.property_loss_amount) AS total_property_loss,

            -- Clearance
            COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END) AS cleared_incidents,
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END) /
                  NULLIF(COUNT(DISTINCT f.incident_key), 0), 2) AS clearance_rate_pct,

            -- High severity crimes
            SUM(CASE WHEN ot.severity_level = 'High' THEN 1 ELSE 0 END) AS high_severity_crimes,

            -- Gang and hate crimes
            SUM(CASE WHEN f.is_gang_related THEN 1 ELSE 0 END) AS gang_related_crimes,
            SUM(CASE WHEN f.is_hate_crime THEN 1 ELSE 0 END) AS hate_crimes,

            -- Date range
            MIN(d.full_date) AS earliest_date,
            MAX(d.full_date) AS latest_date

        FROM fact_crime_incidents f
        INNER JOIN dim_date d ON f.date_key = d.date_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key

        UNION ALL

        -- By State
        SELECT
            'State' AS metric_scope,
            l.state_name AS scope_value,
            COUNT(DISTINCT f.incident_key),
            SUM(f.offense_count),
            SUM(f.victim_count),
            SUM(f.property_loss_amount),
            COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END),
            ROUND(100.0 * COUNT(DISTINCT CASE WHEN f.is_cleared THEN f.incident_key END) /
                  NULLIF(COUNT(DISTINCT f.incident_key), 0), 2),
            SUM(CASE WHEN ot.severity_level = 'High' THEN 1 ELSE 0 END),
            SUM(CASE WHEN f.is_gang_related THEN 1 ELSE 0 END),
            SUM(CASE WHEN f.is_hate_crime THEN 1 ELSE 0 END),
            MIN(d.full_date),
            MAX(d.full_date)

        FROM fact_crime_incidents f
        INNER JOIN dim_date d ON f.date_key = d.date_key
        INNER JOIN dim_location l ON f.location_key = l.location_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key

        GROUP BY l.state_name
        """

        self.db.execute(sql)

        # Export to Parquet
        self.db.execute(f"""
            COPY mart_kpi_summary
            TO '{self.marts_dir}/kpi_summary.parquet'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)

        count = self.db.execute("SELECT COUNT(*) FROM mart_kpi_summary").fetchone()[0]
        self.log.info(f"Created mart_kpi_summary with {count:,} records")
        self.stats['total_records'] += count
        self.stats['marts_created'] += 1

    def create_offense_trends_mart(self):
        """Top offenses and trends over time"""

        self.log.info("Creating offense trends mart")

        sql = """
        CREATE OR REPLACE TABLE mart_offense_trends AS
        SELECT
            ot.offense_category,
            ot.offense_name,
            ot.severity_level,
            d.year,
            d.month,

            -- Metrics
            COUNT(DISTINCT f.incident_key) AS incident_count,
            SUM(f.offense_count) AS offense_count,

            -- Rank
            RANK() OVER (PARTITION BY d.year, d.month
                         ORDER BY COUNT(DISTINCT f.incident_key) DESC) AS monthly_rank

        FROM fact_crime_incidents f
        INNER JOIN dim_date d ON f.date_key = d.date_key
        INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key

        GROUP BY
            ot.offense_category, ot.offense_name, ot.severity_level,
            d.year, d.month

        ORDER BY d.year, d.month, incident_count DESC
        """

        self.db.execute(sql)

        # Export to Parquet
        self.db.execute(f"""
            COPY mart_offense_trends
            TO '{self.marts_dir}/offense_trends.parquet'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)

        count = self.db.execute("SELECT COUNT(*) FROM mart_offense_trends").fetchone()[0]
        self.log.info(f"Created mart_offense_trends with {count:,} records")
        self.stats['total_records'] += count
        self.stats['marts_created'] += 1

    def run(self):
        """Run marts loading pipeline"""

        log_etl_start( 'ETL-5: Load Marts')

        try:
            self.log.info("Starting data marts creation")

            # Create all marts
            self.create_daily_mart()
            self.create_monthly_mart()
            self.create_yearly_mart()
            self.create_hotspots_mart()
            self.create_kpi_mart()
            self.create_offense_trends_mart()

            log_etl_end('ETL-5: Load Marts')

            return self.stats

        except Exception as e:
            self.log.error(f"Marts loading failed: {e}", exc_info=True)
            raise


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='ETL-5: Load aggregated data marts')
    parser.add_argument('--dry-run', action='store_true', help='Show SQL without executing')

    args = parser.parse_args()

    # Run marts loading
    loader = MartsLoader()
    stats = loader.run()

    print("\n" + "="*60)
    print("ETL-5: Load Marts - Completed Successfully")
    print("="*60)
    print(f"Marts created:     {stats['marts_created']}")
    print(f"Total records:     {stats['total_records']:,}")
    print(f"Output directory:  {loader.marts_dir}")
    print("="*60)


if __name__ == '__main__':
    main()
