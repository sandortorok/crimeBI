"""
DuckDB Database Connector
Manages connections and operations for the Data Warehouse
"""

import duckdb
from pathlib import Path
from typing import Optional, List, Dict, Any
import pandas as pd

from .config_loader import get_config
from .logger import get_logger


class DuckDBConnector:
    """DuckDB database connection manager"""

    def __init__(self, db_path: str = None, read_only: bool = False):
        """
        Initialize DuckDB connector
        
        Args:
            db_path: Path to DuckDB database file (default: from config)
            read_only: Open in read-only mode
        """
        self.config = get_config()
        self.log = get_logger('duckdb')
        
        # Get database path
        if db_path is None:
            db_path = self.config.get_path('database.duckdb.path')
        else:
            db_path = Path(db_path)
        
        self.db_path = db_path
        self.read_only = read_only
        self.connection: Optional[duckdb.DuckDBPyConnection] = None
        
        # Ensure directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
    def connect(self) -> duckdb.DuckDBPyConnection:
        """
        Establish database connection
        
        Returns:
            DuckDB connection object
        """
        if self.connection is not None:
            return self.connection
        
        try:
            self.connection = duckdb.connect(
                str(self.db_path),
                read_only=self.read_only
            )
            
            # Configure DuckDB settings
            memory_limit = self.config.get('database.duckdb.memory_limit', '8GB')
            threads = self.config.get('database.duckdb.threads', 4)
            
            self.connection.execute(f"SET memory_limit='{memory_limit}'")
            self.connection.execute(f"SET threads={threads}")
            
            self.log.info(f"Connected to DuckDB: {self.db_path}")
            return self.connection
            
        except Exception as e:
            self.log.error(f"Failed to connect to DuckDB: {e}")
            raise
    
    def close(self):
        """Close database connection"""
        if self.connection:
            self.connection.close()
            self.connection = None
            self.log.info("DuckDB connection closed")
    
    def execute(self, query: str, params: tuple = None) -> duckdb.DuckDBPyConnection:
        """
        Execute a SQL query
        
        Args:
            query: SQL query string
            params: Query parameters (optional)
            
        Returns:
            DuckDB connection (for chaining)
        """
        conn = self.connect()
        
        try:
            if params:
                result = conn.execute(query, params)
            else:
                result = conn.execute(query)
            return result
        except Exception as e:
            self.log.error(f"Query execution failed: {e}")
            self.log.debug(f"Query: {query}")
            raise
    
    def execute_many(self, queries: List[str]):
        """
        Execute multiple SQL queries
        
        Args:
            queries: List of SQL query strings
        """
        conn = self.connect()
        
        for query in queries:
            try:
                conn.execute(query)
            except Exception as e:
                self.log.error(f"Query failed: {query[:100]}... - Error: {e}")
                raise
    
    def query_df(self, query: str, params: tuple = None) -> pd.DataFrame:
        """
        Execute query and return results as Pandas DataFrame
        
        Args:
            query: SQL query string
            params: Query parameters (optional)
            
        Returns:
            Pandas DataFrame with results
        """
        result = self.execute(query, params)
        return result.df()
    
    def insert_dataframe(self, table_name: str, df: pd.DataFrame, mode: str = 'append'):
        """
        Insert Pandas DataFrame into table
        
        Args:
            table_name: Target table name
            df: Pandas DataFrame to insert
            mode: Insert mode - 'append' (default) or 'replace'
                 'append': INSERT INTO existing table
                 'replace': DROP and recreate table
        
        Raises:
            ValueError: If mode is not 'append' or 'replace'
        """
        if mode not in ['append', 'replace']:
            raise ValueError(f"Invalid mode '{mode}'. Must be 'append' or 'replace'")
        
        if df.empty:
            self.log.warning(f"DataFrame is empty, skipping insert into {table_name}")
            return
        
        conn = self.connect()
        
        try:
            if mode == 'replace':
                # Drop table if exists
                self.execute(f"DROP TABLE IF EXISTS {table_name}")
                self.log.debug(f"Dropped table: {table_name}")
            
            # Register DataFrame as temporary view
            conn.register('temp_df', df)
            
            # Insert from temporary view
            query = f"INSERT INTO {table_name} SELECT * FROM temp_df"
            conn.execute(query)
            
            # Unregister temporary view
            conn.unregister('temp_df')
            
            row_count = len(df)
            self.log.info(f"Inserted {row_count} rows into {table_name}")
            
        except Exception as e:
            self.log.error(f"Failed to insert DataFrame into {table_name}: {e}")
            raise
    
    def table_exists(self, table_name: str, schema: str = 'main') -> bool:
        """
        Check if table exists
        
        Args:
            table_name: Name of the table
            schema: Schema name (default: 'main')
            
        Returns:
            True if table exists
        """
        query = """
            SELECT COUNT(*) as cnt
            FROM information_schema.tables
            WHERE table_schema = ? AND table_name = ?
        """
        result = self.execute(query, (schema, table_name))
        count = result.fetchone()[0]
        return count > 0
    
    def get_table_info(self, table_name: str) -> pd.DataFrame:
        """
        Get information about table columns
        
        Args:
            table_name: Name of the table
            
        Returns:
            DataFrame with column information
        """
        query = f"DESCRIBE {table_name}"
        return self.query_df(query)
    
    def load_csv(self, csv_path: str, table_name: str, **kwargs):
        """
        Load CSV file into table
        
        Args:
            csv_path: Path to CSV file
            table_name: Target table name
            **kwargs: Additional options (header, delimiter, etc.)
        """
        options = {
            'header': kwargs.get('header', True),
            'delimiter': kwargs.get('delimiter', ','),
            'nullstr': kwargs.get('nullstr', ''),
        }
        
        options_str = ', '.join(f"{k}={v}" for k, v in options.items())
        
        query = f"""
            CREATE TABLE IF NOT EXISTS {table_name} AS
            SELECT * FROM read_csv_auto('{csv_path}', {options_str})
        """
        
        self.execute(query)
        self.log.info(f"Loaded CSV into table: {table_name}")
    
    def load_parquet(self, parquet_path: str, table_name: str):
        """
        Load Parquet file into table
        
        Args:
            parquet_path: Path to Parquet file
            table_name: Target table name
        """
        query = f"""
            CREATE TABLE IF NOT EXISTS {table_name} AS
            SELECT * FROM read_parquet('{parquet_path}')
        """
        
        self.execute(query)
        self.log.info(f"Loaded Parquet into table: {table_name}")
    
    def export_to_parquet(self, table_name: str, output_path: str):
        """
        Export table to Parquet file
        
        Args:
            table_name: Source table name
            output_path: Output Parquet file path
        """
        query = f"""
            COPY {table_name} TO '{output_path}' (FORMAT PARQUET)
        """
        
        self.execute(query)
        self.log.info(f"Exported table {table_name} to: {output_path}")
    
    def get_row_count(self, table_name: str) -> int:
        """
        Get number of rows in table
        
        Args:
            table_name: Name of the table
            
        Returns:
            Row count
        """
        query = f"SELECT COUNT(*) FROM {table_name}"
        result = self.execute(query)
        return result.fetchone()[0]
    
    def get_schema(self, table_name: str) -> Dict[str, str]:
        """
        Get table schema as dictionary
        
        Args:
            table_name: Name of the table
            
        Returns:
            Dictionary mapping column names to types
        """
        info = self.get_table_info(table_name)
        return dict(zip(info['column_name'], info['column_type']))
    
    def __enter__(self):
        """Context manager entry"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.close()


# Global connection instance
_db_connection = None


def get_db() -> DuckDBConnector:
    """
    Get global database connection (singleton pattern)
    
    Returns:
        DuckDBConnector instance
    """
    global _db_connection
    if _db_connection is None:
        _db_connection = DuckDBConnector()
    return _db_connection


if __name__ == "__main__":
    # Test database connector
    with DuckDBConnector() as db:
        # Create test table
        db.execute("""
            CREATE TABLE IF NOT EXISTS test_table (
                id INTEGER,
                name VARCHAR,
                value DOUBLE
            )
        """)
        
        # Insert test data
        db.execute("""
            INSERT INTO test_table VALUES
            (1, 'Alice', 100.5),
            (2, 'Bob', 200.3),
            (3, 'Charlie', 150.7)
        """)
        
        # Query data
        df = db.query_df("SELECT * FROM test_table")
        print(df)
        
        # Get table info
        print("\nTable Schema:")
        print(db.get_schema('test_table'))
        
        print(f"\nRow count: {db.get_row_count('test_table')}")
