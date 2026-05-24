# Házi feladat specifikáció
## Üzleti Intelligencia
**Félév:** 2025/26/2 tavasz  
**Projekt neve:** USA CRIME INTELLIGENCE

---

**Török Sándor – (JU47BZ)**  
sandort99@gmail.com

---

## Bemutatás

Az USA bűnügyi statisztikáinak komplex elemzését végző BI rendszer, amely FBI UCR és Census Bureau adatokat integrálva valós idejű crime intelligence dashboard-ot biztosít. A cél a bűnözési trendek azonosítása, prediktív modellek készítése és területi összefüggések feltárása döntéshozók számára.

---

## Főbb funkciók

### Választott Adatforrások

**1. FBI NIBRS (National Incident-Based Reporting System)**
- URL: https://crime-data-explorer.app.cloud.gov/pages/downloads
- Formátum: CSV fájlok ZIP archívumokban
- Terjedelem: 2020-2024, 51 állam (AL, CA, FL, HI, NC, ND, NJ, OH, OK, OR, …)
- Adatok: Bűnügyi incidensek, áldozatok, elkövetők, helyszínek, offense típusok
- Frissítés: Éves

**2. US Census Bureau API**
- URL: https://api.census.gov/data
- Formátum: JSON API
- Adatok: Demográfiai mutatók (populáció, jövedelem, munkanélküliség, oktatás)
- Granularitás: Állam és county szint
- Frissítés: Éves (American Community Survey)

---

### Adattárolás Megvalósítása

Medallion Architecture - 4 réteg:

```
RAW Layer (Nyers adatok)
├── nibrs_downloads/        ZIP fájlok (~4.5 GB)
└── data_lake/RAW/          Kicsomagolt CSV/Parquet (~25 GB)

STAGE Layer (Tisztított)
└── data_lake/STAGE/        NULL-kezelés, deduplikáció (~20 GB)

DWH Layer (Star Schema)
└── data_lake/DWH/          DuckDB adatbázis (19 MB)
    ├── fact_crime_incidents     (1 fact tábla, 19,200 sor)
    └── dim_*                    (6 dimension tábla)

MARTS Layer (Aggregált)
└── data_lake/MARTS/        Előre számított mutatók (6 mart, 13,786 sor)
```

Technikai megvalósítás:
- Tárolás: Parquet formátum ZSTD tömörítéssel
- OLAP: DuckDB (in-process columnar database)
- Metaadatok: YAML konfiguráció + strukturált logolás

---

### Megvalósított ETL Job-ok (6 db)

**ETL-1: Extract**
- Cél: Nyers adatok beszerzése és kicsomagolása
- Transzformációk:
  - ZIP dekompresszió
  - CSV → Parquet konverzió
  - Schema detektálás
- Paraméterek: `--years`, `--states`
- Futási idő: ~15 perc (251 ZIP fájl)

**ETL-2: Clean**
- Cél: Adattisztítás és validáció
- Transzformációk:
  - NULL értékek kezelése (feltöltés vagy eltávolítás)
  - Duplikátumszűrés (incident_id alapján)
  - Dátum normalizálás (YYYY-MM-DD)
  - Kódok standardizálása
- Validációk: Schema check, mandatory mezők
- Futási idő: ~10 perc

**ETL-3: Transform**
- Cél: Star schema dimenzionális modell építése
- Transzformációk:
  - Fact tábla: fact_crime_incidents
    - Surrogate key generálás
    - Foreign key mapping
    - Aggregált számítások (offense_count, victim_count, property_loss)
  - Dimension táblák (6 db):
    - dim_date: Time dimension (2,191 sor)
    - dim_location: SCD Type 2 implementáció (14,821 sor)
    - dim_offense_type: Bűncselekmény kategorizálás (86 sor)
    - dim_victim: Áldozat demográfia
    - dim_offender: Elkövető demográfia
    - dim_demographics: Census adatok (340 sor)
- Futási idő: ~5 perc

**ETL-4: Enrich**
- Cél: Census API adatokkal való dúsítás
- Transzformációk:
  - Census API hívások (state/county szinten)
  - Demográfiai mutatók merge-ölése (population, income, unemployment)
  - Crime rate számítások (per 100,000 fő)
