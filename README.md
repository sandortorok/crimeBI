# USA Crime Intelligence Platform

**Egyetemi BI projekt** — Komplex bűnügyi elemző rendszer FBI NIBRS és US Census adatok integrálásával.

**Hallgató:** Török Sándor (JU47BZ) — torok.sandor1@gmail.com  
**Félév:** 2025/26/2 tavasz

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![DuckDB](https://img.shields.io/badge/database-DuckDB-orange)
![Streamlit](https://img.shields.io/badge/dashboard-Streamlit-red)

---

## Tartalom

- [Projekt Bemutató](#projekt-bemutató)
- [Adatforrások](#adatforrások)
- [Adatstruktúra](#adatstruktúra)
- [ETL Pipeline](#etl-pipeline)
- [Machine Learning](#machine-learning)
- [Dashboard](#dashboard)
- [Telepítés és Használat](#telepítés-és-használat)
- [Tesztelés](#tesztelés)

---

## Projekt Bemutató

Az **USA Crime Intelligence Platform** döntéstámogató BI rendszer, amely:

- Azonosítja a bűnözési mintákat és trendeket 2020–2024 között
- Előrejelzi a várható bűnözési szinteket gépi tanulással
- Feltérképezi a területi összefüggéseket és hotspotokat
- Detektálja az anomáliákat és szokatlan incidenseket
- Interaktív Streamlit dashboardon vizualizálja az adatokat

**Célközönség:** bűnüldöző szervek, önkormányzatok, kutatók, adatanalisták.

---

## Adatforrások

### 1. FBI NIBRS (National Incident-Based Reporting System)

- **URL:** https://cde.ucr.cjis.gov/LATEST/webapp/#/pages/downloads
- **Formátum:** CSV fájlok ZIP archívumokban (~18 MB/állam/év)
- **Terjedelem:** 51 állam × 2020–2024 (~251 ZIP, ~4.5 GB)
- **Adatok:** Bűnügyi incidensek, áldozatok, elkövetők, helyszínek, offense típusok, fegyverek, letartóztatások

### 2. US Census Bureau API

- **URL:** https://api.census.gov/data
- **Dataset:** American Community Survey 5-year (ACS5)
- **Adatok:** Populáció, medián jövedelem, munkanélküliség, iskolázottság, etnikai összetétel
- **Granularitás:** Állam szint

---

## Adatstruktúra

### Medallion Architecture (4 réteg)

```
data_lake/
├── RAW/
│   ├── nibrs_extracted/     ZIP-ből kicsomagolt CSV fájlok (~25 GB)
│   └── census_raw/          Census API nyers JSON válaszok
├── STAGE/
│   ├── nibrs_cleaned/       Tisztított, validált CSV fájlok
│   ├── census_cleaned/      Tisztított demográfiai adatok
│   └── validation_reports/  ETL-6 validációs riportok (JSON/CSV)
├── DWH/
│   └── crime_dwh.duckdb     Star schema adatbázis (DuckDB)
└── MARTS/
    ├── daily_crimes.parquet
    ├── monthly_crimes.parquet
    ├── yearly_crimes.parquet
    ├── crime_hotspots.parquet
    ├── kpi_summary.parquet
    ├── offense_trends.parquet
    └── models/              Betanított ML modellek (joblib .pkl)
```

### Star Schema (DuckDB)

```
                    ┌──────────────┐
                    │   dim_date   │
                    └──────┬───────┘
                           │
         ┌─────────────────┼──────────────────┐
         │                 │                  │
┌────────┴───────┐  ┌──────┴──────────┐  ┌───┴──────────────┐
│  dim_location  │  │ fact_crime_     │  │ dim_offense_type │
│  (SCD Type 2) │  │   incidents     │  └──────────────────┘
└────────────────┘  │                 │
                    │ FK: date_key    │  ┌──────────────────┐
                    │ FK: location_key│  │   dim_offender   │
                    │ FK: offense_key │  └──────────────────┘
                    │ FK: offender_key│
                    │ FK: victim_key  │  ┌──────────────────┐
                    │ FK: demographics│  │    dim_victim    │
                    └─────────────────┘  └──────────────────┘
                                         ┌──────────────────┐
                                         │ dim_demographics │
                                         └──────────────────┘
```

**Bridge táblák:** `bridge_incident_weapon`, `bridge_incident_bias`, `bridge_victim_injury`

---

## ETL Pipeline

6 egymást követő job, Python 3.11, OOP design pattern, Loguru logging, argparse CLI.

### ETL-1: Extract (`src/etl/etl_01_extract.py`)

ZIP fájlok kicsomagolása + Census API lekérdezések.

```powershell
python src/etl/etl_01_extract.py --years 2024
python src/etl/etl_01_extract.py --years 2024 --states AL,CA --force
python src/etl/etl_01_extract.py --census-only --years 2023
```

### ETL-2: Clean (`src/etl/etl_02_clean.py`)

Adattisztítás Polars-szal: NULL-kezelés (>50% NULL → oszlop eltávolítva), duplikáció-szűrés, dátum normalizálás, IQR outlier detektálás (log only).

```powershell
python src/etl/etl_02_clean.py
python src/etl/etl_02_clean.py --null-threshold 0.6 --limit 5
```

### ETL-3: Transform (`src/etl/etl_03_transform.py`)

Star schema feltöltése DuckDB-be: `dim_date` (teljes dátumtábla 2020–2025), `dim_offense_type`, `dim_location` (SCD Type 2), `fact_crime_incidents`.

```powershell
python src/etl/etl_03_transform.py
python src/etl/etl_03_transform.py --limit 3
```

### ETL-4: Enrich (`src/etl/etl_04_enrich.py`)

Census API demográfiai adatok betöltése `dim_demographics`-ba, crime rate számítás (per 100k fő). API kulcs nélkül kihagyható.

```powershell
python src/etl/etl_04_enrich.py --years 2024
python src/etl/etl_04_enrich.py --skip-census
```

### ETL-5: Load Marts (`src/etl/etl_05_load_marts.py`)

6 data mart generálása DuckDB-ben + Parquet export (ZSTD tömörítéssel):
- `mart_daily_crimes`, `mart_monthly_crimes`, `mart_yearly_crimes` (YoY % változással)
- `mart_crime_hotspots` (Top 100 helyszín)
- `mart_kpi_summary` (összesített KPI-k, állam szinten is)
- `mart_offense_trends` (havi offense rangsor)

```powershell
python src/etl/etl_05_load_marts.py
```

### ETL-6: Validate (`src/etl/etl_06_validate.py`)

27 adatminőség ellenőrzés: row count minimum, NULL kritikus mezőkön, FK integritás (fact→dim), dátum tartomány, üzleti szabályok (property_loss ≥ 0, offense_count > 0), PK egyediség. Eredmény JSON + CSV riportba mentve.

```powershell
python src/etl/etl_06_validate.py
```

### Teljes pipeline

```powershell
python src/etl/etl_01_extract.py --years 2024
python src/etl/etl_02_clean.py
python src/etl/etl_03_transform.py
python src/etl/etl_04_enrich.py --skip-census
python src/etl/etl_05_load_marts.py
python src/etl/etl_06_validate.py
```

---

## Machine Learning

### Prophet Idősor Előrejelzés (`src/ml/forecasting.py`)

Havi bűnözési trendek 3–12 hónapos előrejelzése. Multiplicative seasonality, 95% CI. Modell mentése joblib-bal.

```powershell
python src/ml/forecasting.py --periods 12
python src/ml/forecasting.py --state California --evaluate
```

### Anomália Detektálás (`src/ml/anomaly_detection.py`)

Isolation Forest 11 feature-rel (offense_count, victim_count, property_loss, demográfiai mutatók). StandardScaler, 5% contamination. Eredmény: anomaly_score 0–1, binary flag.

```powershell
python src/ml/anomaly_detection.py --train --save-anomalies
python src/ml/anomaly_detection.py --state Texas
```

### Kockázati Predikció (`src/ml/risk_prediction.py`)

XGBoost multi-class classifier: Low/Medium/High kockázati szint county szinten. 12 feature, 80/20 train-test split, feature importance output.

```powershell
python src/ml/risk_prediction.py --train --predict
```

---

## Dashboard

Streamlit multi-page alkalmazás, Plotly interaktív diagramok. Elérhető: http://localhost:8501

```powershell
cd src/dashboard
streamlit run app.py
```

### Oldal 1: Crime Overview (`pages/1_Crime_Overview.py`)

- **KPI-k:** Total Incidents, Clearance Rate, High Severity Crimes, Property Loss ($M)
- **Vizualizációk:** Havi trend (line chart), Top 10 offense kategória (bar chart), Choropleth USA térkép (crime rate by state)
- **Szűrők:** Év tartomány, Állam (multiselect), Offense kategória

### Oldal 2: Victim & Offender Analytics (`pages/2_Victim_Offender_Analytics.py`)

- **KPI-k:** Total Victims, Incidents with Victims, Incidents with Offenders
- **Vizualizációk:** Demográfiai bontás (életkor, nem, etnikum) tab layoutban Victims/Offenders váltással, Severity distribution (pie chart)
- **Táblák:** Expanderben drill-down nézettel

### Oldal 3: Predictive Analytics (`pages/3_Predictive_Analytics.py`)

- **KPI-k:** Next Month Prediction, Anomalies Detected, High Risk States
- **Vizualizációk:** 12 hónapos forecast (confidence intervallummal), Anomália scatter plot, Crime Risk choropleth (0–100 score)
- **Beállítások:** Forecast állam kiválasztás, forecast horizon slider (3–24 hónap)

---

## Telepítés és Használat

### Előfeltételek

- Python 3.11+
- 20 GB+ szabad lemezterület (adatokhoz)
- Chrome (scraper futtatáshoz)

### 1. Telepítés

```powershell
git clone <repository_url>
cd crimeBI

# Függőségek
pip install -r requirements.txt
```

### 2. Konfiguráció

A `config/config.yaml` tartalmazza az összes beállítást. Az adatok helye alapértelmezetten:

```
C:/Users/<user>/Desktop/crimeBI/data_lake/
C:/Users/<user>/Desktop/crimeBI/nibrs_downloads/
```

Census API kulcs (opcionális, az ETL-4 enrich lépéshez):

```powershell
cp .env.example .env
# Szerkeszd: CENSUS_API_KEY=your_key_here
# API kulcs igénylés: https://api.census.gov/data/key_signup.html
```

### 3. Adatbázis inicializálása

```powershell
python src/utils/init_database.py
```

### 4. NIBRS adatok letöltése

```powershell
python scripts/nibrs_dropdown_scraper.py --years 2024 --output nibrs_downloads
```

A scraper Selenium + Chrome-ot használ az FBI weboldalról (~18 MB/állam).

### 5. ETL futtatása → Dashboard indítása

Lásd az [ETL Pipeline](#etl-pipeline) szekciót.

### Adatbázis böngésző

```powershell
python src/utils/init_database.py --info
python scripts/browse_db.py
```

---

## Tesztelés

```powershell
# Összes teszt
pytest -v

# Coverage riporttal
pytest --cov=src --cov-report=html

# Modul szinten
pytest tests/test_utils/ -v
pytest tests/test_etl/ -v
```

**Tesztfájlok:**
- `tests/test_utils/test_config_loader.py` — YAML konfiguráció, singleton pattern
- `tests/test_utils/test_db_connector.py` — DuckDB kapcsolat, query végrehajtás
- `tests/test_etl/test_etl_transform.py` — Star schema validáció, FK kapcsolatok
- `tests/test_ml/test_forecasting.py` — Prophet modell training, output struktúra

---

## Technológiai Stack

| Réteg | Technológia |
|-------|-------------|
| Adatbázis | DuckDB 1.5+ (OLAP, in-process) |
| Fájlformátum | Apache Parquet (ZSTD tömörítés) |
| ETL | Python 3.11, Pandas 3+, Polars 1.4+ |
| ML | Prophet, scikit-learn (Isolation Forest), XGBoost |
| Dashboard | Streamlit 1.28+, Plotly |
| Logging | Loguru |
| Konfiguráció | PyYAML, python-dotenv |
| Tesztelés | pytest, pytest-cov |

---

## Adatforrások és Hivatkozások

- [FBI Crime Data Explorer](https://cde.ucr.cjis.gov/)
- [US Census Bureau API](https://api.census.gov/data)
- [DuckDB Dokumentáció](https://duckdb.org/docs/)
- [Streamlit Dokumentáció](https://docs.streamlit.io/)
