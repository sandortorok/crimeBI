"""
DuckDB Star Schema DDL
Creates dimension and fact tables for the Crime BI Data Warehouse
"""

# ============================================================================
# DIMENSION TABLES
# ============================================================================

CREATE_DIM_DATE = """
CREATE TABLE IF NOT EXISTS dim_date (
    date_key INTEGER PRIMARY KEY,
    full_date DATE NOT NULL,
    year INTEGER NOT NULL,
    quarter INTEGER NOT NULL,
    month INTEGER NOT NULL,
    month_name VARCHAR(20) NOT NULL,
    day INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,
    day_name VARCHAR(20) NOT NULL,
    week_of_year INTEGER NOT NULL,
    is_weekend BOOLEAN NOT NULL,
    is_holiday BOOLEAN DEFAULT FALSE,
    holiday_name VARCHAR(100),
    UNIQUE(full_date)
);

CREATE INDEX IF NOT EXISTS idx_dim_date_year ON dim_date(year);
CREATE INDEX IF NOT EXISTS idx_dim_date_month ON dim_date(year, month);
"""

CREATE_DIM_LOCATION = """
CREATE TABLE IF NOT EXISTS dim_location (
    location_key INTEGER PRIMARY KEY,
    state_code VARCHAR(2) NOT NULL,
    state_name VARCHAR(100) NOT NULL,
    county_code VARCHAR(10),
    county_name VARCHAR(100),
    city_name VARCHAR(100),
    agency_id VARCHAR(20),
    agency_name VARCHAR(200),
    location_type_code VARCHAR(10),
    location_type_name VARCHAR(100),
    region VARCHAR(50),
    division VARCHAR(50),
    latitude DOUBLE,
    longitude DOUBLE,
    population INTEGER,
    -- SCD Type 2 columns
    effective_date DATE NOT NULL,
    expiration_date DATE,
    is_current BOOLEAN DEFAULT TRUE,
    UNIQUE(state_code, agency_id, effective_date)
);

CREATE INDEX IF NOT EXISTS idx_dim_location_state ON dim_location(state_code);
CREATE INDEX IF NOT EXISTS idx_dim_location_agency ON dim_location(agency_id);
CREATE INDEX IF NOT EXISTS idx_dim_location_current ON dim_location(is_current);
"""

CREATE_DIM_OFFENSE_TYPE = """
CREATE TABLE IF NOT EXISTS dim_offense_type (
    offense_type_key INTEGER PRIMARY KEY,
    offense_code VARCHAR(10) NOT NULL UNIQUE,
    offense_name VARCHAR(200) NOT NULL,
    offense_category VARCHAR(100),
    offense_group VARCHAR(100),
    severity_level VARCHAR(20), -- Low, Medium, High, Critical
    is_violent BOOLEAN DEFAULT FALSE,
    is_property_crime BOOLEAN DEFAULT FALSE,
    is_drug_crime BOOLEAN DEFAULT FALSE,
    is_white_collar BOOLEAN DEFAULT FALSE,
    offense_description TEXT
);

CREATE INDEX IF NOT EXISTS idx_dim_offense_category ON dim_offense_type(offense_category);
CREATE INDEX IF NOT EXISTS idx_dim_offense_severity ON dim_offense_type(severity_level);
"""

CREATE_DIM_OFFENDER = """
CREATE TABLE IF NOT EXISTS dim_offender (
    offender_key INTEGER PRIMARY KEY,
    age_code VARCHAR(10),
    age_range VARCHAR(20), -- 0-17, 18-24, 25-34, 35-44, 45-54, 55-64, 65+
    age_num INTEGER,
    sex_code VARCHAR(1),
    sex_name VARCHAR(20),
    race_id VARCHAR(10),
    race_code VARCHAR(5),
    race_name VARCHAR(100),
    ethnicity_id VARCHAR(10),
    ethnicity_code VARCHAR(5),
    ethnicity_name VARCHAR(100)
);

CREATE INDEX IF NOT EXISTS idx_dim_offender_age_range ON dim_offender(age_range);
CREATE INDEX IF NOT EXISTS idx_dim_offender_race ON dim_offender(race_code);
"""

CREATE_DIM_VICTIM = """
CREATE TABLE IF NOT EXISTS dim_victim (
    victim_key INTEGER PRIMARY KEY,
    victim_type_id VARCHAR(10),
    victim_type_name VARCHAR(100),
    age_code VARCHAR(10),
    age_range VARCHAR(20),
    age_num INTEGER,
    sex_code VARCHAR(1),
    sex_name VARCHAR(20),
    race_id VARCHAR(10),
    race_code VARCHAR(5),
    race_name VARCHAR(100),
    ethnicity_id VARCHAR(10),
    ethnicity_code VARCHAR(5),
    ethnicity_name VARCHAR(100),
    resident_status_code VARCHAR(1),
    resident_status_name VARCHAR(50)
);

CREATE INDEX IF NOT EXISTS idx_dim_victim_type ON dim_victim(victim_type_name);
CREATE INDEX IF NOT EXISTS idx_dim_victim_age_range ON dim_victim(age_range);
"""

