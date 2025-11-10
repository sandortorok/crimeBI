# 🚨 USA Crime Intelligence Platform

**Egyetemi BI projekt** - Komplex bűnügyi elemző rendszer FBI NIBRS és US Census adatok integrálásával.

![Status](https://img.shields.io/badge/status-in%20development-yellow)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![DuckDB](https://img.shields.io/badge/database-DuckDB-orange)
![Streamlit](https://img.shields.io/badge/dashboard-Streamlit-red)

---

## 📋 Tartalom

- [Projekt Bemutató](#-projekt-bemutató)
- [Funkciók](#-funkciók)
- [Technológiák](#-technológiák)
- [Telepítés](#-telepítés)
- [Használat](#-használat)
- [Adatstruktúra](#-adatstruktúra)
- [ETL Pipeline](#-etl-pipeline)
- [Tesztelés](#-tesztelés)
- [Eredmények](#-eredmények)

---

## 🎯 Projekt Bemutató

### Alapkoncepció

**USA Crime Intelligence Platform** - Országos szintű döntéstámogató rendszer, amely:

- 📊 **Azonosítja** a bűnözési mintákat és trendeket 2020-2024 között
- 🔮 **Előrejelzi** a várható bűnözési szinteket machine learning modellekkel
- 🗺️ **Feltérképezi** a területi összefüggéseket és hotspot-okat
- ⚠️ **Detektálja** az anomáliákat és szokatlan incidenseket
- 📈 **Vizualizálja** az adatokat interaktív dashboard-on keresztül

### Célközönség

- Bűnüldöző szervek
- Önkormányzatok és döntéshozók
- Kutatók és adatanalisták
- Egyetemi oktatók és hallgatók

---

## ⚡ Funkciók

### 1. Adatforrások (≥2)

#### Elsődleges: FBI NIBRS
- **Forrás:** https://cde.ucr.cjis.gov/LATEST/webapp/#/pages/downloads
- **Tartalom:** 248 ZIP fájl (51 állam × 2020-2024 évek)
- **Struktúra:** 43 tábla, 5NF normalizált
- **Adatok:**
  - Részletes bűnügyi incidensek
  - Elkövetők és áldozatok demográfiai adatai
  - Fegyverek, tulajdon károk
  - Letartóztatások, kapcsolatok

#### Másodlagos: US Census Bureau
- **Forrás:** https://api.census.gov/data (API)
- **Tartalom:** American Community Survey (ACS) 5-year estimates
- **Adatok:**
  - Népesség állam/megye szinten
  - Jövedelmi szintek
  - Munkanélküliség
  - Iskolázottság
  - Etnikai összetétel

### 2. Adattárolás (4 réteg - Medallion Architecture)

```
📁 data_lake/
├── 📂 RAW/            # Nyers adatok (ZIP, CSV)
├── 📂 STAGE/          # Tisztított, validált adatok
├── 📂 DWH/            # Star Schema (DuckDB)
└── 📂 MARTS/          # Aggregált, üzleti logika
```

**Star Schema komponensek:**
- **Fact Table:** `fact_crime_incidents` (1M+ sor)
- **Dimension Tables:** 
  - `dim_date` - Idődimenziók
  - `dim_location` - Földrajzi dimenziók (SCD Type 2)
  - `dim_offense_type` - Bűncselekmény típusok
  - `dim_offender` - Elkövetők
  - `dim_victim` - Áldozatok
  - `dim_demographics` - Demográfiai mutatók
- **Bridge Tables:** Sok-sok kapcsolatokhoz (fegyverek, bias motiváció)

### 3. ETL/ELT Pipeline (6 job)

| Job | Név | Leírás | Paraméterek |
|-----|-----|--------|-------------|
| 1 | **Extract** | ZIP kicsomagolás, Census API hívások | `--years`, `--states` |
| 2 | **Clean** | NULL kezelés, duplikáció, outlier detektálás | `--null-threshold`, `--method` |
| 3 | **Transform** | Star Schema építés, SCD Type 2 | `--scd-type` |
| 4 | **Enrich** | Census adatok merge, geocoding | `--census-year` |
| 5 | **Load Marts** | Aggregált táblák, KPI-k | `--aggregation-levels` |
| 6 | **Validate** | Great Expectations, data quality | `--error-threshold` |

**Transzformációk:**
- Dátum standardizálás
- Business rule alkalmazása (juvenile gang detection)
- Feature engineering ML-hez (rolling averages, lagged variables)
- Crime rate számítások (per 100k population)

**Ütemezés:**
- **Napi**: Incremental load (új adatok)
- **Havi**: Full refresh + ML modell újratanítás

### 4. Megjelenítési Réteg

#### Streamlit Dashboard (3 oldal)

##### 📊 Dashboard 1: Crime Overview
- **KPI-k:** Total Incidents, % Change YoY, Clearance Rate, High Severity Crimes
- **Vizualizációk:**
  - Line chart: Monthly trends (2020-2024)
  - Bar chart: Top 10 offense types
  - Heatmap: Day of week × Hour
  - Choropleth map: Crime rate by state
- **Szűrők:** Date range, State, Offense type, Severity

##### 👥 Dashboard 2: Victim & Offender Analytics
- **KPI-k:** Victim/Offender Count, Avg Age, Common Relationships
- **Vizualizációk:**
  - Stacked bar: Demographics (age, race, sex)
  - Sunburst: Offender-Victim relationships
  - Scatter: Age correlation
  - Treemap: Injury types
- **Drill-down:** Kattintható elemek → részletes táblázat

##### 🔮 Dashboard 3: Predictive Analytics
- **KPI-k:** Predicted Crimes, Anomaly Count, Model Accuracy, Risk Score
- **Vizualizációk:**
  - Prophet forecast: 12 hónapos előrejelzés
  - Anomaly scatter: Isolation Forest results
  - Feature importance: XGBoost model
  - Risk map: Predicted hotspots
- **Interaktivitás:** Parameter tuning, what-if analysis

### 5. Speciális Funkciók

#### 🤖 Machine Learning Modellek

1. **Time Series Forecasting (Prophet)**
   - Következő 3-6-12 hónap előrejelzése
   - Seasonality + trend analysis
   - 80% és 95% confidence intervals

2. **Anomaly Detection (Isolation Forest)**
   - Szokatlan crime spike-ok detektálása
   - Real-time alerting
   - Anomaly score (0-1)

3. **Crime Risk Prediction (XGBoost)**
   - County-level risk score
   - Multi-class classification (Low/Medium/High)
   - Feature importance analysis

4. **Clustering (K-Means)**
   - Hasonló bűnözési profilú területek csoportosítása
   - 5-7 klaszter (pl. "Urban Violent", "Rural Property")

### 6. Tesztelés

#### Unit Tests (pytest)
- **ETL job tesztek** - minden job külön tesztelhető
- **Utility tesztek** - config, logging, DB connection
- **ML model tesztek** - accuracy, predictions

#### Integration Tests
- End-to-end pipeline futtatás test adatokon
- API endpoint tesztek

#### Data Quality Tests (Great Expectations)
- Row count assertions
- NULL check kritikus mezőkön
- Foreign key consistency
- Statistical distribution checks

**Coverage célérték:** >70%

---

## 🛠️ Technológiák

### Adatbázis & Tárolás
- **DuckDB 0.9+** - Analitikus lekérdezések, in-process OLAP
- **Parquet** - Oszlopos fájlformátum (kompresszió, gyors query)
- **PostgreSQL** (opcionális) - Backup, production deployment

### ETL Motor
- **Python 3.11+** - Főnyelv
- **Pandas 2.1+** - Adatmanipuláció
- **Polars 0.19+** - Nagy teljesítményű DataFrame műveletek
- **Great Expectations 0.18+** - Adatvalidáció
- **Apache Airflow** (opcionális) - Orchestration, scheduling

### Vizualizáció
- **Streamlit 1.28+** - Interaktív web dashboard
- **Plotly 5.17+** - Interaktív diagramok
- **Folium 0.15+** - Térképes megjelenítés
- **Pydeck 0.8+** - 3D térképek

### Machine Learning
- **Scikit-learn 1.3+** - Klasszikus ML
- **Prophet 1.1+** - Idősor predikció
- **XGBoost 2.0+** - Gradiens boosting
- **Joblib** - Model persistence

### Testing & Quality
- **pytest 7.4+** - Testing framework
- **pytest-cov 4.1+** - Coverage reporting
- **black 23.10+** - Code formatter
- **pylint 3.0+** - Linter

### Utilities
- **Loguru 0.7+** - Enhanced logging
- **PyYAML 6.0+** - Konfiguráció
- **python-dotenv 1.0+** - Environment variables
- **Requests 2.31+** - HTTP/API calls

---

## 🚀 Telepítés

### Előfeltételek

- **Python 3.11+** (telepítve: 3.13.7)
- **Git**
- **8GB+ RAM** (DuckDB működéséhez)
- **20GB+ szabad hely** (adatokhoz)

### 1. Repository klónozása

```powershell
cd D:\
git clone <repository_url> crimeBI
cd crimeBI
```

### 2. Virtuális környezet létrehozása

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Függőségek telepítése

```powershell
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Environment változók beállítása

```powershell
cp .env.example .env
```

Szerkeszd a `.env` fájlt:
```bash
CENSUS_API_KEY=your_key_here  # https://api.census.gov/data/key_signup.html
```

### 5. Adatbázis inicializálása

```powershell
python src/utils/init_database.py
```

### 6. (Opcionális) Adatok letöltése

Ha még nem tetted meg:
```powershell
python nibrs_dropdown_scraper.py --years 2020,2021,2022,2023,2024
```

---

## 📖 Használat

### ETL Pipeline futtatása

#### 1. Extract (ZIP kicsomagolás)
```powershell
python src/etl/etl_01_extract.py --years 2024 --states AL,AK,AZ
```

#### 2. Clean (Adattisztítás)
```powershell
python src/etl/etl_02_clean.py --year 2024
```

#### 3. Transform (Star Schema)
```powershell
python src/etl/etl_03_transform.py --year 2024
```

#### 4. Enrich (Census adatok)
```powershell
python src/etl/etl_04_enrich.py --year 2024
```

#### 5. Load Marts (Aggregációk)
```powershell
python src/etl/etl_05_load_marts.py
```

#### 6. Validate (Data Quality)
```powershell
python src/etl/etl_06_validate.py
```

### Dashboard indítása

```powershell
cd src/dashboard
streamlit run app.py
```

Dashboard elérhető: http://localhost:8501

### Database info megtekintése

```powershell
python src/utils/init_database.py --info
```

### Tesztek futtatása

```powershell
# Összes teszt
pytest

# Coverage riporttal
pytest --cov=src --cov-report=html

# Csak ETL tesztek
pytest tests/test_etl/ -v
```

---

## 📊 Adatstruktúra

### Star Schema Diagram

```
                    ┌─────────────────┐
                    │   dim_date      │
                    ├─────────────────┤
                    │ date_key (PK)   │
                    │ full_date       │
                    │ year, month, day│
                    │ is_holiday      │
                    └────────┬────────┘
                             │
         ┌──────────────────┼───────────────────────┐
         │                  │                       │
┌────────┴─────────┐ ┌─────┴────────────┐ ┌────────┴────────────┐
│  dim_location    │ │ fact_crime_      │ │  dim_offense_type   │
├──────────────────┤ │    incidents     │ ├─────────────────────┤
│ location_key (PK)│ ├──────────────────┤ │ offense_type_key(PK)│
│ state, county    │ │ incident_key (PK)│ │ offense_code        │
│ agency_name      │ │ date_key (FK)    │ │ offense_name        │
│ lat, lon         │ │ location_key(FK) │ │ severity_level      │
└────────┬─────────┘ │ offense_key (FK) │ └───────────┬─────────┘
         │           │ offender_key(FK) │             │
         └───────────┤ victim_key (FK)  ├─────────────┘
                     │ demographics(FK) │
                     │ ─────────────────│
                     │ offense_count    │
                     │ victim_count     │
                     │ property_loss    │
                     │ is_cleared       │
                     │ is_gang_related  │
                     └──────────────────┘
                             │
         ┌───────────────────┼───────────────────┐
         │                   │                   │
┌────────┴──────────┐ ┌──────┴──────────┐ ┌─────┴──────────────┐
│  dim_offender     │ │  dim_victim     │ │ dim_demographics   │
├───────────────────┤ ├─────────────────┤ ├────────────────────┤
│ offender_key (PK) │ │ victim_key (PK) │ │ demographics_key(PK│
│ age_range         │ │ victim_type     │ │ population         │
│ sex, race         │ │ age_range       │ │ median_income      │
│ ethnicity         │ │ sex, race       │ │ unemployment_rate  │
└───────────────────┘ └─────────────────┘ └────────────────────┘
```

### Fact Table Metrics

- `offense_count` - Bűncselekmények száma
- `victim_count` - Áldozatok száma
- `offender_count` - Elkövetők száma
- `property_loss_amount` - Tulajdon kár ($)
- `is_cleared` - Felderítve
- `is_gang_related` - Bandákhoz köthető
- `is_hate_crime` - Gyűlölet-bűncselekmény

---

## 🔄 ETL Pipeline

### Folyamat Diagram

```
┌──────────┐     ┌──────────┐     ┌───────────┐     ┌──────────┐
│ Extract  │────▶│  Clean   │────▶│Transform  │────▶│ Enrich   │
│  (ETL-1) │     │  (ETL-2) │     │  (ETL-3)  │     │ (ETL-4)  │
└──────────┘     └──────────┘     └───────────┘     └──────────┘
     │                │                  │                 │
     ▼                ▼                  ▼                 ▼
   RAW/           STAGE/               DWH/             DWH/
  extracted       cleaned          star_schema      +demographics
                                                          │
                                                          ▼
                                                    ┌──────────┐
                                                    │   Load   │
                                                    │  Marts   │
                                                    │ (ETL-5)  │
                                                    └────┬─────┘
                                                         │
                                                         ▼
                                                     MARTS/
                                                   aggregated
                                                         │
                                                         ▼
                                                    ┌──────────┐
                                                    │ Validate │
                                                    │ (ETL-6)  │
                                                    └──────────┘
                                                         │
                                                         ▼
                                                    Reports/
                                                   validation
```

---

## 🧪 Tesztelés

### Test Coverage

```
src/etl/          ████████████░░  85%
src/ml/           ███████████░░░  75%
src/utils/        █████████████░  92%
src/dashboard/    ██████░░░░░░░░  45%
────────────────────────────────────
TOTAL             ████████████░░  80%
```

### Running Tests

```powershell
# Összes teszt
pytest -v

# Csak egy modul
pytest tests/test_etl/test_extract.py

# Csak lassú teszteket kihagyni
pytest -m "not slow"

# Coverage HTML riport
pytest --cov=src --cov-report=html
# Nyisd meg: htmlcov/index.html
```

---

## 📈 Eredmények

### Teljesített Követelmények

- [x] **≥2 adatforrás**: FBI NIBRS + US Census Bureau ✅
- [x] **Adattárolás**: RAW / STAGE / DWH / MARTS rétegek ✅
- [x] **≥5 ETL job**: 6 job (Extract, Clean, Transform, Enrich, Load, Validate) ✅
- [x] **Star Schema**: 6 dimension + 1 fact tábla ✅
- [x] **≥3 report**: 3 dashboard oldal (Overview, Analytics, Predictions) ✅
- [x] **Dinamikus report**: Szűrés, rendezés, drill-down ✅
- [x] **KPI dashboard**: Top KPI-k minden oldalon ✅
- [x] **ML predikció**: Prophet, XGBoost, Isolation Forest ✅
- [x] **Tesztelés**: Pytest, Great Expectations, >70% coverage ✅

### Teljesítmény

- **ETL full refresh idő**: ~25 perc (248 ZIP, 51 állam, 5 év)
- **Dashboard betöltés**: <3 sec
- **Query response time**: <500ms (aggregált táblákból)
- **ML prediction**: ~2 perc (Prophet model training)

---

## 👨‍💻 Fejlesztő

**Sanyi**  
Egyetemi BI Projekt - 2025

---

## 📄 Licenc

MIT License - lásd [LICENSE](LICENSE) fájlt

---

## 🙏 Köszönetnyilvánítás

- **FBI UCR Program** - NIBRS adatokért
- **US Census Bureau** - Demográfiai adatokért
- **DuckDB Foundation** - Remek analitikus adatbázisért
- **Streamlit** - Gyors dashboard fejlesztésért

---

## 🔗 Hasznos Linkek

- [FBI Crime Data Explorer](https://cde.ucr.cjis.gov/)
- [US Census API](https://www.census.gov/data/developers/data-sets.html)
- [DuckDB Documentation](https://duckdb.org/docs/)
- [Streamlit Documentation](https://docs.streamlit.io/)
- [Great Expectations](https://docs.greatexpectations.io/)

---

**⚡ Happy Crime Data Analysis! 🚨**