- Paraméterek: `--skip-census` (API kulcs nélküli futáshoz)
- Retry logic: Tenacity (3 próbálkozás exponential backoff-fal)
- Futási idő: ~20 perc API hívásokkal

**ETL-5: Load Marts**
- Cél: Előre aggregált data mart-ok generálása reportinghoz
- Transzformációk:
  - Napi/havi/éves aggregációk
  - YoY% változás számítások
  - Top N kategóriák (offense, location)
  - KPI-k (clearance rate, severity distribution)
- Generált mart-ok (6 db):
  - mart_daily_crimes
  - mart_monthly_crimes
  - mart_yearly_crimes
  - mart_crime_hotspots
  - mart_kpi_summary
  - mart_offense_trends
- Futási idő: ~3 perc

**ETL-6: Validate**
- Cél: Automatizált adatminőség ellenőrzés
- Ellenőrzések (27 teszt):
  - Row count minimumok (tábla szinten)
  - NULL értékek kritikus mezőkben
  - Foreign key integritás (fact → dimension)
  - Üzleti szabályok (pl. incident_date <= current_date)
  - Duplikált surrogate key-ek detektálása
- Eredmény: 93% pass rate (25/27 sikeres)
- Output: Validációs jelentés logba
- Futási idő: ~2 perc

**Ütemezés:**
- ETL motor: Pentaho CE Scheduler
- Futás: Napi automatikus, lineáris pipeline (ETL-1 → ETL-2 → ETL-3 → ETL-4 → ETL-5 → ETL-6)
- Függőségek: minden job a megelőző sikeres lefutását várja meg
- A dashboard ETL újrafuttatás után automatikusan friss adatokat jelenít meg (Streamlit cache TTL: 1 óra)

---

### Adatok Végső Helye

Elsődleges: DuckDB fájl (`data_lake/DWH/crime_dwh.duckdb`, 19 MB)
- Star schema: 1 fact + 6 dimension tábla
- Natív kompresszió
- SQL query interface

Másodlagos: Data marts (Parquet fájlok, ~2 MB)
- Dashboard gyorsítótár (cache)
- Offline elemzéshez exportálható

---

### Megjelenítési Réteg

Platform: Streamlit multi-page web alkalmazás  
URL: http://localhost:8501

**Report 1: Crime Overview**
- KPI kártyák:
  - Összes incidens száma
  - Clearance rate (%)
  - Magas súlyosságú esetek száma
  - Vagyoni kár összege ($M)
- Vizualizációk:
  - Havi trend (line chart, idősor)
  - Top 10 offense kategória (horizontal bar chart)
  - USA choropleth térkép (crime rate by state)
- Dinamikus funkciók:
  - Év tartomány slider (2020-2024)
  - Állam multiselect filter
  - Offense kategória filter
  - Drill-down táblák (expander)

**Report 2: Victim & Offender Analytics**
- Demográfiai breakdown:
  - Életkor eloszlás (stacked bar chart)
  - Nem szerinti megoszlás (pie chart)
  - Etnicitás breakdown (grouped bar chart)
- Severity analysis:
  - Bűncselekmény súlyosság (donut chart)
  - Offense típus eloszlás
- Dinamikus funkciók:
  - Victim/Offender váltás (tab layout)
  - Év/állam/offense szűrés
  - Real-time aggregációk

**Report 3: Predictive Analytics**
- ML alapú vizualizációk:
  - Prophet idősor előrejelzés (3-12 hónap előre, confidence interval)
  - LSTM előrejelzés eredménye (train/val/test split vizualizációja)
  - Anomália detektálás scatter plot (színkódolt pontok)
  - Kockázati heatmap (state-level XGBoost predikció)
- Interaktív paraméterek:
  - Forecast horizon választás (slider)
  - Anomaly threshold beállítás
  - Model performance metrikák (MAE, RMSE, MAPE)

**Report 4: Demographic Correlation**
- Demográfiai tényezők és bűnözés összefüggései:
  - Medián jövedelem vs. bűnügyi ráta scatter plot (állasonként)
  - Munkanélküliségi ráta vs. erőszakos bűncselekmények scatter plot
  - Iskolázottság vs. ingatlan bűncselekmények korreláció
  - Régiós összehasonlító oszlopdiagram (Northeast / South / Midwest / West)
