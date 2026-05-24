# USA Crime Intelligence Platform — Projekt Állapot

**Utolsó frissítés:** 2026-05-06  
**Státusz:** Aktív fejlesztés — adatok letöltés alatt, infrastruktúra kész

---

## Összefoglalás

| Komponens | Állapot | Megjegyzés |
|-----------|---------|------------|
| Infrastruktúra & konfiguráció | Kész | C:\ meghajtóra migrálva |
| NIBRS adatok letöltése | Folyamatban | 2024, 51 állam (scraper fut) |
| DuckDB adatbázis (schema) | Kész | 13 tábla inicializálva |
| ETL-1 Extract | Kész | ZIP + Census API |
| ETL-2 Clean | Kész | Polars-alapú |
| ETL-3 Transform | Részleges | victim/offender FK NULL (TODO) |
| ETL-4 Enrich | Kész | API kulcs szükséges a Census részhez |
| ETL-5 Load Marts | Kész | 6 mart, Parquet export |
| ETL-6 Validate | Kész | 27 ellenőrzés, JSON/CSV riport |
| Dashboard 1 (Crime Overview) | Kész | Adatfüggő |
| Dashboard 2 (Victim & Offender) | Kész | Adatfüggő |
| Dashboard 3 (Predictive) | Részleges | Mozgóátlag + mock anomália |
| Prophet ML modul | Kész | Adatfüggő (min. 24 hónap kell) |
| Isolation Forest modul | Kész | Adatfüggő |
| XGBoost Risk Prediction | Kész | Adatfüggő + Census API |
| Unit tesztek | Részleges | 4 tesztfájl, ~70% célérték |

---

## Részletes Állapot

### Infrastruktúra