CREATE_DIM_DEMOGRAPHICS = """
CREATE TABLE IF NOT EXISTS dim_demographics (
    demographics_key INTEGER PRIMARY KEY,
    state_code VARCHAR(2) NOT NULL,
    county_code VARCHAR(10),
    year INTEGER NOT NULL,
    total_population INTEGER,
    median_household_income DECIMAL(12,2),
    unemployment_rate DECIMAL(5,2),
    poverty_rate DECIMAL(5,2),
    bachelors_degree_rate DECIMAL(5,2),
    population_density DECIMAL(10,2),
    percent_white DECIMAL(5,2),
    percent_black DECIMAL(5,2),
    percent_hispanic DECIMAL(5,2),
    percent_asian DECIMAL(5,2),
    percent_other DECIMAL(5,2),
    median_age DECIMAL(5,2),
    urban_rural_code VARCHAR(10),
    -- Data quality
    data_source VARCHAR(100),
    last_updated_date DATE,
    UNIQUE(state_code, county_code, year)
);

CREATE INDEX IF NOT EXISTS idx_dim_demographics_state_year ON dim_demographics(state_code, year);
"""

# ============================================================================
# FACT TABLE
# ============================================================================

CREATE_FACT_CRIME_INCIDENTS = """
CREATE TABLE IF NOT EXISTS fact_crime_incidents (
    incident_key BIGINT PRIMARY KEY,
    
    -- Foreign Keys to Dimensions
    date_key INTEGER NOT NULL,
    location_key INTEGER NOT NULL,
    offense_type_key INTEGER NOT NULL,
    offender_key INTEGER,
    victim_key INTEGER,
    demographics_key INTEGER,
    
    -- Incident identifiers
    incident_id VARCHAR(50) NOT NULL,
    nibrs_month_id VARCHAR(20),
    
    -- Measures (Metrics)
    offense_count INTEGER DEFAULT 1,
    offender_count INTEGER DEFAULT 0,
    victim_count INTEGER DEFAULT 0,
    arrestee_count INTEGER DEFAULT 0,
    weapon_count INTEGER DEFAULT 0,
    
    -- Property-related measures
    property_loss_amount DECIMAL(12,2) DEFAULT 0,
    property_recovered_amount DECIMAL(12,2) DEFAULT 0,
    property_stolen_count INTEGER DEFAULT 0,
    
    -- Flags and indicators
    is_cleared BOOLEAN DEFAULT FALSE,
    cleared_exceptionally BOOLEAN DEFAULT FALSE,
    is_gang_related BOOLEAN DEFAULT FALSE,
    is_juvenile_gang BOOLEAN DEFAULT FALSE,
    is_hate_crime BOOLEAN DEFAULT FALSE,
    is_domestic_violence BOOLEAN DEFAULT FALSE,
    
    -- Offense characteristics
    attempt_complete_flag VARCHAR(1),
    method_entry_code VARCHAR(1),
    num_premises_entered INTEGER DEFAULT 0,
    
    -- Timestamp
    incident_date DATE NOT NULL,
    incident_hour INTEGER,
    report_date DATE,
    
    -- Data quality
    data_quality_score DECIMAL(3,2),
    source_state VARCHAR(2) NOT NULL,
    source_year INTEGER NOT NULL,
    load_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- Foreign key constraints
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (location_key) REFERENCES dim_location(location_key),
    FOREIGN KEY (offense_type_key) REFERENCES dim_offense_type(offense_type_key),
    FOREIGN KEY (offender_key) REFERENCES dim_offender(offender_key),
    FOREIGN KEY (victim_key) REFERENCES dim_victim(victim_key),
    FOREIGN KEY (demographics_key) REFERENCES dim_demographics(demographics_key)
);

CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_crime_incidents(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_location ON fact_crime_incidents(location_key);
CREATE INDEX IF NOT EXISTS idx_fact_offense ON fact_crime_incidents(offense_type_key);
CREATE INDEX IF NOT EXISTS idx_fact_state_year ON fact_crime_incidents(source_state, source_year);
CREATE INDEX IF NOT EXISTS idx_fact_incident_date ON fact_crime_incidents(incident_date);
CREATE INDEX IF NOT EXISTS idx_fact_cleared ON fact_crime_incidents(is_cleared);
CREATE INDEX IF NOT EXISTS idx_fact_gang ON fact_crime_incidents(is_gang_related);
"""

# ============================================================================
# BRIDGE TABLES (for many-to-many relationships)
# ============================================================================

