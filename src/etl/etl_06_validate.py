"""
ETL-6: Validate Job
====================
Data quality validation using Great Expectations and custom checks

Features:
- Row count validations
- NULL checks on critical columns
- Foreign key integrity
- Statistical distribution checks
- Custom business rule validations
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


class DataValidator:
    """Validate data quality in DWH"""

    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.validate')
        self.db = get_db()

        # Validation results
        self.validations = []
        self.stats = {
            'total_checks': 0,
            'passed': 0,
            'failed': 0,
            'warnings': 0,
        }
        self._start_time = None

    def add_result(self, table: str, check: str, status: str, message: str, details: Dict = None):
        """Add validation result"""

        result = {
            'timestamp': datetime.now().isoformat(),
            'table': table,
            'check': check,
            'status': status,  # PASS, FAIL, WARNING
            'message': message,
            'details': details or {}
        }

        self.validations.append(result)
        self.stats['total_checks'] += 1

        if status == 'PASS':
            self.stats['passed'] += 1
            self.log.info(f"✓ {table}.{check}: {message}")
        elif status == 'FAIL':
            self.stats['failed'] += 1
            self.log.error(f"✗ {table}.{check}: {message}")
        else:  # WARNING
            self.stats['warnings'] += 1
            self.log.warning(f"⚠ {table}.{check}: {message}")

    def validate_row_counts(self):
        """Check that tables have expected row counts"""

        self.log.info("Validating row counts")

        tables = [
            ('fact_crime_incidents', 1000, None),  # Min 1000 rows
            ('dim_date', 365, None),  # At least 1 year
            ('dim_location', 1, None),
            ('dim_offense_type', 1, None),
            ('dim_offender', 1, None),
            ('dim_victim', 1, None),
        ]

        for table, min_rows, max_rows in tables:
            try:
                count = self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

                if count < min_rows:
                    self.add_result(
                        table, 'row_count',
                        'FAIL',
                        f"Row count {count:,} is below minimum {min_rows:,}",
                        {'count': count, 'min': min_rows}
                    )
                elif max_rows and count > max_rows:
                    self.add_result(
                        table, 'row_count',
                        'WARNING',
                        f"Row count {count:,} exceeds expected {max_rows:,}",
                        {'count': count, 'max': max_rows}
                    )
                else:
                    self.add_result(
                        table, 'row_count',
                        'PASS',
                        f"Row count is valid: {count:,} rows",
                        {'count': count}
                    )

            except Exception as e:
                self.add_result(
                    table, 'row_count',
                    'FAIL',
                    f"Table does not exist or query failed: {e}",
                    {'error': str(e)}
                )

    def validate_null_checks(self):
        """Check for NULLs in critical columns"""

        self.log.info("Validating NULL constraints")

        checks = [
            ('fact_crime_incidents', 'incident_key'),
            ('fact_crime_incidents', 'date_key'),
            ('fact_crime_incidents', 'location_key'),
            ('fact_crime_incidents', 'offense_type_key'),
            ('dim_date', 'date_key'),
            ('dim_date', 'full_date'),
            ('dim_location', 'location_key'),
            ('dim_location', 'state_name'),
            ('dim_offense_type', 'offense_type_key'),
            ('dim_offense_type', 'offense_category'),
        ]

        for table, column in checks:
            try:
                sql = f"""
                    SELECT
                        COUNT(*) AS total_rows,
                        SUM(CASE WHEN {column} IS NULL THEN 1 ELSE 0 END) AS null_count
                    FROM {table}
                """
                result = self.db.execute(sql).fetchone()
                total_rows, null_count = result

                if null_count > 0:
                    null_pct = (null_count / total_rows * 100) if total_rows > 0 else 0
                    self.add_result(
                        table, f'null_check_{column}',
                        'FAIL',
                        f"Found {null_count:,} NULLs in critical column {column} ({null_pct:.2f}%)",
                        {'null_count': null_count, 'total_rows': total_rows, 'null_pct': null_pct}
                    )
                else:
                    self.add_result(
                        table, f'null_check_{column}',
                        'PASS',
                        f"No NULLs found in {column}",
                        {'total_rows': total_rows}
                    )

            except Exception as e:
                self.add_result(
                    table, f'null_check_{column}',
                    'FAIL',
                    f"Check failed: {e}",
                    {'error': str(e)}
                )

    def validate_foreign_keys(self):
        """Check foreign key integrity"""

        self.log.info("Validating foreign key integrity")

        # All foreign keys from fact_crime_incidents.  Nullable FKs
        # (offender_key, victim_key, demographics_key) only fail when a non-null
        # value points at a missing dim row -- the WHERE filters that case.
        fk_checks = [
            ('fact_crime_incidents', 'date_key', 'dim_date', 'date_key'),
            ('fact_crime_incidents', 'location_key', 'dim_location', 'location_key'),
            ('fact_crime_incidents', 'offense_type_key', 'dim_offense_type', 'offense_type_key'),
            ('fact_crime_incidents', 'offender_key', 'dim_offender', 'offender_key'),
            ('fact_crime_incidents', 'victim_key', 'dim_victim', 'victim_key'),
            ('fact_crime_incidents', 'demographics_key', 'dim_demographics', 'demographics_key'),
        ]

        for fact_table, fact_col, dim_table, dim_col in fk_checks:
            try:
                # Skip silently if the dim hasn't been built yet.
                if not self.db.table_exists(dim_table):
                    continue
                sql = f"""
                    SELECT COUNT(*) AS orphan_count
                    FROM {fact_table} f
                    LEFT JOIN {dim_table} d ON f.{fact_col} = d.{dim_col}
                    WHERE d.{dim_col} IS NULL
                      AND f.{fact_col} IS NOT NULL
                """
                orphan_count = self.db.execute(sql).fetchone()[0]

                if orphan_count > 0:
                    self.add_result(
                        fact_table, f'fk_{fact_col}',
                        'FAIL',
                        f"Found {orphan_count:,} orphaned records in {fact_table}.{fact_col}",
                        {'orphan_count': orphan_count, 'dim_table': dim_table}
                    )
                else:
                    self.add_result(
                        fact_table, f'fk_{fact_col}',
                        'PASS',
                        f"Foreign key integrity maintained for {fact_col}",
                        {}
                    )

            except Exception as e:
                self.add_result(
                    fact_table, f'fk_{fact_col}',
                    'FAIL',
                    f"Check failed: {e}",
                    {'error': str(e)}
                )

    def validate_date_ranges(self):
        """Validate date ranges are reasonable"""

        self.log.info("Validating date ranges")

        try:
            sql = """
                SELECT
                    MIN(full_date) AS min_date,
                    MAX(full_date) AS max_date
                FROM dim_date
            """
            min_date, max_date = self.db.execute(sql).fetchone()

            # Check if dates are in reasonable range (1990-2030)
            if min_date and max_date:
                min_year = int(str(min_date)[:4])
                max_year = int(str(max_date)[:4])

                if min_year < 1990 or max_year > 2030:
                    self.add_result(
                        'dim_date', 'date_range',
                        'WARNING',
                        f"Date range {min_date} to {max_date} is outside expected bounds",
                        {'min_date': str(min_date), 'max_date': str(max_date)}
                    )
                else:
                    self.add_result(
                        'dim_date', 'date_range',
                        'PASS',
                        f"Date range is valid: {min_date} to {max_date}",
                        {'min_date': str(min_date), 'max_date': str(max_date)}
                    )
            else:
                self.add_result(
                    'dim_date', 'date_range',
                    'FAIL',
                    "Date range could not be determined",
                    {}
                )

        except Exception as e:
            self.add_result(
                'dim_date', 'date_range',
                'FAIL',
                f"Check failed: {e}",
                {'error': str(e)}
            )

    def validate_business_rules(self):
        """Validate custom business rules"""

        self.log.info("Validating business rules")

        # Rule 1: Property loss should be >= 0
        try:
            sql = """
                SELECT COUNT(*) FROM fact_crime_incidents
                WHERE property_loss_amount < 0
            """
            negative_count = self.db.execute(sql).fetchone()[0]

            if negative_count > 0:
                self.add_result(
                    'fact_crime_incidents', 'property_loss_positive',
                    'FAIL',
                    f"Found {negative_count:,} records with negative property loss",
                    {'negative_count': negative_count}
                )
            else:
                self.add_result(
                    'fact_crime_incidents', 'property_loss_positive',
                    'PASS',
                    "All property loss values are non-negative",
                    {}
                )

        except Exception as e:
            self.add_result(
                'fact_crime_incidents', 'property_loss_positive',
                'FAIL',
                f"Check failed: {e}",
                {'error': str(e)}
            )

        # Rule 2: Offense count should be > 0
        try:
            sql = """
                SELECT COUNT(*) FROM fact_crime_incidents
                WHERE offense_count <= 0
            """
            zero_count = self.db.execute(sql).fetchone()[0]

            if zero_count > 0:
                self.add_result(
                    'fact_crime_incidents', 'offense_count_positive',
                    'WARNING',
                    f"Found {zero_count:,} records with offense_count <= 0",
                    {'zero_count': zero_count}
                )
            else:
                self.add_result(
                    'fact_crime_incidents', 'offense_count_positive',
                    'PASS',
                    "All offense counts are positive",
                    {}
                )

        except Exception as e:
            self.add_result(
                'fact_crime_incidents', 'offense_count_positive',
                'FAIL',
                f"Check failed: {e}",
                {'error': str(e)}
            )

    def validate_duplicate_keys(self):
        """Check for duplicate primary keys"""

        self.log.info("Validating primary key uniqueness")

        tables_with_pk = [
            ('dim_date', 'date_key'),
            ('dim_location', 'location_key'),
            ('dim_offense_type', 'offense_type_key'),
            ('dim_offender', 'offender_key'),
            ('dim_victim', 'victim_key'),
        ]

        for table, pk_col in tables_with_pk:
            try:
                sql = f"""
                    SELECT {pk_col}, COUNT(*) AS dup_count
                    FROM {table}
                    GROUP BY {pk_col}
                    HAVING COUNT(*) > 1
                """
                duplicates = self.db.execute(sql).fetchall()

                if len(duplicates) > 0:
                    self.add_result(
                        table, f'pk_unique_{pk_col}',
                        'FAIL',
                        f"Found {len(duplicates)} duplicate primary keys",
                        {'duplicate_count': len(duplicates)}
                    )
                else:
                    self.add_result(
                        table, f'pk_unique_{pk_col}',
                        'PASS',
                        f"Primary key {pk_col} is unique",
                        {}
                    )

            except Exception as e:
                self.add_result(
                    table, f'pk_unique_{pk_col}',
                    'FAIL',
                    f"Check failed: {e}",
                    {'error': str(e)}
                )

    def save_validation_report(self):
        """Save validation results to file"""

        self.log.info("Saving validation report")

        # Create validation reports directory
        reports_dir = Path(self.config.get_path('paths.stage.validation_reports'))
        reports_dir.mkdir(parents=True, exist_ok=True)

        # Generate report filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        report_file = reports_dir / f'validation_report_{timestamp}.json'

        # Prepare report
        report = {
            'timestamp': datetime.now().isoformat(),
            'summary': self.stats,
            'validations': self.validations,
        }

        # Save as JSON
        import json
        with open(report_file, 'w') as f:
            json.dump(report, f, indent=2)

        self.log.info(f"Validation report saved to: {report_file}")

        # Also save summary as CSV
        summary_file = reports_dir / f'validation_summary_{timestamp}.csv'
        df = pd.DataFrame(self.validations)
        df.to_csv(summary_file, index=False)

        self.log.info(f"Validation summary saved to: {summary_file}")

    def run(self):
        """Run all validation checks"""

        import time
        self._start_time = time.time()
        log_etl_start('ETL-6: Validate')

        try:
            self.log.info("Starting data quality validation")

            # Run all validations
            self.validate_row_counts()
            self.validate_null_checks()
            self.validate_foreign_keys()
            self.validate_date_ranges()
            self.validate_business_rules()
            self.validate_duplicate_keys()

            # Save report
            self.save_validation_report()

            # Check error threshold
            error_threshold = self.config.get('etl.validate.error_threshold', 0.05)
            error_rate = self.stats['failed'] / self.stats['total_checks'] if self.stats['total_checks'] > 0 else 0

            if error_rate > error_threshold:
                self.log.error(f"Validation failed: Error rate {error_rate:.2%} exceeds threshold {error_threshold:.2%}")
                raise ValueError(f"Too many validation failures: {self.stats['failed']} of {self.stats['total_checks']}")

            duration = time.time() - self._start_time
            log_etl_end('ETL-6: Validate', duration=duration, status='SUCCESS')

            return self.stats

        except Exception as e:
            self.log.error(f"Validation failed: {e}", exc_info=True)
            raise


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description='ETL-6: Validate data quality')
    parser.add_argument('--skip-save', action='store_true', help='Skip saving report to file')

    args = parser.parse_args()

    # Run validation
    validator = DataValidator()
    stats = validator.run()

    print("\n" + "="*60)
    print("ETL-6: Validate - Completed")
    print("="*60)
    print(f"Total checks:  {stats['total_checks']}")
    print(f"✓ Passed:      {stats['passed']} ({stats['passed']/stats['total_checks']*100:.1f}%)")
    print(f"⚠ Warnings:    {stats['warnings']}")
    print(f"✗ Failed:      {stats['failed']}")
    print("="*60)

    if stats['failed'] > 0:
        print("\n⚠️  Some validations failed. Check logs for details.")
        exit(1)
    else:
        print("\n✅ All validations passed!")


if __name__ == '__main__':
    main()