- Konfiguráció: `config/config.yaml` — összes útvonal frissítve `C:\Users\mpete\Desktop\crimeBI\` alá
- DuckDB adatbázis: `data_lake/DWH/crime_dwh.duckdb` — létrehozva, 13 tábla
- Data lake mappa struktúra: létrehozva
- Logolás: Loguru, `logs/crime_bi.log`

### ETL-1: Extract

Teljesen működőképes.
- `NIBRSExtractor`: ZIP fájlok kicsomagolása `nibrs_downloads/` → `data_lake/RAW/nibrs_extracted/`
- `CensusExtractor`: Census ACS5 API lekérdezés — kihagyja ha nincs API kulcs
- Metaadat mentés: `extraction_metadata.json`
- CLI: `--years`, `--states`, `--force`, `--limit`, `--census-only`, `--nibrs-only`

### ETL-2: Clean

Teljesen működőképes.
- Polars-alapú (gyors, memória-hatékony)
- NULL-kezelés: >50% NULL arányú oszlopok eltávolítva (konfigurálható)
- Duplikáció: `unique()` alapján eltávolítva
- Outlier: IQR detektálás — csak logolás, nem távolít el (konzervatív megközelítés)
- Output: `data_lake/STAGE/nibrs_cleaned/` CSV

### ETL-3: Transform

**Részlegesen kész — ismert limitációk:**

Működik:
- `dim_date`: teljes 2020–2025 dátumtábla (2,192 sor)
- `dim_offense_type`: offense kódok kategorizálással (violent/property/drug/white-collar)
- `dim_location`: állam + agency adatok, SCD Type 2 struktúra, lat/lon
- `fact_crime_incidents`: alap incidensek betöltve

**Ismert hiányosságok (TODO a kódban):**
- `victim_key` és `offender_key` NULL a fact táblában (dim_victim/dim_offender nincs feltöltve)
- `property_loss_amount` = 0 (property CSV nincs feldolgozva)
- `weapon_count`, `is_gang_related`, `is_hate_crime`, `is_domestic_violence` = 0/False
- Jelenlegi limit: max **100 sor per state-year mappa** (tesztelési célból — éles futtatáshoz eltávolítandó)

### ETL-4: Enrich

Teljesen működőképes (Census API kulcs nélkül kihagyja a census lépést).
- Census ACS5 adatok betöltése `dim_demographics`-ba
- Tenacity retry logic (3 próba, exponential backoff)
- Crime rate számítás (per 100k) — csak ha van demographics adat
- `--skip-census` paraméter API kulcs nélküli futáshoz

### ETL-5: Load Marts

Teljesen működőképes (ha ETL-3 után vannak fact adatok).
- 6 mart SQL aggregációval DuckDB-ben
- Parquet export ZSTD tömörítéssel
- YoY % számítás a yearly martban

**Ismert apró eltérés:** a SQL-ben `dem.total_population` és `dem.median_household_income` szerepel, de a schema oszlopnevei `population` ill. `median_income` — ez futáskor SQL hibát okoz ha dim_demographics nem üres.

### ETL-6: Validate

Teljesen működőképes.
- 27 ellenőrzés 6 kategóriában
- JSON + CSV riport mentése `data_lake/STAGE/validation_reports/`-ba
- Konfigurálható error threshold (alapért. 5%)

### Dashboard

Technológiailag kész, adatfüggő.

**Page 1 & 2:** SQL lekérdezések működnek, ha van fact adat. Szűrők, KPI-k, Plotly vizualizációk mind implementálva.

**Page 3 — Részleges:**
- Forecast: jelenleg egyszerű mozgóátlag (nem valódi Prophet) — ha nincs legalább 24 hónap historikus adat, üzenet jelenik meg. Prophet modul (`src/ml/forecasting.py`) kész, de adatot igényel.
- Anomália: véletlenszerű mock score-ok (nem valódi Isolation Forest) — a modul (`src/ml/anomaly_detection.py`) kész.
- Risk heatmap: crime rate alapján normalizálva, működik.

### ML Modellek

Mind a három modul kész és futtatható, ha elegendő adat van a DuckDB-ben:

- **Prophet** (`forecasting.py`): Min. 24 hónap kell; MAE/RMSE/MAPE metrikák
- **Isolation Forest** (`anomaly_detection.py`): 11 feature, StandardScaler, anomaly score 0–1
- **XGBoost** (`risk_prediction.py`): Low/Medium/High osztályozás, feature importance output

**Nem implementált (csak specifikációban szerepel):**
- LSTM neurális háló
- K-Means klaszterezés

---

## Mi hiányzik a Specifikációból

| Spec elem | Állapot |
|-----------|---------|
| 4. dashboard oldal (Demographic Correlation) | Nincs implementálva |
| LSTM neurális háló | Nincs implementálva |
| K-Means klaszterezés | Nincs implementálva |
| Great Expectations framework | Helyettesítve custom validátorral (ETL-6) |
| Pentaho CE Scheduler | Nincs — manuális CLI futtatás |

---

## Következő Lépések

1. **Adatok letöltése** — scraper fut (2024, 51 állam)
2. **ETL pipeline futtatása** — letöltés után szekvenciálisan
3. **ETL-3 limit eltávolítása** — `load_fact_incidents_sample(limit=100)` → teljes adat
4. **ETL-3 kiegészítése** — victim/offender dim feltöltése, property loss
5. **ETL-5 SQL javítása** — `dem.total_population` → `dem.population`
6. **ML modellek betanítása** — elegendő adat után
7. **(Opcionális)** 4. dashboard oldal — Demographic Correlation
8. **(Opcionális)** LSTM implementáció

---

## Futtatási Parancsok

```powershell
# 1. Adatok letöltése (ha még nem fut)
python scripts/nibrs_dropdown_scraper.py --years 2024 --output nibrs_downloads

# 2. Adatbázis init (ha nem lett volna)
python src/utils/init_database.py

# 3. ETL pipeline
python src/etl/etl_01_extract.py --years 2024
python src/etl/etl_02_clean.py
python src/etl/etl_03_transform.py
python src/etl/etl_04_enrich.py --skip-census
python src/etl/etl_05_load_marts.py
python src/etl/etl_06_validate.py

# 4. Dashboard
cd src/dashboard
streamlit run app.py

# 5. ML modellek (adatok után)
python src/ml/forecasting.py --periods 12 --evaluate
python src/ml/anomaly_detection.py --train --save-anomalies
python src/ml/risk_prediction.py --train --predict
```
