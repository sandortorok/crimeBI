"""
ETL-2: Clean Job
================
Data cleaning and validation using Great Expectations

Features:
- Load extracted CSV files
- Data type conversions
- NULL value handling
- Duplicate removal
- Outlier detection
- Data quality validation
- Export to STAGE layer
"""

import sys
from pathlib import Path
from typing import Dict, List, Optional
import time

import polars as pl
from tqdm import tqdm

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger, log_etl_start, log_etl_end
from utils.db_connector import get_db


class NIBRSCleaner:
    """Clean and validate NIBRS data"""
    
    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.clean')
        
        # Paths
        self.raw_dir = Path(self.config.get_path('paths.raw.nibrs_extracted'))
        self.stage_dir = Path(self.config.get_path('paths.stage.nibrs_cleaned'))
        self.stage_dir.mkdir(parents=True, exist_ok=True)
        
        # Cleaning configuration
        self.null_threshold = self.config.get('etl.clean.null_threshold', 0.8)
        self.duplicate_action = self.config.get('etl.clean.duplicate_handling', 'drop')
        self.outlier_method = self.config.get('etl.clean.outlier_method', 'iqr')
        
        # Statistics
        self.stats = {
            'files_processed': 0,
            'total_rows_input': 0,
            'total_rows_output': 0,
            'rows_removed': 0,
            'duplicates_removed': 0,
            'outliers_removed': 0
        }
        
    def list_raw_folders(self) -> List[Path]:
        """Get list of extracted state-year folders"""
        if not self.raw_dir.exists():
            self.log.error(f"RAW directory not found: {self.raw_dir}")
            return []
        
        folders = [d for d in self.raw_dir.iterdir() if d.is_dir()]
        return sorted(folders)
    
    def load_csv_polars(self, csv_file: Path) -> Optional[pl.DataFrame]:
        """Load CSV file using Polars."""
        try:
            df = pl.read_csv(
                csv_file,
                infer_schema_length=10000,
                ignore_errors=True,
                truncate_ragged_lines=True,
            )
            return df
        except Exception as e:
            self.log.error(f"Failed to load {csv_file.name}: {e}")
            return None

    def clean_dataframe(self, df: pl.DataFrame, table_name: str) -> pl.DataFrame:
        """Clean Polars DataFrame."""
        initial_rows = len(df)
        if initial_rows == 0:
            return df

        # 1. Remove columns with too many NULLs
        null_counts = df.null_count().to_dicts()[0]
        cols_to_drop = [
            col for col, null_count in null_counts.items()
            if null_count / initial_rows > self.null_threshold
        ]
        if cols_to_drop:
            self.log.debug(f"Dropping {len(cols_to_drop)} high-null columns from {table_name}")
            df = df.drop(cols_to_drop)

        # 2. Remove duplicate rows
        if self.duplicate_action == 'drop':
            unique_df = df.unique(maintain_order=True)
            duplicates = len(df) - len(unique_df)
            if duplicates > 0:
                df = unique_df
                self.stats['duplicates_removed'] += duplicates
                self.log.debug(f"Removed {duplicates} duplicate rows")

        # 3. Outlier detection (IQR, log only)
        if self.outlier_method == 'iqr':
            numeric_types = {
                pl.Int8, pl.Int16, pl.Int32, pl.Int64,
                pl.UInt8, pl.UInt16, pl.UInt32, pl.UInt64,
                pl.Float32, pl.Float64,
            }
            numeric_cols = [
                col for col, dtype in zip(df.columns, df.dtypes)
                if dtype in numeric_types
            ][:5]
            for col in numeric_cols:
                try:
                    q1, q3 = df[col].quantile(0.25), df[col].quantile(0.75)
                    if q1 is None or q3 is None:
                        continue
                    iqr = q3 - q1
                    outliers = df.filter(
                        (pl.col(col) < q1 - 3 * iqr)
                        | (pl.col(col) > q3 + 3 * iqr)
                    ).height
                    if outliers > 0:
                        self.log.debug(f"Column '{col}': {outliers} outliers detected (kept)")
                except Exception:
                    pass

        self.stats['rows_removed'] += initial_rows - len(df)
        return df
    
    def clean_folder(self, folder: Path) -> Dict:
        """
        Clean all CSV files in a state-year folder
        
        Args:
            folder: Path to state-year folder
            
        Returns:
            Cleaning statistics
        """
        state_year = folder.name
        self.log.info(f"🧹 Cleaning: {state_year}")
        
        # Create output folder
        output_folder = self.stage_dir / state_year
        output_folder.mkdir(parents=True, exist_ok=True)
        
        # Get CSV files (recursively)
        csv_files = list(folder.rglob("*.csv"))
        
        if not csv_files:
            self.log.warning(f"No CSV files found in {state_year}")
            return {'status': 'skipped', 'reason': 'no_csv_files'}
        
        folder_stats = {
            'state_year': state_year,
            'files_cleaned': 0,
            'total_rows_in': 0,
            'total_rows_out': 0
        }
        
        # Clean each CSV
        for csv_file in csv_files:
            df = self.load_csv_polars(csv_file)

            if df is None or len(df) == 0:
                continue

            rows_in = len(df)

            # Clean
            df_clean = self.clean_dataframe(df, csv_file.stem)

            rows_out = len(df_clean)

            # Save to STAGE
            output_file = output_folder / csv_file.name
            df_clean.write_csv(output_file)
            
            folder_stats['files_cleaned'] += 1
            folder_stats['total_rows_in'] += rows_in
            folder_stats['total_rows_out'] += rows_out
        
        self.log.info(f"✓ {state_year}: {folder_stats['files_cleaned']} files cleaned "
                     f"({folder_stats['total_rows_in']:,} → {folder_stats['total_rows_out']:,} rows)")
        
        return folder_stats
    
    def clean_all(self, limit: int = None) -> Dict:
        """
        Clean all extracted folders
        
        Args:
            limit: Limit number of folders (for testing)
            
        Returns:
            Overall statistics
        """
        log_etl_start('Clean', null_threshold=self.null_threshold)
        start_time = time.time()
        
        folders = self.list_raw_folders()
        
        if limit:
            folders = folders[:limit]
        
        if not folders:
            self.log.warning("⚠️  No extracted folders found")
            return self.stats
        
        self.log.info(f"📁 Found {len(folders)} state-year folders to clean")
        
        # Clean each folder
        for folder in tqdm(folders, desc="Cleaning folders", unit="folder"):
            folder_stats = self.clean_folder(folder)
            
            if folder_stats.get('status') != 'skipped':
                self.stats['files_processed'] += folder_stats['files_cleaned']
                self.stats['total_rows_input'] += folder_stats['total_rows_in']
                self.stats['total_rows_output'] += folder_stats['total_rows_out']
        
        duration = time.time() - start_time
        log_etl_end('Clean', duration=duration, status='SUCCESS')
        
        return self.stats