CREATE_BRIDGE_INCIDENT_WEAPON = """
CREATE TABLE IF NOT EXISTS bridge_incident_weapon (
    incident_key BIGINT NOT NULL,
    weapon_type_id VARCHAR(10) NOT NULL,
    weapon_type_name VARCHAR(100),
    weapon_count INTEGER DEFAULT 1,
    PRIMARY KEY (incident_key, weapon_type_id),
    FOREIGN KEY (incident_key) REFERENCES fact_crime_incidents(incident_key)
);
"""

CREATE_BRIDGE_INCIDENT_BIAS = """
CREATE TABLE IF NOT EXISTS bridge_incident_bias (
    incident_key BIGINT NOT NULL,
    bias_motivation_id VARCHAR(10) NOT NULL,
    bias_motivation_name VARCHAR(100),
    PRIMARY KEY (incident_key, bias_motivation_id),
    FOREIGN KEY (incident_key) REFERENCES fact_crime_incidents(incident_key)
);
"""

CREATE_BRIDGE_VICTIM_INJURY = """
CREATE TABLE IF NOT EXISTS bridge_victim_injury (
    incident_key BIGINT NOT NULL,
    victim_key INTEGER NOT NULL,
    injury_type_id VARCHAR(10) NOT NULL,
    injury_type_name VARCHAR(100),
    PRIMARY KEY (incident_key, victim_key, injury_type_id),
    FOREIGN KEY (incident_key) REFERENCES fact_crime_incidents(incident_key),
    FOREIGN KEY (victim_key) REFERENCES dim_victim(victim_key)
);
"""

# ============================================================================
# METADATA TABLE
# ============================================================================

CREATE_ETL_METADATA = """
CREATE TABLE IF NOT EXISTS etl_metadata (
    etl_run_id INTEGER PRIMARY KEY,
    job_name VARCHAR(100) NOT NULL,
    start_timestamp TIMESTAMP NOT NULL,
    end_timestamp TIMESTAMP,
    status VARCHAR(20) NOT NULL, -- RUNNING, SUCCESS, FAILED
    records_processed INTEGER DEFAULT 0,
    records_inserted INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    records_failed INTEGER DEFAULT 0,
    error_message TEXT,
    parameters TEXT, -- JSON string
    execution_time_seconds DECIMAL(10,2)
);

CREATE INDEX IF NOT EXISTS idx_etl_metadata_job ON etl_metadata(job_name);
CREATE INDEX IF NOT EXISTS idx_etl_metadata_status ON etl_metadata(status);
"""

# ============================================================================
# AGGREGATE TABLES (Materialized for Performance)
# ============================================================================

CREATE_AGG_CRIME_MONTHLY = """
CREATE TABLE IF NOT EXISTS agg_crime_monthly (
    state_code VARCHAR(2) NOT NULL,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    offense_category VARCHAR(100) NOT NULL,
    total_incidents INTEGER DEFAULT 0,
    total_offenders INTEGER DEFAULT 0,
    total_victims INTEGER DEFAULT 0,
    total_arrests INTEGER DEFAULT 0,
    clearance_rate DECIMAL(5,2),
    violent_crime_count INTEGER DEFAULT 0,
    property_crime_count INTEGER DEFAULT 0,
    avg_property_loss DECIMAL(12,2),
    PRIMARY KEY (state_code, year, month, offense_category)
);

CREATE INDEX IF NOT EXISTS idx_agg_monthly_state_year ON agg_crime_monthly(state_code, year);
"""

CREATE_AGG_CRIME_HOTSPOTS = """
CREATE TABLE IF NOT EXISTS agg_crime_hotspots (
    rank INTEGER PRIMARY KEY,
    state_code VARCHAR(2) NOT NULL,
    county_name VARCHAR(100),
    city_name VARCHAR(100),
    agency_name VARCHAR(200),
    time_period VARCHAR(20), -- LAST_30_DAYS, LAST_3_MONTHS, LAST_YEAR
    total_incidents INTEGER DEFAULT 0,
    crime_rate_per_100k DECIMAL(10,2),
    violent_crime_rate DECIMAL(10,2),
    property_crime_rate DECIMAL(10,2),
    trend_indicator VARCHAR(20), -- INCREASING, STABLE, DECREASING
    risk_score DECIMAL(5,2)
);
"""

# ============================================================================
# ALL TABLES LIST (for initialization)
# ============================================================================

ALL_DDL_STATEMENTS = [
    CREATE_DIM_DATE,
    CREATE_DIM_LOCATION,
    CREATE_DIM_OFFENSE_TYPE,
    CREATE_DIM_OFFENDER,
    CREATE_DIM_VICTIM,
    CREATE_DIM_DEMOGRAPHICS,
    CREATE_FACT_CRIME_INCIDENTS,
    CREATE_BRIDGE_INCIDENT_WEAPON,
    CREATE_BRIDGE_INCIDENT_BIAS,
    CREATE_BRIDGE_VICTIM_INJURY,
    CREATE_ETL_METADATA,
    CREATE_AGG_CRIME_MONTHLY,
    CREATE_AGG_CRIME_HOTSPOTS,
]