- Dinamikus funkciók:
  - Bűncselekmény kategória és év szűrés
  - Rendezés minden táblázatban

Közös funkciók minden reportban:
- Real-time szűrés (Streamlit cache, TTL: 1 óra)
- CSV export lehetőség
- Responsive layout (wide mode)
- Sidebar központi filterekkel

---

### Speciális Funkciók

**Machine Learning Modellek (4 db)**

**1. Feltáró Adatelemzés (EDA)**
- Cél: Az adatok megismerése és a releváns összefüggések azonosítása
- Eszköz: pandas, matplotlib, seaborn
- Tartalom:
  - Változók eloszlásának vizsgálata (histogram, boxplot)
  - Korrelációs mátrix (offense típusok és demográfiai változók között)
  - Hiányzó értékek hőtérképe
  - Időbeli mintázatok azonosítása (szezonalitás, hétvégi hatás)
  - Feature extraction: trigonometrikus időkódolás (sin/cos transzformáció hónapra és hét napjára a ciklikus jelleg megőrzéséhez)

**2. Idősor Előrejelzés (Prophet)**
- Cél: Bűncselekmények számának predikciója
- Model: Meta Prophet (additive decomposition)
- Input: Havi aggregált idősor (2020-2024)
- Output: 3-12 hónap forecast
- Evaluation metrikák: MAE, RMSE, MAPE
- Használat: Dashboard Report 3 – trend előrejelzés

**3. LSTM Neurális Háló**
- Cél: Havi bűnözési trendek mély tanulás alapú előrejelzése
- Framework: Keras / TensorFlow
- Architektúra: 2 rétegű LSTM (64 + 32 unit), Dropout(0.2), Dense kimenet
- Bemeneti ablak: 60 napos sliding window
- Feature-ök: incidensszám, bűncselekmény kategória one-hot, trigonometrikus időkódolás (sin/cos hónap és hét)
- Skálázás: MinMaxScaler (0–1 tartományra minden feature-re)
- Adatfelosztás: 70% train / 15% validáció / 15% teszt
- Kimenet: következő 30 nap előrejelzése, MSE és MAE kiértékeléssel
- Használat: Dashboard Report 3 – LSTM forecast

**4. Anomália Detektálás (Isolation Forest)**
- Cél: Szokatlan bűnügyi incidensek azonosítása
- Model: scikit-learn IsolationForest (unsupervised)
- Features (11 db):
  - Bűnügyi: offense_count, victim_count, property_loss
  - Demográfiai: population, median_income, unemployment_rate
  - Egyéb: population_density, poverty_rate, education_rate, age_median
- Skálázás: StandardScaler
- Output: Anomaly score (0-1) + binary flag
- Használat: Dashboard Report 3 – outlier detection

**5. Kockázati Predikció (XGBoost)**
- Cél: County-szintű bűnügyi kockázat előrejelzése
- Model: XGBoost multi-class classifier
- Target: Risk level kategóriák (Low/Medium/High)
- Features: Demográfia + historikus crime rate
- Output: Risk kategória + confidence probability
- Használat: Dashboard Report 3 – heatmap

---

### Készülő Tesztek

Unit tesztek (pytest framework):
- `test_config_loader.py`: YAML konfiguráció betöltés, singleton pattern
- `test_db_connector.py`: DuckDB kapcsolat kezelés, query végrehajtás
- `test_etl_transform.py`: Star schema validáció, FK kapcsolatok
- `test_forecasting.py`: Prophet modell training, output struktúra

Integrációs teszt:
- ETL-6 Validate job (27 adatminőség ellenőrzés)

Test coverage: (cél: 70%+)

Tervezett:
- ETL job end-to-end tesztek
- Dashboard UI tesztek (Selenium)
- CI/CD pipeline (GitHub Actions)

---

### Egyéb Funkciók

- Strukturált logging: Loguru (INFO/ERROR szintek, fájl + console output)
- Központi konfiguráció: YAML alapú settings (paths, batch size, compression)
- Error handling: Retry logic API hívásoknál (Tenacity decorator)
- CLI eszközök:
  - Interaktív adatbázis böngésző (`browse_db.py`)
  - Batch scriptek Windows-hoz (`.bat` fájlok)
- Adatbiztonság:
  - Census API kulcs a .env fájlban
  - Git ignore nagy fájlokra (>100MB)