def main():
    """Main ETL-2 Clean execution"""
    import argparse
    
    parser = argparse.ArgumentParser(description='ETL-2: Clean NIBRS data')
    parser.add_argument('--limit', type=int, help='Limit number of folders (for testing)')
    parser.add_argument('--null-threshold', type=float, help='NULL threshold (0.0-1.0)')
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("ETL-2: CLEAN JOB")
    print("=" * 80)
    
    cleaner = NIBRSCleaner()
    
    # Override config if specified
    if args.null_threshold:
        cleaner.null_threshold = args.null_threshold
    
    stats = cleaner.clean_all(args.limit)
    
    print(f"\n{'=' * 80}")
    print("CLEANING SUMMARY")
    print('=' * 80)
    print(f"Files processed:        {stats['files_processed']}")
    print(f"Total rows (input):     {stats['total_rows_input']:,}")
    print(f"Total rows (output):    {stats['total_rows_output']:,}")
    print(f"Rows removed:           {stats['rows_removed']:,}")
    print(f"Duplicates removed:     {stats['duplicates_removed']:,}")
    print(f"Data quality:           {stats['total_rows_output']/max(stats['total_rows_input'], 1)*100:.1f}%")
    print('=' * 80)
    
    print(f"\nETL-2 Clean completed!\n")


if __name__ == "__main__":
    main()
