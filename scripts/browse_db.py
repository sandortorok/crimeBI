"""
DuckDB Adatbázis Böngésző
Használat: python browse_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import duckdb
import pandas as pd

pd.set_option('display.max_columns', None)
pd.set_option('display.width', None)
pd.set_option('display.max_colwidth', 50)

# READ-ONLY mód - így működik még ha a Streamlit is fut!
db = duckdb.connect('data_lake/DWH/crime_dwh.duckdb', read_only=True)

print("=" * 80)
print("USA CRIME INTELLIGENCE PLATFORM - ADATBÁZIS BÖNGÉSZŐ")
print("=" * 80)

# Táblák listája
print("\n📊 ELÉRHETŐ TÁBLÁK:")
tables = db.execute("SHOW TABLES").df()
print(tables)

print("\n" + "=" * 80)

while True:
    print("\nVálassz parancsot:")
    print("  1 - Tábla szerkezet megtekintése")
    print("  2 - Tábla adatok megtekintése (első 20 sor)")
    print("  3 - Egyedi SQL lekérdezés futtatása")
    print("  4 - Gyors statisztikák")
    print("  5 - Offense kategóriák eloszlása")
    print("  6 - Állam szerinti eloszlás")
    print("  7 - Havi trend")
    print("  0 - Kilépés")

    choice = input("\nVálasztás: ").strip()

    if choice == '0':
        print("Viszlát!")
        break

    elif choice == '1':
        table = input("Tábla neve: ").strip()
        try:
            result = db.execute(f"DESCRIBE {table}").df()
            print(f"\n📋 {table} szerkezet:")
            print(result)
        except Exception as e:
            print(f"❌ Hiba: {e}")

    elif choice == '2':
        table = input("Tábla neve: ").strip()
        limit = input("Hány sor? (alapértelmezett: 20): ").strip() or "20"
        try:
            result = db.execute(f"SELECT * FROM {table} LIMIT {limit}").df()
            print(f"\n📊 {table} adatok (első {limit} sor):")
            print(result)
        except Exception as e:
            print(f"❌ Hiba: {e}")

    elif choice == '3':
        print("\nÍrd be az SQL lekérdezést (egy sorban):")
        sql = input("SQL: ").strip()
        try:
            result = db.execute(sql).df()
            print("\n📊 Lekérdezés eredménye:")
            print(result)
        except Exception as e:
            print(f"❌ Hiba: {e}")

    elif choice == '4':
        print("\n📈 GYORS STATISZTIKÁK:")

        stats = [
            ("Összes incidens", "SELECT COUNT(*) as count FROM fact_crime_incidents"),
            ("Offense típusok", "SELECT COUNT(*) as count FROM dim_offense_type"),
            ("Lokációk", "SELECT COUNT(*) as count FROM dim_location"),
            ("Dátum tartomány", "SELECT MIN(full_date) as min, MAX(full_date) as max FROM dim_date"),
        ]

        for name, sql in stats:
            result = db.execute(sql).fetchone()
            print(f"  {name}: {result}")

    elif choice == '5':
        print("\n📊 OFFENSE KATEGÓRIÁK ELOSZLÁSA:")
        result = db.execute("""
            SELECT
                ot.offense_category,
                COUNT(*) as count,
                ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER(), 2) as percentage
            FROM fact_crime_incidents f
            INNER JOIN dim_offense_type ot ON f.offense_type_key = ot.offense_type_key
            GROUP BY ot.offense_category
            ORDER BY count DESC
        """).df()
        print(result)

    elif choice == '6':
        print("\n🗺️ ÁLLAM SZERINTI ELOSZLÁS (Top 15):")
        result = db.execute("""
            SELECT
                l.state_name,
                COUNT(*) as incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_location l ON f.location_key = l.location_key
            GROUP BY l.state_name
            ORDER BY incident_count DESC
            LIMIT 15
        """).df()
        print(result)

    elif choice == '7':
        print("\n📅 HAVI TREND (2024):")
        result = db.execute("""
            SELECT
                d.year,
                d.month,
                COUNT(*) as incident_count
            FROM fact_crime_incidents f
            INNER JOIN dim_date d ON f.date_key = d.date_key
            WHERE d.year = 2024
            GROUP BY d.year, d.month
            ORDER BY d.month
        """).df()
        print(result)

    else:
        print("❌ Érvénytelen választás!")

print("\n" + "=" * 80)
