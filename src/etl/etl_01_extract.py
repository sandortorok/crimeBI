"""
ETL-1: Extract Job
==================
Extracts data from ZIP files and Census API

Features:
- Unzip NIBRS data files
- Fetch Census demographic data via API
- Track metadata (file size, row count, extraction time)
- Skip already extracted files
"""

import sys
import zipfile
import json
from pathlib import Path
from typing import List, Dict, Optional, Tuple
import time
import requests
from tqdm import tqdm

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger, log_etl_start, log_etl_end
from utils.db_connector import get_db


class NIBRSExtractor:
    """Extract NIBRS data from ZIP files"""
    
    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.extract')
        
        # Paths
        self.downloads_dir = Path(self.config.get('paths.raw.nibrs_downloads'))
        self.extract_dir = Path(self.config.get_path('paths.raw.nibrs_extracted'))
        self.extract_dir.mkdir(parents=True, exist_ok=True)
        
        # Statistics
        self.stats = {
            'total_files': 0,
            'extracted': 0,
            'skipped': 0,
            'failed': 0,
            'total_size_mb': 0
        }
        
    def list_zip_files(self, years: List[int] = None, states: List[str] = None) -> List[Path]:
        """
        List available ZIP files based on filters
        
        Args:
            years: Filter by years (e.g., [2020, 2021])
            states: Filter by state codes (e.g., ['AL', 'AK'])
            
        Returns:
            List of ZIP file paths
        """
        if not self.downloads_dir.exists():
            self.log.error(f"Downloads directory not found: {self.downloads_dir}")
            return []
        
        # Get all ZIP files
        zip_files = list(self.downloads_dir.glob("*.zip"))
        
        # Filter by year
        if years:
            zip_files = [
                f for f in zip_files 
                if any(str(year) in f.stem for year in years)
            ]
        
        # Filter by state
        if states:
            zip_files = [
                f for f in zip_files 
                if any(f.stem.startswith(state + '-') for state in states)
            ]
        
        return sorted(zip_files)
    
    def is_already_extracted(self, zip_file: Path) -> bool:
        """
        Check if ZIP file is already extracted
        
        Args:
            zip_file: Path to ZIP file
            
        Returns:
            True if already extracted
        """
        # Check if folder exists with extracted files
        extract_folder = self.extract_dir / zip_file.stem
        
        if not extract_folder.exists():
            return False
        
        # Check if folder has CSV files (recursively)
        csv_files = list(extract_folder.rglob("*.csv"))
        return len(csv_files) > 0
    
    def extract_zip(self, zip_file: Path, force: bool = False) -> Tuple[bool, Dict]:
        """
        Extract single ZIP file
        
        Args:
            zip_file: Path to ZIP file
            force: Force re-extraction if already exists
            
        Returns:
            (success, metadata_dict)
        """
        extract_folder = self.extract_dir / zip_file.stem
        
        # Skip if already extracted
        if not force and self.is_already_extracted(zip_file):
            self.log.debug(f"⊘ Skipped (already extracted): {zip_file.name}")
            return False, {'status': 'skipped', 'reason': 'already_extracted'}
        
        try:
            start_time = time.time()
            
            # Create extraction folder
            extract_folder.mkdir(parents=True, exist_ok=True)
            
            # Extract ZIP
            with zipfile.ZipFile(zip_file, 'r') as zip_ref:
                zip_ref.extractall(extract_folder)
            
            # Get metadata (search recursively for CSV files)
            csv_files = list(extract_folder.rglob("*.csv"))
            file_size_mb = zip_file.stat().st_size / (1024 * 1024)
            extraction_time = time.time() - start_time
            
            metadata = {
                'status': 'success',
                'zip_file': zip_file.name,
                'extract_folder': str(extract_folder),
                'file_size_mb': round(file_size_mb, 2),
                'csv_count': len(csv_files),
                'extraction_time_sec': round(extraction_time, 2),
                'extracted_at': time.strftime('%Y-%m-%d %H:%M:%S')
            }
            
            self.log.info(f"✓ Extracted: {zip_file.name} ({file_size_mb:.1f} MB, {len(csv_files)} CSV files)")
            self.stats['total_size_mb'] += file_size_mb
            
            return True, metadata
            
        except Exception as e:
            self.log.error(f"✗ Failed to extract {zip_file.name}: {e}")
            return False, {'status': 'failed', 'error': str(e)}
    
    def extract_all(self, years: List[int] = None, states: List[str] = None, 
                    force: bool = False, limit: int = None) -> Dict:
        """
        Extract all ZIP files matching filters
        
        Args:
            years: Filter by years
            states: Filter by state codes
            force: Force re-extraction
            limit: Limit number of files to extract (for testing)
            
        Returns:
            Extraction statistics
        """
        log_etl_start('Extract', years=years, states=states, force=force)
        start_time = time.time()
        
        # Get ZIP files
        zip_files = self.list_zip_files(years, states)
        
        if limit:
            zip_files = zip_files[:limit]
        
        self.stats['total_files'] = len(zip_files)
        
        if not zip_files:
            self.log.warning("⚠️  No ZIP files found matching filters")
            return self.stats
        
        self.log.info(f"📦 Found {len(zip_files)} ZIP files to process")
        
        # Extract each file
        metadata_list = []
        
        for zip_file in tqdm(zip_files, desc="Extracting ZIPs", unit="file"):
            success, metadata = self.extract_zip(zip_file, force)
            
            if success:
                self.stats['extracted'] += 1
            elif metadata.get('status') == 'skipped':
                self.stats['skipped'] += 1
            else:
                self.stats['failed'] += 1
            
            metadata_list.append(metadata)
        
        # Save metadata
        self._save_extraction_metadata(metadata_list)
        
        duration = time.time() - start_time
        log_etl_end('Extract', duration=duration, status='SUCCESS')
        
        return self.stats
    
    def _save_extraction_metadata(self, metadata_list: List[Dict]):
        """Save extraction metadata to JSON file"""
        metadata_file = self.extract_dir / "extraction_metadata.json"
        
        try:
            with open(metadata_file, 'w') as f:
                json.dump(metadata_list, f, indent=2)
            
            self.log.info(f"💾 Saved extraction metadata: {metadata_file}")
        except Exception as e:
            self.log.error(f"Failed to save metadata: {e}")


