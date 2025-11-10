"""
Database Initialization Script
Creates all tables in the DuckDB Data Warehouse
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.db_connector import DuckDBConnector
from utils.logger import get_logger
from utils.schema_ddl import ALL_DDL_STATEMENTS


def init_database(db_path: str = None, drop_existing: bool = False):
    """
    Initialize DuckDB database with star schema
    
    Args:
        db_path: Path to database file (default: from config)
        drop_existing: Drop all existing tables before creating (default: False)
    """
    log = get_logger('init_db')
    
    try:
        log.info("🔨 Starting database initialization...")
        
        # Connect to database
        db = DuckDBConnector(db_path=db_path)
        db.connect()
        
        # Drop existing tables if requested
        if drop_existing:
            log.warning("⚠️  Dropping all existing tables...")
            tables_to_drop = [
                'bridge_victim_injury',
                'bridge_incident_bias',
                'bridge_incident_weapon',
                'fact_crime_incidents',
                'agg_crime_hotspots',
                'agg_crime_monthly',
                'etl_metadata',
                'dim_demographics',
                'dim_victim',
                'dim_offender',
                'dim_offense_type',
                'dim_location',
                'dim_date',
            ]
            
            for table in tables_to_drop:
                try:
                    db.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
                    log.info(f"  Dropped: {table}")
                except Exception as e:
                    log.warning(f"  Could not drop {table}: {e}")
        
        # Create all tables
        log.info("📋 Creating star schema tables...")
        
        for i, ddl in enumerate(ALL_DDL_STATEMENTS, 1):
            try:
                db.execute(ddl)
                
                # Extract table name from DDL
                table_name = "unknown"
                if "CREATE TABLE" in ddl:
                    parts = ddl.split("CREATE TABLE IF NOT EXISTS")[1].split("(")[0].strip()
                    table_name = parts
                
                log.info(f"  [{i}/{len(ALL_DDL_STATEMENTS)}] ✓ Created: {table_name}")
                
            except Exception as e:
                log.error(f"  [{i}/{len(ALL_DDL_STATEMENTS)}] ✗ Failed: {e}")
                raise
        
        # Verify tables
        log.info("✅ Verifying created tables...")
        
        result = db.query_df("""
            SELECT table_name, 
                   (SELECT COUNT(*) FROM information_schema.columns 
                    WHERE table_name = t.table_name) as column_count
            FROM information_schema.tables t
            WHERE table_schema = 'main'
            ORDER BY table_name
        """)
        
        log.info(f"\n{result.to_string()}\n")
        log.info(f"✅ Database initialized successfully!")
        log.info(f"📊 Total tables created: {len(result)}")
        log.info(f"💾 Database location: {db.db_path}")
        
        db.close()
        return True
        
    except Exception as e:
        log.error(f"❌ Database initialization failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def show_database_info(db_path: str = None):
    """
    Display information about the database
    
    Args:
        db_path: Path to database file (default: from config)
    """
    log = get_logger('db_info')
    
    try:
        db = DuckDBConnector(db_path=db_path, read_only=True)
        db.connect()
        
        # Get all tables
        tables_df = db.query_df("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'main'
            ORDER BY table_name
        """)
        
        log.info("=" * 80)
        log.info("DATABASE INFORMATION")
        log.info("=" * 80)
        log.info(f"Database: {db.db_path}")
        log.info(f"Total Tables: {len(tables_df)}")
        log.info("")
        
        # Get details for each table
        for table_name in tables_df['table_name']:
            row_count = db.get_row_count(table_name)
            schema = db.get_schema(table_name)
            
            log.info(f"📋 {table_name}")
            log.info(f"   Rows: {row_count:,}")
            log.info(f"   Columns: {len(schema)}")
            log.info("")
        
        db.close()
        
    except Exception as e:
        log.error(f"Failed to show database info: {e}")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Initialize Crime BI Database')
    parser.add_argument('--db-path', type=str, help='Database file path')
    parser.add_argument('--drop', action='store_true', help='Drop existing tables')
    parser.add_argument('--info', action='store_true', help='Show database info')
    
    args = parser.parse_args()
    
    if args.info:
        show_database_info(args.db_path)
    else:
        success = init_database(args.db_path, args.drop)
        sys.exit(0 if success else 1)
