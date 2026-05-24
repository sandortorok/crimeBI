"""
Unit tests for db_connector module
"""

from src.utils.db_connector import DuckDBConnector, get_db


class TestDuckDBConnector:
    """Test DuckDBConnector class"""

    def test_get_db_singleton(self):
        """Test that get_db returns singleton instance"""
        db1 = get_db()
        db2 = get_db()
        assert db1 is db2

    def test_db_connection_exists(self):
        """Test that database connection is established"""
        db = get_db()
        assert isinstance(db, DuckDBConnector)
        assert db.connect() is not None
        assert db.connection is not None

    def test_simple_query(self):
        """Test executing a simple query"""
        db = get_db()

        # Simple SELECT query
        result = db.execute("SELECT 1 AS test_value").fetchone()
        assert result is not None
        assert result[0] == 1

    def test_create_and_query_temp_table(self):
        """Test creating and querying a temporary table"""
        db = get_db()

        # Create temp table
        db.execute("""
            CREATE OR REPLACE TEMP TABLE test_table AS
            SELECT 1 AS id, 'test' AS name
        """)

        # Query it
        result = db.execute("SELECT * FROM test_table").fetchone()
        assert result is not None
        assert result[0] == 1
        assert result[1] == 'test'

    def test_dataframe_conversion(self):
        """Test converting query result to DataFrame"""
        db = get_db()

        # Execute query and get DataFrame
        df = db.execute("SELECT 1 AS col1, 'test' AS col2").df()

        assert len(df) == 1
        assert 'col1' in df.columns
        assert 'col2' in df.columns
        assert df.iloc[0]['col1'] == 1
        assert df.iloc[0]['col2'] == 'test'