class CensusExtractor:
    """Extract demographic data from US Census Bureau API"""
    
    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.census')
        
        # API configuration
        self.api_key = self.config.get('etl.enrich.census_api_key')
        self.base_url = self.config.get('census.base_url')
        self.year = self.config.get('census.year', 2023)
        
        # Output path
        self.output_dir = Path(self.config.get_path('paths.raw.census_raw'))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Retry configuration
        self.max_retries = self.config.get('census.retry.max_attempts', 3)
        self.backoff_factor = self.config.get('census.retry.backoff_factor', 2)
        self.timeout = self.config.get('census.retry.timeout', 30)
        
    def fetch_state_data(self, year: int = None) -> Optional[Dict]:
        """
        Fetch demographic data for all states
        
        Args:
            year: Census year (default: from config)
            
        Returns:
            Dictionary with census data or None on failure
        """
        if year is None:
            year = self.year
        
        # Check if API key is set
        if not self.api_key or self.api_key.startswith('${'):
            self.log.warning("⚠️  Census API key not configured. Skipping census data fetch.")
            self.log.info("Get your API key: https://api.census.gov/data/key_signup.html")
            return None
        
        # Build API URL
        dataset = 'acs/acs5'  # American Community Survey 5-year
        variables = ','.join([
            'B01003_001E',  # Total population
            'B19013_001E',  # Median household income
            'B23025_005E',  # Unemployment count
            'B15003_022E',  # Bachelor's degree or higher
            'B03002_003E',  # White alone
            'B03002_004E',  # Black alone
            'B03002_012E',  # Hispanic
        ])
        
        url = f"{self.base_url}/{year}/{dataset}"
        params = {
            'get': variables,
            'for': 'state:*',
            'key': self.api_key
        }
        
        # Retry logic
        for attempt in range(1, self.max_retries + 1):
            try:
                self.log.info(f"📡 Fetching census data (year: {year}, attempt: {attempt}/{self.max_retries})")
                
                response = requests.get(url, params=params, timeout=self.timeout)
                response.raise_for_status()
                
                data = response.json()
                
                # Save raw response
                output_file = self.output_dir / f"census_states_{year}.json"
                with open(output_file, 'w') as f:
                    json.dump(data, f, indent=2)
                
                self.log.info(f"✓ Census data saved: {output_file}")
                
                return {'year': year, 'data': data, 'file': str(output_file)}
                
            except requests.exceptions.RequestException as e:
                self.log.warning(f"Attempt {attempt} failed: {e}")
                
                if attempt < self.max_retries:
                    wait_time = self.backoff_factor ** attempt
                    self.log.info(f"Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                else:
                    self.log.error("Max retries reached. Census data fetch failed.")
                    return None
    
    def extract_all_years(self, years: List[int] = None) -> List[Dict]:
        """
        Fetch census data for multiple years
        
        Args:
            years: List of years (default: from config)
            
        Returns:
            List of results
        """
        if years is None:
            years = self.config.get('etl.extract.years', [2020, 2021, 2022, 2023, 2024])
        
        results = []
        
        for year in years:
            result = self.fetch_state_data(year)
            if result:
                results.append(result)
        
        return results


def main():
    """Main ETL-1 Extract execution"""
    import argparse
    
    parser = argparse.ArgumentParser(description='ETL-1: Extract NIBRS and Census data')
    parser.add_argument('--years', type=str, help='Years to extract (comma-separated, e.g., 2020,2021)')
    parser.add_argument('--states', type=str, help='State codes (comma-separated, e.g., AL,AK,AZ)')
    parser.add_argument('--force', action='store_true', help='Force re-extraction')
    parser.add_argument('--limit', type=int, help='Limit number of files (for testing)')
    parser.add_argument('--census-only', action='store_true', help='Extract only Census data')
    parser.add_argument('--nibrs-only', action='store_true', help='Extract only NIBRS data')
    
    args = parser.parse_args()
    
    # Parse filters
    years = [int(y) for y in args.years.split(',')] if args.years else None
    states = [s.strip().upper() for s in args.states.split(',')] if args.states else None
    
    print("=" * 80)
    print("ETL-1: EXTRACT JOB")
    print("=" * 80)
    
    # NIBRS extraction
    if not args.census_only:
        print("\n📦 NIBRS DATA EXTRACTION")
        print("-" * 80)
        
        extractor = NIBRSExtractor()
        stats = extractor.extract_all(years, states, args.force, args.limit)
        
        print(f"\n{'=' * 80}")
        print("NIBRS EXTRACTION SUMMARY")
        print('=' * 80)
        print(f"Total files found:    {stats['total_files']}")
        print(f"✓ Successfully extracted: {stats['extracted']}")
        print(f"⊘ Skipped (existing):     {stats['skipped']}")
        print(f"✗ Failed:                 {stats['failed']}")
        print(f"📊 Total size:            {stats['total_size_mb']:.1f} MB")
        print('=' * 80)
    
    # Census extraction
    if not args.nibrs_only:
        print("\n📡 CENSUS DATA EXTRACTION")
        print("-" * 80)
        
        census = CensusExtractor()
        census_years = years if years else [2023]  # Default to latest year only
        results = census.extract_all_years(census_years)
        
        print(f"\n{'=' * 80}")
        print("CENSUS EXTRACTION SUMMARY")
        print('=' * 80)
        print(f"Years requested:      {len(census_years)}")
        print(f"✓ Successfully fetched: {len(results)}")
        print('=' * 80)
    
    print(f"\n✅ ETL-1 Extract completed!\n")


if __name__ == "__main__":
    main()
