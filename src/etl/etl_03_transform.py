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
from typing import Dict, List, Optional, Tuple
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
        
        # Surrogate key counters continue from persisted warehouse state
        surrogate_start = int(self.config.get('etl.transform.surrogate_key_start', 1000000))
        self.location_key = self._next_key('dim_location', 'location_key', surrogate_start)
        self.offense_key = self._next_key('dim_offense_type', 'offense_type_key', surrogate_start)
        self.offender_key = self._next_key('dim_offender', 'offender_key', surrogate_start)
        self.victim_key = self._next_key('dim_victim', 'victim_key', surrogate_start)
        self.incident_key = self._next_key('fact_crime_incidents', 'incident_key', 1000000000)
        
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

        # In-memory caches for demographic profile dedup and FK lookup.
        # Populated lazily; updated as new dim rows are inserted.
        self._offender_sig_to_key: Optional[Dict[str, int]] = None
        self._victim_sig_to_key: Optional[Dict[str, int]] = None

    def _next_key(self, table_name: str, key_column: str, start_value: int) -> int:
        """Return the next surrogate key for an existing table."""
        try:
            if not self.db.table_exists(table_name):
                return start_value
            result = self.db.execute(
                f"SELECT COALESCE(MAX({key_column}), {start_value - 1}) + 1 FROM {table_name}"
            ).fetchone()
            return int(result[0])
        except Exception:
            return start_value

    @staticmethod
    def _has_value(value) -> bool:
        """Check whether a raw CSV value carries a meaningful value."""
        if value is None:
            return False
        text = str(value).strip()
        return text != "" and text.lower() not in {"none", "nan", "null"}

    @staticmethod
    def _to_int(value, default: int = None) -> int:
        """Safely convert numeric CSV values to int."""
        if not StarSchemaTransformer._has_value(value):
            return default
        try:
            return int(float(str(value).strip()))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _read_csv_polars(csv_file: Path) -> pl.DataFrame:
        """Read a NIBRS CSV with the forgiving options needed for source files."""
        return pl.read_csv(
            csv_file,
            infer_schema_length=10000,
            ignore_errors=True,
            truncate_ragged_lines=True,
        )

    @staticmethod
    def _safe_float(value) -> Optional[float]:
        """Safely coerce CSV value to float; returns None on failure or empty."""
        if value is None:
            return None
        text = str(value).strip()
        if text == "" or text.lower() in {"none", "nan", "null"}:
            return None
        try:
            return float(text)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_int(value) -> Optional[int]:
        """Safely coerce CSV value to int; tolerates floats like '12345.0'."""
        f = StarSchemaTransformer._safe_float(value)
        if f is None:
            return None
        try:
            return int(f)
        except (TypeError, ValueError, OverflowError):
            return None

    @staticmethod
    def _derive_age_range(age_num) -> Optional[str]:
        """Bucket numeric age into the dimension's age_range buckets."""
        n = StarSchemaTransformer._safe_int(age_num)
        if n is None or n < 0 or n > 120:
            return None
        if n < 18:
            return "0-17"
        if n < 25:
            return "18-24"
        if n < 35:
            return "25-34"
        if n < 45:
            return "35-44"
        if n < 55:
            return "45-54"
        if n < 65:
            return "55-64"
        return "65+"

    _SEX_NAMES = {"M": "Male", "F": "Female", "X": "Unknown", "U": "Unknown"}
    _RESIDENT_NAMES = {"R": "Resident", "N": "Non-Resident", "U": "Unknown"}

    @staticmethod
    def _load_reference_csv(folder: Path, filename: str) -> pd.DataFrame:
        """Load a NIBRS reference CSV as strings (case-sensitive filename)."""
        files = list(folder.rglob(filename))
        if not files:
            return pd.DataFrame()
        try:
            return pd.read_csv(
                files[0],
                dtype=str,
                keep_default_na=False,
                na_values=[''],
            )
        except Exception:
            return pd.DataFrame()

    @staticmethod
    def _build_lookup(df: pd.DataFrame, key_col: str, value_cols: List[str]) -> Dict[str, Dict[str, str]]:
        if df.empty or key_col not in df.columns:
            return {}
        present = [c for c in value_cols if c in df.columns]
        sub = df[[key_col] + present].drop_duplicates(subset=[key_col]).set_index(key_col)
        return sub.to_dict("index")

    @staticmethod
    def _normalize_id(value) -> str:
        """Normalize a CSV id-ish value into the canonical string used for sig joins."""
        if value is None:
            return ""
        text = str(value).strip()
        if text == "" or text.lower() in {"none", "nan", "null"}:
            return ""
        # Strip trailing ".0" from numeric-looking ids ("104.0" -> "104")
        if text.endswith(".0"):
            try:
                int(float(text))
                return text[:-2]
            except (TypeError, ValueError):
                pass
        return text

    @classmethod
    def _profile_sig(cls, age_code, age_num, sex_code, race_id, ethnicity_id) -> str:
        """Stable string signature for a demographic profile (matches dim_offender/victim columns)."""
        return "|".join([
            "" if age_code is None or (isinstance(age_code, float) and pd.isna(age_code)) else str(age_code).strip(),
            "" if age_num is None or (isinstance(age_num, float) and pd.isna(age_num)) else str(int(age_num)),
            "" if sex_code is None or (isinstance(sex_code, float) and pd.isna(sex_code)) else str(sex_code).strip(),
            cls._normalize_id(race_id),
            cls._normalize_id(ethnicity_id),
        ])

    def _build_demographic_row(
        self,
        raw: Dict,
        age_lookup: Dict,
        race_lookup: Dict,
        ethnicity_lookup: Dict,
    ) -> Dict:
        """Convert one raw NIBRS_OFFENDER/VICTIM row into demographic-dim shape."""
        age_id = self._normalize_id(raw.get("age_id"))
        race_id = self._normalize_id(raw.get("race_id"))
        ethnicity_id = self._normalize_id(raw.get("ethnicity_id"))
        sex_code_raw = raw.get("sex_code")
        sex_code = None
        if sex_code_raw is not None:
            text = str(sex_code_raw).strip()
            if text and text.lower() not in {"none", "nan", "null"}:
                sex_code = text

        age_info = age_lookup.get(age_id, {}) if age_id else {}
        race_info = race_lookup.get(race_id, {}) if race_id else {}
        ethnicity_info = ethnicity_lookup.get(ethnicity_id, {}) if ethnicity_id else {}

        return {
            "age_code": age_info.get("age_code"),
            "age_range": self._derive_age_range(raw.get("age_num")),
            "age_num": self._safe_int(raw.get("age_num")),
            "sex_code": sex_code,
            "sex_name": self._SEX_NAMES.get(sex_code) if sex_code else None,
            "race_id": race_id or None,
            "race_code": race_info.get("race_code"),
            "race_name": race_info.get("race_desc"),
            "ethnicity_id": ethnicity_id or None,
            "ethnicity_code": ethnicity_info.get("ethnicity_code"),
            "ethnicity_name": ethnicity_info.get("ethnicity_name"),
        }

    def _ensure_offender_cache(self) -> Dict[str, int]:
        """Lazy-build the (sig -> offender_key) cache from existing dim_offender rows."""
        if self._offender_sig_to_key is None:
            self._offender_sig_to_key = {}
            try:
                if self.db.table_exists("dim_offender"):
                    existing = self.db.query_df(
                        "SELECT offender_key, age_code, age_num, sex_code, race_id, ethnicity_id FROM dim_offender"
                    )
                    for _, row in existing.iterrows():
                        sig = self._profile_sig(
                            row.get("age_code"),
                            row.get("age_num"),
                            row.get("sex_code"),
                            row.get("race_id"),
                            row.get("ethnicity_id"),
                        )
                        self._offender_sig_to_key[sig] = int(row["offender_key"])
            except Exception as e:
                self.log.debug(f"Could not warm dim_offender cache: {e}")
        return self._offender_sig_to_key

    def _ensure_victim_cache(self) -> Dict[str, int]:
        """Lazy-build the (sig -> victim_key) cache from existing dim_victim rows."""
        if self._victim_sig_to_key is None:
            self._victim_sig_to_key = {}
            try:
                if self.db.table_exists("dim_victim"):
                    existing = self.db.query_df(
                        "SELECT victim_key, age_code, age_num, sex_code, race_id, ethnicity_id FROM dim_victim"
                    )
                    for _, row in existing.iterrows():
                        sig = self._profile_sig(
                            row.get("age_code"),
                            row.get("age_num"),
                            row.get("sex_code"),
                            row.get("race_id"),
                            row.get("ethnicity_id"),
                        )
                        self._victim_sig_to_key[sig] = int(row["victim_key"])
            except Exception as e:
                self.log.debug(f"Could not warm dim_victim cache: {e}")
        return self._victim_sig_to_key

    def load_dim_date(self, start_year: int = 2020, end_year: int = 2025):
        """
        Load dimension date table with all dates in range
        
        Args:
            start_year: Start year
            end_year: End year
        """
        self.log.info(f"Loading dim_date ({start_year}-{end_year})...")

        # Generate the full requested range, then keep only dates not already present.
        start_date = datetime(start_year, 1, 1)
        end_date = datetime(end_year, 12, 31)
        dates = pd.date_range(start_date, end_date, freq='D')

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
            'is_holiday': False,
            'holiday_name': None,
        })

        existing_keys: set = set()
        if self.db.table_exists('dim_date'):
            try:
                existing = self.db.query_df("SELECT date_key FROM dim_date")
                if not existing.empty:
                    existing_keys = set(existing['date_key'].astype(int).tolist())
            except Exception as e:
                self.log.debug(f"Could not read existing dim_date keys: {e}")

        if existing_keys:
            df = df[~df['date_key'].isin(existing_keys)]

        if df.empty:
            total = len(existing_keys)
            self.log.info(f"dim_date already covers requested range ({total:,} rows)")
            self.stats['dim_date_rows'] = total
            return

        self.db.insert_dataframe('dim_date', df)
        self.stats['dim_date_rows'] = len(existing_keys) + len(df)
        self.log.info(f"dim_date loaded: +{len(df):,} new rows ({self.stats['dim_date_rows']:,} total)")
        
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
        df = self._read_csv_polars(offense_type_file[0])
        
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
                    'offense_category': (
                        str(row.get('offense_category_name'))
                        if row.get('offense_category_name')
                        else self._categorize_offense(offense_name)
                    ),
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
            df = self._read_csv_polars(agencies_file[0])
        except Exception as e:
            self.log.warning(f"Could not load agencies.csv: {e}")
            return
        
        location_mapping = {}
        
        for row in df.iter_rows(named=True):
            state_code = str(row.get('state_postal_abbr', row.get('state_abbr', row.get('state_id', ''))))[:2]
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
                        'location_type_code': None,
                        'location_type_name': None,
                        'region': None,
                        'division': None,
                        'latitude': self._safe_float(row.get('latitude')),
                        'longitude': self._safe_float(row.get('longitude')),
                        'population': self._safe_int(row.get('population')),
                        'effective_date': datetime.now().date(),
                        'expiration_date': None,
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

    def _load_demographic_dim(
        self,
        state_year_folder: Path,
        source_file: str,
        table_name: str,
        key_column: str,
        sig_cache: Dict[str, int],
        extra_columns_fn=None,
    ) -> int:
        """
        Shared loader for dim_offender / dim_victim.

        Reads the per-incident NIBRS_OFFENDER.csv or NIBRS_VICTIM.csv file, joins to
        reference tables for code/name resolution, deduplicates demographic profiles,
        and inserts new rows. Returns the number of rows inserted.
        Updates `sig_cache` in place with all (signature -> key) mappings present
        after insert (existing + new).
        """
        files = list(state_year_folder.rglob(source_file))
        if not files:
            return 0

        try:
            raw_df = pd.read_csv(
                files[0],
                dtype=str,
                keep_default_na=False,
                na_values=[''],
            )
        except Exception as e:
            self.log.warning(f"Could not load {source_file}: {e}")
            return 0

        if raw_df.empty:
            return 0

        age_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "NIBRS_AGE.csv"),
            "age_id", ["age_code", "age_name"],
        )
        race_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "REF_RACE.csv"),
            "race_id", ["race_code", "race_desc"],
        )
        ethnicity_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "NIBRS_ETHNICITY.csv"),
            "ethnicity_id", ["ethnicity_code", "ethnicity_name"],
        )

        rows: List[Dict] = []
        for raw in raw_df.to_dict("records"):
            row = self._build_demographic_row(raw, age_lookup, race_lookup, ethnicity_lookup)
            if extra_columns_fn is not None:
                row.update(extra_columns_fn(raw))
            rows.append(row)

        if not rows:
            return 0

        # Build sigs and dedup against in-memory cache.
        new_rows: List[Dict] = []
        seen_in_batch: set = set()
        next_key_attr = 'offender_key' if key_column == 'offender_key' else 'victim_key'
        next_key = getattr(self, next_key_attr)

        for row in rows:
            sig = self._profile_sig(
                row.get("age_code"),
                row.get("age_num"),
                row.get("sex_code"),
                row.get("race_id"),
                row.get("ethnicity_id"),
            )
            if sig in sig_cache or sig in seen_in_batch:
                continue
            seen_in_batch.add(sig)
            row[key_column] = next_key
            row['_sig'] = sig
            new_rows.append(row)
            next_key += 1

        if not new_rows:
            return 0

        new_df = pd.DataFrame(new_rows)
        sigs = new_df.pop('_sig').tolist()

        # Order columns to match the dim table; non-listed columns are appended.
        if table_name == 'dim_offender':
            ordered = [
                'offender_key', 'age_code', 'age_range', 'age_num',
                'sex_code', 'sex_name',
                'race_id', 'race_code', 'race_name',
                'ethnicity_id', 'ethnicity_code', 'ethnicity_name',
            ]
        else:
            ordered = [
                'victim_key',
                'victim_type_id', 'victim_type_name',
                'age_code', 'age_range', 'age_num',
                'sex_code', 'sex_name',
                'race_id', 'race_code', 'race_name',
                'ethnicity_id', 'ethnicity_code', 'ethnicity_name',
                'resident_status_code', 'resident_status_name',
            ]
        for col in ordered:
            if col not in new_df.columns:
                new_df[col] = None
        new_df = new_df[ordered]

        self.db.insert_dataframe(table_name, new_df)

        # Update cache and surrogate counter.
        for sig, key in zip(sigs, new_df[key_column].tolist()):
            sig_cache[sig] = int(key)
        setattr(self, next_key_attr, next_key)
        return len(new_df)

    def load_dim_offender(self, state_year_folder: Path) -> int:
        """Load distinct offender demographic profiles into dim_offender."""
        cache = self._ensure_offender_cache()
        inserted = self._load_demographic_dim(
            state_year_folder=state_year_folder,
            source_file="NIBRS_OFFENDER.csv",
            table_name="dim_offender",
            key_column="offender_key",
            sig_cache=cache,
        )
        if inserted:
            self.stats['dim_offender_rows'] += inserted
            self.log.info(f" dim_offender: +{inserted} new profiles")
        return inserted

    def load_dim_victim(self, state_year_folder: Path) -> int:
        """Load distinct victim demographic profiles into dim_victim."""
        victim_type_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "NIBRS_VICTIM_TYPE.csv"),
            "victim_type_id", ["victim_type_code", "victim_type_name"],
        )

        def victim_extras(raw: Dict) -> Dict:
            victim_type_id = self._normalize_id(raw.get("victim_type_id"))
            vt_info = victim_type_lookup.get(victim_type_id, {}) if victim_type_id else {}
            resident_raw = raw.get("resident_status_code")
            resident_code = None
            if resident_raw is not None:
                text = str(resident_raw).strip()
                if text and text.lower() not in {"none", "nan", "null"}:
                    resident_code = text
            return {
                "victim_type_id": victim_type_id or None,
                "victim_type_name": vt_info.get("victim_type_name"),
                "resident_status_code": resident_code,
                "resident_status_name": self._RESIDENT_NAMES.get(resident_code) if resident_code else None,
            }

        cache = self._ensure_victim_cache()
        inserted = self._load_demographic_dim(
            state_year_folder=state_year_folder,
            source_file="NIBRS_VICTIM.csv",
            table_name="dim_victim",
            key_column="victim_key",
            sig_cache=cache,
            extra_columns_fn=victim_extras,
        )
        if inserted:
            self.stats['dim_victim_rows'] += inserted
            self.log.info(f" dim_victim: +{inserted} new profiles")
        return inserted

    def _build_primary_demographic_keys(
        self,
        state_year_folder: Path,
        source_file: str,
        seq_column: str,
        sig_cache: Dict[str, int],
        key_column: str,
    ) -> pd.DataFrame:
        """
        Build a (incident_id -> key) DataFrame using the primary (lowest seq_num)
        offender or victim per incident. Used to populate fact_crime_incidents FKs.
        """
        files = list(state_year_folder.rglob(source_file))
        if not files:
            return pd.DataFrame(columns=['incident_id', key_column])

        try:
            raw_df = pd.read_csv(
                files[0],
                dtype=str,
                keep_default_na=False,
                na_values=[''],
            )
        except Exception as e:
            self.log.warning(f"Could not re-load {source_file} for FK linkage: {e}")
            return pd.DataFrame(columns=['incident_id', key_column])

        if raw_df.empty or 'incident_id' not in raw_df.columns:
            return pd.DataFrame(columns=['incident_id', key_column])

        if seq_column in raw_df.columns:
            raw_df['_seq_sort'] = pd.to_numeric(raw_df[seq_column], errors='coerce').fillna(10**9)
        else:
            raw_df['_seq_sort'] = 0

        raw_df = raw_df.sort_values(['incident_id', '_seq_sort'])
        primary = raw_df.drop_duplicates(subset=['incident_id'], keep='first')

        age_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "NIBRS_AGE.csv"),
            "age_id", ["age_code", "age_name"],
        )
        race_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "REF_RACE.csv"),
            "race_id", ["race_code", "race_desc"],
        )
        ethnicity_lookup = self._build_lookup(
            self._load_reference_csv(state_year_folder, "NIBRS_ETHNICITY.csv"),
            "ethnicity_id", ["ethnicity_code", "ethnicity_name"],
        )

        rows: List[Dict] = []
        for raw in primary.to_dict("records"):
            row = self._build_demographic_row(raw, age_lookup, race_lookup, ethnicity_lookup)
            sig = self._profile_sig(
                row.get("age_code"),
                row.get("age_num"),
                row.get("sex_code"),
                row.get("race_id"),
                row.get("ethnicity_id"),
            )
            key = sig_cache.get(sig)
            if key is not None:
                rows.append({'incident_id': str(raw.get('incident_id', '')), key_column: int(key)})

        return pd.DataFrame(rows, columns=['incident_id', key_column])

    def load_fact_incidents_sample(self, state_year_folder: Path, limit: int = 1000):
        """
        Load incidents to fact table at (incident, offense_code) grain.

        Per-incident measures (offender/victim/arrestee counts, primary FKs, is_cleared
        by-arrest signal) are computed from the related NIBRS CSVs since incident.csv
        does not carry those columns.
        """
        incident_file = list(state_year_folder.rglob("NIBRS_incident.csv"))
        offense_file = list(state_year_folder.rglob("NIBRS_OFFENSE.csv"))

        if not incident_file:
            return
        if not offense_file:
            self.log.warning(f"No NIBRS_OFFENSE.csv found in {state_year_folder.name}")
            return

        df = self._read_csv_polars(incident_file[0])
        df_offenses = self._read_csv_polars(offense_file[0])

        # Defaults only for columns that incident.csv legitimately omits.
        # offender_count / victim_count / arrestee_count are computed below.
        incident_defaults = {
            'nibrs_month_id': None,
            'cleared_except_id': None,
            'incident_hour': None,
        }
        for column, default in incident_defaults.items():
            if column not in df.columns:
                df = df.with_columns(pl.lit(default).alias(column))

        offense_defaults = {
            'num_premises_entered': 0,
            'attempt_complete_flag': None,
            'method_entry_code': None,
        }
        for column, default in offense_defaults.items():
            if column not in df_offenses.columns:
                df_offenses = df_offenses.with_columns(pl.lit(default).alias(column))

        if len(df) > limit:
            df = df.head(limit)

        self.log.info(f" Processing {len(df)} incidents from {state_year_folder.name}...")

        location_lookup = self.db.query_df(
            "SELECT location_key, state_code, agency_id FROM dim_location WHERE is_current = TRUE"
        )
        offense_lookup = self.db.query_df("SELECT offense_type_key, offense_code FROM dim_offense_type")

        folder_parts = state_year_folder.name.split('-')
        state_code = folder_parts[0]
        source_year = int(folder_parts[1]) if len(folder_parts) > 1 else None

        offense_groups = (
            df_offenses
            .with_columns([
                pl.col('incident_id').cast(pl.Utf8).alias('incident_id'),
                pl.col('offense_code').cast(pl.Utf8).str.strip_chars().alias('offense_code'),
                pl.col('num_premises_entered')
                .cast(pl.Int64, strict=False)
                .fill_null(0)
                .alias('num_premises_entered'),
            ])
            .filter(
                pl.col('incident_id').is_not_null()
                & pl.col('offense_code').is_not_null()
                & (pl.col('offense_code') != '')
            )
            .group_by(['incident_id', 'offense_code'])
            .agg([
                pl.len().alias('offense_count'),
                pl.first('attempt_complete_flag').alias('attempt_complete_flag'),
                pl.first('method_entry_code').alias('method_entry_code'),
                pl.sum('num_premises_entered').alias('num_premises_entered'),
            ])
        )

        # Per-incident counts derived from related CSVs.
        offender_counts = self._aggregate_count(state_year_folder, "NIBRS_OFFENDER.csv", "offender_count")
        victim_counts = self._aggregate_count(state_year_folder, "NIBRS_VICTIM.csv", "victim_count")
        arrestee_counts = self._aggregate_count(state_year_folder, "NIBRS_ARRESTEE.csv", "arrestee_count")
        property_measures = self._aggregate_property_measures(state_year_folder)

        # Primary offender / victim FK lookups for fact-table linkage.
        primary_offender = self._build_primary_demographic_keys(
            state_year_folder=state_year_folder,
            source_file="NIBRS_OFFENDER.csv",
            seq_column="offender_seq_num",
            sig_cache=self._ensure_offender_cache(),
            key_column="offender_key",
        )
        primary_victim = self._build_primary_demographic_keys(
            state_year_folder=state_year_folder,
            source_file="NIBRS_VICTIM.csv",
            seq_column="victim_seq_num",
            sig_cache=self._ensure_victim_cache(),
            key_column="victim_key",
        )
        primary_offender_pl = pl.from_pandas(primary_offender).with_columns(
            pl.col('incident_id').cast(pl.Utf8),
            pl.col('offender_key').cast(pl.Int64, strict=False),
        ) if not primary_offender.empty else None
        primary_victim_pl = pl.from_pandas(primary_victim).with_columns(
            pl.col('incident_id').cast(pl.Utf8),
            pl.col('victim_key').cast(pl.Int64, strict=False),
        ) if not primary_victim.empty else None

        location_pl = pl.from_pandas(location_lookup).with_columns([
            pl.col('state_code').cast(pl.Utf8),
            pl.col('agency_id').cast(pl.Utf8),
            pl.col('location_key').cast(pl.Int64),
        ])
        offense_pl = pl.from_pandas(offense_lookup).with_columns([
            pl.col('offense_code').cast(pl.Utf8),
            pl.col('offense_type_key').cast(pl.Int64),
        ])

        existing_pl = None
        if source_year is not None:
            existing = self.db.query_df("""
                SELECT incident_id, offense_type_key
                FROM fact_crime_incidents
                WHERE source_state = ? AND source_year = ?
            """, (state_code, source_year))
            if not existing.empty:
                existing_pl = pl.from_pandas(existing).with_columns([
                    pl.col('incident_id').cast(pl.Utf8),
                    pl.col('offense_type_key').cast(pl.Int64),
                ])

        fact_df = (
            df
            .select([
                'incident_id', 'agency_id', 'incident_date', 'nibrs_month_id',
                'cleared_except_id', 'incident_hour',
            ])
            .with_columns([
                pl.col('incident_id').cast(pl.Utf8),
                pl.col('agency_id').cast(pl.Utf8),
                pl.col('incident_date').cast(pl.Utf8).str.strptime(pl.Date, strict=False),
                pl.col('nibrs_month_id').cast(pl.Utf8),
                pl.col('cleared_except_id').cast(pl.Utf8),
                pl.col('incident_hour').cast(pl.Int64, strict=False),
            ])
            .join(offense_groups, on='incident_id', how='inner')
            .join(location_pl, on='agency_id', how='inner')
            .filter(pl.col('state_code') == state_code)
            .join(offense_pl, on='offense_code', how='inner')
            .join(offender_counts, on='incident_id', how='left')
            .join(victim_counts, on='incident_id', how='left')
            .join(arrestee_counts, on='incident_id', how='left')
            .join(property_measures, on='incident_id', how='left')
        )

        if primary_offender_pl is not None:
            fact_df = fact_df.join(primary_offender_pl, on='incident_id', how='left')
        else:
            fact_df = fact_df.with_columns(pl.lit(None, dtype=pl.Int64).alias('offender_key'))

        if primary_victim_pl is not None:
            fact_df = fact_df.join(primary_victim_pl, on='incident_id', how='left')
        else:
            fact_df = fact_df.with_columns(pl.lit(None, dtype=pl.Int64).alias('victim_key'))

        fact_df = fact_df.with_columns([
            pl.col('incident_date').dt.strftime('%Y%m%d').cast(pl.Int64).alias('date_key'),
            pl.col('offender_count').fill_null(0).alias('offender_count'),
            pl.col('victim_count').fill_null(0).alias('victim_count'),
            pl.col('arrestee_count').fill_null(0).alias('arrestee_count'),
            pl.col('property_loss_amount').fill_null(0.0).alias('property_loss_amount'),
            pl.col('property_recovered_amount').fill_null(0.0).alias('property_recovered_amount'),
            pl.col('property_stolen_count').fill_null(0).alias('property_stolen_count'),
            pl.len().over('incident_id').alias('_incident_fact_rows'),
            (
                pl.col('cleared_except_id').is_not_null()
                & (pl.col('cleared_except_id').str.strip_chars() != '')
                & (pl.col('cleared_except_id').str.strip_chars() != '6')
            ).alias('cleared_exceptionally'),
            pl.lit(source_year).cast(pl.Int64).alias('source_year'),
            pl.lit(state_code).alias('source_state'),
            pl.lit(datetime.now()).alias('load_timestamp'),
        ]).with_columns(
            # is_cleared = cleared by arrest OR cleared exceptionally
            (pl.col('cleared_exceptionally') | (pl.col('arrestee_count') > 0)).alias('is_cleared')
        ).with_columns([
            (pl.col('property_loss_amount') / pl.col('_incident_fact_rows')).alias('property_loss_amount'),
            (pl.col('property_recovered_amount') / pl.col('_incident_fact_rows')).alias('property_recovered_amount'),
        ]).filter(pl.col('date_key').is_not_null())

        if existing_pl is not None and existing_pl.height > 0:
            fact_df = fact_df.join(existing_pl, on=['incident_id', 'offense_type_key'], how='anti')

        if fact_df.is_empty():
            self.log.info("  No new fact records to insert")
            return

        row_count = fact_df.height
        fact_df = fact_df.with_columns(
            pl.int_range(self.incident_key, self.incident_key + row_count, dtype=pl.Int64)
            .alias('incident_key')
        )

        fact_df = fact_df.select([
            'incident_key',
            'date_key',
            'location_key',
            'offense_type_key',
            'offender_key',
            'victim_key',
            pl.lit(None, dtype=pl.Int64).alias('demographics_key'),
            'incident_id',
            'nibrs_month_id',
            'offense_count',
            'offender_count',
            'victim_count',
            'arrestee_count',
            pl.lit(0, dtype=pl.Int64).alias('weapon_count'),
            'property_loss_amount',
            'property_recovered_amount',
            'property_stolen_count',
            'is_cleared',
            'cleared_exceptionally',
            pl.lit(False).alias('is_gang_related'),
            pl.lit(False).alias('is_juvenile_gang'),
            pl.lit(False).alias('is_hate_crime'),
            pl.lit(False).alias('is_domestic_violence'),
            'attempt_complete_flag',
            'method_entry_code',
            'num_premises_entered',
            'incident_date',
            'incident_hour',
            pl.lit(None, dtype=pl.Date).alias('report_date'),
            pl.lit(1.0).alias('data_quality_score'),
            'source_state',
            'source_year',
            'load_timestamp',
        ])

        batch_size = int(self.config.get('performance.chunk_size', 100000))
        inserted = 0
        for batch in fact_df.iter_slices(n_rows=batch_size):
            self.db.insert_dataframe('fact_crime_incidents', batch.to_pandas())
            inserted += batch.height
            self.log.info(f" Inserted fact batch: {inserted:,}/{row_count:,}")

        self.incident_key += row_count
        self.stats['fact_incidents_rows'] += row_count
        self.log.info(f" Inserted {row_count} fact records")
        return

    def _aggregate_property_measures(self, state_year_folder: Path) -> pl.DataFrame:
        """Read NIBRS property files and return per-incident monetary measures."""
        property_files = list(state_year_folder.rglob("NIBRS_PROPERTY.csv"))
        property_desc_files = list(state_year_folder.rglob("NIBRS_PROPERTY_DESC.csv"))
        empty = pl.DataFrame({
            'incident_id': pl.Series([], dtype=pl.Utf8),
            'property_loss_amount': pl.Series([], dtype=pl.Float64),
            'property_recovered_amount': pl.Series([], dtype=pl.Float64),
            'property_stolen_count': pl.Series([], dtype=pl.Int64),
        })
        if not property_files or not property_desc_files:
            return empty

        try:
            prop = self._read_csv_polars(property_files[0])
            prop_desc = self._read_csv_polars(property_desc_files[0])
        except Exception as e:
            self.log.debug(f"Could not read property files for measures: {e}")
            return empty

        required_prop = {'incident_id', 'property_id', 'prop_loss_id'}
        required_desc = {'property_id', 'property_value'}
        if not required_prop.issubset(prop.columns) or not required_desc.issubset(prop_desc.columns):
            return empty

        if 'stolen_count' not in prop.columns:
            prop = prop.with_columns(pl.lit(0).alias('stolen_count'))
        if 'recovered_count' not in prop.columns:
            prop = prop.with_columns(pl.lit(0).alias('recovered_count'))

        return (
            prop
            .select([
                pl.col('incident_id').cast(pl.Utf8),
                pl.col('property_id').cast(pl.Utf8),
                pl.col('prop_loss_id').cast(pl.Int64, strict=False),
                pl.col('stolen_count').cast(pl.Int64, strict=False).fill_null(0),
                pl.col('recovered_count').cast(pl.Int64, strict=False).fill_null(0),
            ])
            .join(
                prop_desc.select([
                    pl.col('property_id').cast(pl.Utf8),
                    pl.col('property_value').cast(pl.Float64, strict=False).fill_null(0.0),
                ]),
                on='property_id',
                how='left',
            )
            .with_columns([
                pl.when(pl.col('prop_loss_id').is_in([2, 3, 4, 7, 8]))
                .then(pl.col('property_value'))
                .otherwise(0.0)
                .alias('loss_value'),
                pl.when(pl.col('prop_loss_id') == 5)
                .then(pl.col('property_value'))
                .otherwise(0.0)
                .alias('recovered_value'),
            ])
            .group_by('incident_id')
            .agg([
                pl.sum('loss_value').alias('property_loss_amount'),
                pl.sum('recovered_value').alias('property_recovered_amount'),
                pl.sum('stolen_count').alias('property_stolen_count'),
            ])
        )

    def _aggregate_count(self, state_year_folder: Path, source_file: str, count_column: str) -> pl.DataFrame:
        """Read a related NIBRS CSV and return per-incident row counts."""
        files = list(state_year_folder.rglob(source_file))
        if not files:
            return pl.DataFrame({'incident_id': pl.Series([], dtype=pl.Utf8),
                                 count_column: pl.Series([], dtype=pl.Int64)})
        try:
            sub = self._read_csv_polars(files[0])
        except Exception as e:
            self.log.debug(f"Could not read {source_file} for counts: {e}")
            return pl.DataFrame({'incident_id': pl.Series([], dtype=pl.Utf8),
                                 count_column: pl.Series([], dtype=pl.Int64)})

        if 'incident_id' not in sub.columns or sub.is_empty():
            return pl.DataFrame({'incident_id': pl.Series([], dtype=pl.Utf8),
                                 count_column: pl.Series([], dtype=pl.Int64)})

        return (
            sub
            .with_columns(pl.col('incident_id').cast(pl.Utf8))
            .filter(pl.col('incident_id').is_not_null())
            .group_by('incident_id')
            .agg(pl.len().cast(pl.Int64).alias(count_column))
        )

    def process_state_year(self, state_year_folder: Path):
        """Process a single state-year folder."""
        self.log.info(f"Processing: {state_year_folder.name}")

        # Load dimensions (offender/victim must precede fact load so FK lookup works).
        self.load_dim_offense_type(state_year_folder)
        self.load_dim_location(state_year_folder)
        self.load_dim_offender(state_year_folder)
        self.load_dim_victim(state_year_folder)

        # Load all incidents.
        self.load_fact_incidents_sample(state_year_folder, limit=10**9)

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
        
        self.log.info(f" Found {len(folders)} state-year folders to process")
        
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
    print(f"dim_offender rows:        {stats['dim_offender_rows']:,}")
    print(f"dim_victim rows:          {stats['dim_victim_rows']:,}")
    print(f"fact_incidents rows:      {stats['fact_incidents_rows']:,}")
    print('=' * 80)
    
    print(f"\n ETL-3 Transform completed!\n")


if __name__ == "__main__":
    main()