---

## Technológiák

### Adatbázisok és Speciális Adattárolási Megoldások

**DuckDB 1.4.1**
- Cél: OLAP adatbázis motor
- Előnyök: In-process, columnar storage, gyors aggregációk (vectorized execution)
- Használat: Star schema tárolás, SQL query engine dashboardhoz

**Apache Parquet**
- Cél: Columnar file format (RAW/STAGE/MARTS rétegekhez)
- Tömörítés: ZSTD codec
- Előnyök: Schema evolution, predicate pushdown, efficient I/O

**File System (Medallion Architecture)**
- Cél: Data lake rétegek fizikai tárolása
- Struktúra: Hierarchikus mappák (RAW/STAGE/DWH/MARTS)

---

### ETL Motor

**Python 3.13**
- Cél: Elsődleges ETL fejlesztési nyelv
- Könyvtárak:
  - Pandas 2.3.3: DataFrame manipuláció, CSV/Parquet I/O
  - DuckDB Python API: Natív Python binding SQL végrehajtáshoz
  - Requests 2.32.5: Census API HTTP hívások
  - Tenacity 9.1.2: Retry logic exponential backoff-fal

Egyedi ETL Scriptek:
- Lokáció: `src/etl/etl_01_extract.py` – `src/etl/etl_06_validate.py`
- Design pattern: OOP (ETL job osztályok)
- Logging: Minden lépés naplózva (Loguru)
- Paraméterezés: CLI argumentumok (argparse)

**Pentaho CE Scheduler**
- Cél: ETL job-ok automatikus, ütemezett futtatása
- Konfiguráció: Napi futás, lineáris ETL chain (ETL-1 → ETL-6)

---

### Reporting Motor

**Streamlit 1.51.0**
- Cél: Web dashboard framework
- Architektúra: Multi-page app (4 fő oldal + közös sidebar)
- Deployment: Lokális fejlesztői szerver (port 8501)
- Cache: Streamlit @st.cache_data decorator (1 óra TTL)

---

### Egyedi Adatvizualizáció

**Plotly 6.4.0**
- Cél: Interaktív grafikonok HTML/JavaScript alapon
- Típusok: Line, bar, pie, choropleth (USA térkép), scatter
- Funkciók: Hover tooltips, zoom, pan, dynamikus frissítés

**Matplotlib 3.10.7**
- Cél: Statikus plot-ok (Prophet forecast matplotlib backend)

---

### Machine Learning

**Prophet 1.2.1 (Meta)**
- Cél: Idősor előrejelzés trend + seasonality decomposition-nel
- Model type: Additive regression
- Használat: Havi bűncselekmény count predikció

**Keras / TensorFlow**
- Cél: LSTM neurális háló havi trend előrejelzésre
- Architektúra: 2 rétegű LSTM + Dropout + Dense
- Használat: Mély tanulás alapú idősor modellezés

**scikit-learn 1.7.2**
- Cél: Anomália detektálás + skálázás
- Algoritmusok: Isolation Forest, StandardScaler, MinMaxScaler
- Használat: Outlier detection, feature normalizálás

**XGBoost 3.1.1**
- Cél: Kockázati osztályozás
- Algoritmus: Gradient boosting decision tree
- Használat: Multi-class prediction (Low/Medium/High risk)

**joblib 1.5.2**
- Cél: ML modell perzisztencia (`.pkl` fájl formátum)

---

### Egyéb Technológiák

**PyYAML 6.0.3** – Központi konfiguráció fájl olvasás (`config/config.yaml`)

**python-dotenv 1.2.1** – Környezeti változók kezelés (Census API kulcs)

**Loguru 0.7.3** – Strukturált logging (INFO/ERROR szintek, file rotation)

**pytest 8.3+** – Unit test framework, pytest-cov (coverage report HTML)

**Git + GitHub**
- Repository: https://github.com/sandortorok/crimeBI
- .gitignore: Kizárja data_lake/, venv/, *.duckdb (~30 GB adatok)

**Egyedi Scraper Script**
- Fájl: `scripts/nibrs_dropdown_scraper.py`
- Technológia: Requests library (HTTP automatizálás)
- Cél: FBI Crime Data Explorer automatikus ZIP letöltés
