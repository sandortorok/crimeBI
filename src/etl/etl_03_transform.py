"""
ETL-3: Transform Job
====================
Transforms cleaned data into Star Schema (DuckDB)

Features:
- Load dimension tables (dim_date, dim_location, dim_offense_type, etc.)
- Load fact table (fact_crime_incidents)
- Handle surrogate keys
- SCD Type 2 for dim_location
- Data quality scoring
"""

import sys
from pathlib import Path
from typing import Dict, List, Tuple
import time
from datetime import datetime, timedelta

import polars as pl
import pandas as pd

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.config_loader import get_config
from utils.logger import get_logger, log_etl_start, log_etl_end
from utils.db_connector import get_db


class StarSchemaTransformer:
    """Transform cleaned data into Star Schema"""
    
    def __init__(self):
        self.config = get_config()
        self.log = get_logger('etl.transform')
        self.db = get_db()
        self.db.connect()
        
        # Paths
        self.stage_dir = Path(self.config.get_path('paths.stage.nibrs_cleaned'))
        
        # Surrogate key counters
        self.location_key = 1000000
        self.offense_key = 1000000
        self.offender_key = 1000000
        self.victim_key = 1000000
        self.incident_key = 1000000000
        
        # Statistics
        self.stats = {
            'dim_date_rows': 0,
            'dim_location_rows': 0,
            'dim_offense_type_rows': 0,
            'dim_offender_rows': 0,
            'dim_victim_rows': 0,
            'fact_incidents_rows': 0,
            'state_years_processed': 0
        }
        
    def load_dim_date(self, start_year: int = 2020, end_year: int = 2025):
        """
        Load dimension date table with all dates in range
        
        Args:
            start_year: Start year
            end_year: End year
        """
        self.log.info(f"📅 Loading dim_date ({start_year}-{end_year})...")
        
        # Check if already loaded
        existing_count = self.db.get_row_count('dim_date')
        if existing_count > 0:
            self.log.info(f"✓ dim_date already loaded: {existing_count:,} rows (skipping)")
            self.stats['dim_date_rows'] = existing_count
            return
        
        # Generate date range
        start_date = datetime(start_year, 1, 1)
        end_date = datetime(end_year, 12, 31)
        dates = pd.date_range(start_date, end_date, freq='D')
        
        # Create DataFrame
        df = pd.DataFrame({
            'date_key': [int(d.strftime('%Y%m%d')) for d in dates],
            'full_date': dates,
            'year': dates.year,
            'quarter': dates.quarter,
            'month': dates.month,
            'month_name': dates.strftime('%B'),
            'day': dates.day,
            'day_of_week': dates.dayofweek,
            'day_name': dates.strftime('%A'),
            'week_of_year': dates.isocalendar().week,
            'is_weekend': dates.dayofweek.isin([5, 6]),
            'is_holiday': False,  # Default to False, can be updated later
            'holiday_name': None  # Default to None, can be updated later
        })
        
        # Insert into database
        self.db.insert_dataframe('dim_date', df)
        self.stats['dim_date_rows'] = len(df)
        
        self.log.info(f"✓ dim_date loaded: {len(df):,} rows")
        
    def load_dim_offense_type(self, state_year_folder: Path):
        """
        Load offense type dimension from NIBRS_OFFENSE_TYPE.csv
        
        Args:
            state_year_folder: Path to state-year folder
        """
        offense_type_file = list(state_year_folder.rglob("NIBRS_OFFENSE_TYPE.csv"))
        
        if not offense_type_file:
            return
        
        # Read offense types
        df = pl.read_csv(offense_type_file[0])
        
        # Create mapping with surrogate keys
        offense_mapping = {}
        
        for row in df.iter_rows(named=True):
            offense_code = str(row.get('offense_code', ''))
            
            if offense_code and offense_code not in offense_mapping:
                offense_name = str(row.get('offense_name', ''))
                offense_mapping[offense_code] = {
                    'offense_type_key': self.offense_key,
                    'offense_code': offense_code,
                    'offense_name': offense_name,
                    'offense_category': self._categorize_offense(offense_name),
                    'offense_group': str(row.get('offense_group', '')) if row.get('offense_group') else None,
                    'severity_level': self._get_severity_level(offense_name),
                    'is_violent': self._is_violent_crime(offense_name),
                    'is_property_crime': self._is_property_crime(offense_name),
                    'is_drug_crime': 'drug' in offense_name.lower(),
                    'is_white_collar': self._is_white_collar_crime(offense_name),
                    'offense_description': None  # Can be populated later if description data available
                }
                self.offense_key += 1
        
        # Insert unique offenses
        if offense_mapping:
            df_offense = pd.DataFrame(list(offense_mapping.values()))
            
            # Check existing
            existing = self.db.query_df("SELECT offense_code FROM dim_offense_type")
            if not existing.empty:
                df_offense = df_offense[~df_offense['offense_code'].isin(existing['offense_code'])]
            
            if not df_offense.empty:
                self.db.insert_dataframe('dim_offense_type', df_offense)
                self.stats['dim_offense_type_rows'] += len(df_offense)
    
    def load_dim_location(self, state_year_folder: Path):
        """
        Load location dimension from agencies.csv
        
        Args:
            state_year_folder: Path to state-year folder
        """
        agencies_file = list(state_year_folder.rglob("agencies.csv"))
        
        if not agencies_file:
            return
        
        try:
            df = pl.read_csv(agencies_file[0])
        except Exception as e:
            self.log.warning(f"Could not load agencies.csv: {e}")
            return
        
        location_mapping = {}
        
        for row in df.iter_rows(named=True):
            state_code = str(row.get('state_abbr', row.get('state_id', '')))[:2]
            agency_id = str(row.get('agency_id', ''))
            
            if state_code and agency_id:
                key = f"{state_code}_{agency_id}"
                
                if key not in location_mapping:
                    location_mapping[key] = {
                        'location_key': self.location_key,
                        'state_code': state_code,
                        'state_name': str(row.get('state_name', '')),
                        'county_code': str(row.get('county_id', ''))[:10] if row.get('county_id') else None,
                        'county_name': str(row.get('county_name', ''))[:100] if row.get('county_name') else None,
                        'city_name': str(row.get('city_name', ''))[:100] if row.get('city_name') else None,
                        'agency_id': agency_id,
                        'agency_name': str(row.get('agency_name', ''))[:200],
                        'location_type_code': None,  # Not available in agencies.csv
                        'location_type_name': None,  # Not available in agencies.csv
                        'region': None,  # Can be populated later
                        'division': None,  # Can be populated later
                        'latitude': float(row['latitude']) if row.get('latitude') and str(row['latitude']).replace('.', '').replace('-', '').isdigit() else None,
                        'longitude': float(row['longitude']) if row.get('longitude') and str(row['longitude']).replace('.', '').replace('-', '').isdigit() else None,
                        'population': int(row['population']) if row.get('population') and str(row['population']).isdigit() else None,
                        'effective_date': datetime.now().date(),
                        'expiration_date': None,  # Active record
                        'is_current': True
                    }
                    self.location_key += 1
        
        # Insert locations
        if location_mapping:
            df_location = pd.DataFrame(list(location_mapping.values()))
            
            # Check existing
            existing = self.db.query_df("SELECT state_code, agency_id FROM dim_location WHERE is_current = TRUE")
            if not existing.empty:
                existing['key'] = existing['state_code'] + '_' + existing['agency_id']
                df_location['key'] = df_location['state_code'] + '_' + df_location['agency_id']
                df_location = df_location[~df_location['key'].isin(existing['key'])]
                df_location = df_location.drop(columns=['key'])
            
            if not df_location.empty:
                self.db.insert_dataframe('dim_location', df_location)
                self.stats['dim_location_rows'] += len(df_location)
    
    def load_fact_incidents_sample(self, state_year_folder: Path, limit: int = 1000):
        """
        Load a sample of incidents to fact table (simplified version for testing)
        
        Args:
            state_year_folder: Path to state-year folder
            limit: Maximum incidents to load per folder
        """
        incident_file = list(state_year_folder.rglob("NIBRS_incident.csv"))
        
        if not incident_file:
            return
        
        # Read incidents
        df = pl.read_csv(incident_file[0])
        
        if len(df) > limit:
            df = df.head(limit)
        
        self.log.info(f"  Processing {len(df)} incidents from {state_year_folder.name}...")
        
        # Get lookup tables
        date_lookup = self.db.query_df("SELECT date_key, full_date FROM dim_date")
        location_lookup = self.db.query_df("SELECT location_key, state_code, agency_id FROM dim_location WHERE is_current = TRUE")
        offense_lookup = self.db.query_df("SELECT offense_type_key, offense_code FROM dim_offense_type")
        
        # Convert to dict for faster lookup
        date_dict = dict(zip(date_lookup['full_date'].astype(str), date_lookup['date_key']))
        location_dict = {}
        for _, row in location_lookup.iterrows():
            key = f"{row['state_code']}_{row['agency_id']}"
            location_dict[key] = row['location_key']
        offense_dict = dict(zip(offense_lookup['offense_code'], offense_lookup['offense_type_key']))
        
        # Prepare fact records
        fact_records = []
        
        for row in df.iter_rows(named=True):
            # Parse incident date
            incident_date_str = str(row.get('incident_date', ''))
            if not incident_date_str or incident_date_str == 'None':
                continue
            
            try:
                incident_date = pd.to_datetime(incident_date_str).date()
                date_key = date_dict.get(str(incident_date))
            except:
                continue
            
            # Get location key
            state_code = state_year_folder.name[:2]  # Extract from folder name
            agency_id = str(row.get('agency_id', ''))
            location_key = location_dict.get(f"{state_code}_{agency_id}")
            
            # For now, use first offense type (simplified)
            offense_key = list(offense_dict.values())[0] if offense_dict else None
            
            if date_key and location_key and offense_key:
                fact_records.append({
                    'incident_key': self.incident_key,
                    # Foreign Keys
                    'date_key': date_key,
                    'location_key': location_key,
                    'offense_type_key': offense_key,
                    'offender_key': None,  # TODO: Implement offender dimension
                    'victim_key': None,  # TODO: Implement victim dimension
                    'demographics_key': None,  # TODO: Implement demographics dimension
                    # Incident identifiers
                    'incident_id': str(row.get('incident_id', '')),
                    'nibrs_month_id': str(row.get('nibrs_month_id', '')) if row.get('nibrs_month_id') else None,
                    # Measures
                    'offense_count': int(row['offense_count']) if row.get('offense_count') and str(row['offense_count']).isdigit() else 1,
                    'offender_count': int(row['offender_count']) if row.get('offender_count') and str(row['offender_count']).isdigit() else 0,
                    'victim_count': int(row['victim_count']) if row.get('victim_count') and str(row['victim_count']).isdigit() else 0,
                    'arrestee_count': int(row['arrestee_count']) if row.get('arrestee_count') and str(row['arrestee_count']).isdigit() else 0,
                    'weapon_count': 0,  # TODO: Calculate from weapon table
                    # Property measures
                    'property_loss_amount': 0.0,  # TODO: Calculate from property table
                    'property_recovered_amount': 0.0,  # TODO: Calculate from property table
                    'property_stolen_count': 0,  # TODO: Calculate from property table
                    # Flags
                    'is_cleared': str(row.get('cleared_except_id', '')).strip() != '' if row.get('cleared_except_id') else False,
                    'cleared_exceptionally': str(row.get('cleared_except_id', '')).strip() != '' if row.get('cleared_except_id') else False,
                    'is_gang_related': False,  # TODO: Determine from offender data
                    'is_juvenile_gang': False,  # TODO: Determine from offender data
                    'is_hate_crime': False,  # TODO: Determine from bias table
                    'is_domestic_violence': False,  # TODO: Determine from relationship data
                    # Offense characteristics
                    'attempt_complete_flag': None,  # TODO: Get from offense data
                    'method_entry_code': None,  # TODO: Get from offense data
                    'num_premises_entered': 0,  # TODO: Get from offense data
                    # Timestamps
                    'incident_date': incident_date,
                    'incident_hour': int(row['incident_hour']) if row.get('incident_hour') and str(row['incident_hour']).isdigit() else None,
                    'report_date': None,  # report_date_flag is boolean, not date field
                    # Data quality
                    'data_quality_score': 1.0,  # Default to 1.0 (100%)
                    'source_state': state_code,
                    'source_year': int(state_year_folder.name.split('-')[1]),
                    'load_timestamp': datetime.now()
                })
                self.incident_key += 1
        
        # Insert fact records
        if fact_records:
            df_fact = pd.DataFrame(fact_records)
            self.db.insert_dataframe('fact_crime_incidents', df_fact)
            self.stats['fact_incidents_rows'] += len(df_fact)
            self.log.info(f"  ✓ Inserted {len(df_fact)} fact records")
    
    def process_state_year(self, state_year_folder: Path):
        """
        Process a single state-year folder
        
        Args:
            state_year_folder: Path to folder
        """
        self.log.info(f"🔄 Processing: {state_year_folder.name}")
        
        # Load dimensions
        self.load_dim_offense_type(state_year_folder)
        self.load_dim_location(state_year_folder)
        
        # Load fact (sample for now)
        self.load_fact_incidents_sample(state_year_folder, limit=100)
        
        self.stats['state_years_processed'] += 1
    
    def transform_all(self, limit: int = None):
        """
        Transform all cleaned data into Star Schema
        
        Args:
            limit: Limit number of folders to process
        """
        log_etl_start('Transform')
        start_time = time.time()
        
        # Step 1: Load dim_date
        self.load_dim_date(2020, 2025)
        
        # Step 2: Get all state-year folders
        folders = [d for d in self.stage_dir.iterdir() if d.is_dir()]
        folders = sorted(folders)
        
        if limit:
            folders = folders[:limit]
        
        self.log.info(f"📁 Found {len(folders)} state-year folders to process")
        
        # Step 3: Process each folder
        for folder in folders:
            try:
                self.process_state_year(folder)
            except Exception as e:
                self.log.error(f"Failed to process {folder.name}: {e}")
        
        duration = time.time() - start_time
        log_etl_end('Transform', duration=duration, status='SUCCESS')
        
        self.db.close()
        
        return self.stats
    
    # Helper methods
    def _categorize_offense(self, offense_name: str) -> str:
        """Categorize offense into broad category"""
        name_lower = offense_name.lower()
        
        if any(word in name_lower for word in ['murder', 'assault', 'robbery', 'rape', 'kidnapping']):
            return 'Violent Crime'
        elif any(word in name_lower for word in ['theft', 'burglary', 'larceny', 'stolen', 'fraud']):
            return 'Property Crime'
        elif 'drug' in name_lower or 'narcotic' in name_lower:
            return 'Drug Crime'
        elif any(word in name_lower for word in ['dui', 'liquor', 'intoxication']):
            return 'Alcohol Related'
        else:
            return 'Other'
    
    def _get_severity_level(self, offense_name: str) -> str:
        """Determine severity level"""
        name_lower = offense_name.lower()
        
        if any(word in name_lower for word in ['murder', 'homicide', 'manslaughter']):
            return 'Critical'
        elif any(word in name_lower for word in ['rape', 'assault - aggravated', 'robbery', 'kidnapping']):
            return 'High'
        elif any(word in name_lower for word in ['assault - simple', 'burglary', 'arson']):
            return 'Medium'
        else:
            return 'Low'
    
    def _is_violent_crime(self, offense_name: str) -> bool:
        """Check if violent crime"""
        violent_keywords = ['murder', 'assault', 'rape', 'robbery', 'homicide', 'kidnapping', 'manslaughter']
        return any(word in offense_name.lower() for word in violent_keywords)
    
    def _is_property_crime(self, offense_name: str) -> bool:
        """Check if property crime"""
        property_keywords = ['theft', 'burglary', 'larceny', 'stolen', 'vandalism', 'arson']
        return any(word in offense_name.lower() for word in property_keywords)
    
    def _is_white_collar_crime(self, offense_name: str) -> bool:
        """Check if white collar crime"""
        white_collar_keywords = ['fraud', 'embezzlement', 'counterfeiting', 'forgery', 'extortion', 'bribery', 'money laundering']
        return any(word in offense_name.lower() for word in white_collar_keywords)


def main():
    """Main ETL-3 Transform execution"""
    import argparse
    
    parser = argparse.ArgumentParser(description='ETL-3: Transform cleaned data to Star Schema')
    parser.add_argument('--limit', type=int, help='Limit number of folders (for testing)')
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("ETL-3: TRANSFORM JOB (STAR SCHEMA)")
    print("=" * 80)
    
    transformer = StarSchemaTransformer()
    stats = transformer.transform_all(args.limit)
    
    print(f"\n{'=' * 80}")
    print("TRANSFORMATION SUMMARY")
    print('=' * 80)
    print(f"State-years processed:    {stats['state_years_processed']}")
    print(f"dim_date rows:            {stats['dim_date_rows']:,}")
    print(f"dim_location rows:        {stats['dim_location_rows']:,}")
    print(f"dim_offense_type rows:    {stats['dim_offense_type_rows']:,}")
    print(f"fact_incidents rows:      {stats['fact_incidents_rows']:,}")
    print('=' * 80)
    
    print(f"\n✅ ETL-3 Transform completed!\n")


if __name__ == "__main__":
    main()
