# 📊 Dashboard Használati Útmutató

## 🚀 Dashboard Indítása

### Windows:
```batch
# Egyszerű indítás
run_dashboard.bat

# Vagy manuálisan:
cd D:\crimeBI\src\dashboard
streamlit run app.py
```

### Alternatív módszer:
```powershell
cd D:\crimeBI
python -m streamlit run src/dashboard/app.py
```

A dashboard automatikusan megnyílik a böngészőben: **http://localhost:8501**

---

## 📋 Dashboard Oldalak

### 🏠 Főoldal (Home)
- **URL:** http://localhost:8501
- **Funkciók:**
  - Gyors statisztikák (Total Incidents, States, Years, Offense Categories)
  - Projekt információk
  - Navigáció a többi oldalra

### 📊 1. Crime Overview
- **URL:** http://localhost:8501/Crime_Overview
- **Tartalom:**
  - **KPI-k:** Total Incidents, Clearance Rate, High Severity Crimes, Property Loss
  - **Vizualizációk:**
    - Monthly crime trends (line chart)
    - Top 10 offense categories (horizontal bar chart)
    - Crime rate by state (choropleth map)
  - **Szűrők:** Year range, States, Offense categories

### 👥 2. Victim & Offender Analytics
- **URL:** http://localhost:8501/Victim_Offender_Analytics
- **Tartalom:**
  - **KPI-k:** Total Victims, Incidents with Victims/Offenders
  - **Vizualizációk:**
    - Demographics by Age/Race/Sex (stacked bars)
    - Crime severity distribution (pie chart)
  - **Tab-ok:** Victims, Offenders
  - **Drill-down:** Táblázatos nézet

### 🔮 3. Predictive Analytics
- **URL:** http://localhost:8501/Predictive_Analytics
- **Tartalom:**
  - **KPI-k:** Next Month Prediction, Anomalies Detected, High Risk States
  - **Vizualizációk:**
    - 12-month crime forecast (Prophet)
    - Anomaly detection scatter plot
    - Risk score heatmap by state
  - **Beállítások:** State selection, Forecast periods

---

## 🎛️ Szűrők és Interaktivitás

### Globális Szűrők (Sidebar)
Minden oldalon elérhető:
- **Year Range:** 2020-2024 közötti időszak kiválasztása (slider)
- **States:** Egy vagy több állam kiválasztása (multiselect)
- **Offense Categories:** Bűncselekmény típusok szűrése (multiselect)

### Interaktív Elemek
- **Charts:** Hover = részletek, Click = zoom
- **Maps:** Hover = állam statisztikák, Zoom/Pan
- **Tables:** Rendezés, szűrés (expander-ekben)
- **Tabs:** Váltás Victims/Offenders között

---

## 📊 Adatforrások

### Használt Táblák
- `fact_crime_incidents` - 19,200 rekord
- `dim_date` - 2,192 nap
- `dim_location` - 14,821 helyszín
- `dim_offense_type` - 86 típus
- `mart_daily_crimes` - 12,015 rekord
- `mart_monthly_crimes` - 1,382 rekord
- `mart_yearly_crimes` - 192 rekord
- `mart_crime_hotspots` - Top 100
- `mart_kpi_summary` - 49 KPI

### Frissítés
Az adatok az ETL pipeline futtatása után frissülnek:
```bash
# Teljes pipeline újrafuttatása
python src/etl/etl_01_extract.py --years 2024
python src/etl/etl_02_clean.py --year 2024
python src/etl/etl_03_transform.py --year 2024
python src/etl/etl_04_enrich.py --years 2024
python src/etl/etl_05_load_marts.py
python src/etl/etl_06_validate.py
```

---

## ⚙️ Beállítások

### Cache TTL
- **Default:** 3600 sec (1 óra)
- **Config:** `config/config.yaml` → `dashboard.cache.ttl_seconds`

### Téma
- **Default:** Wide layout, Dark theme
- **Módosítás:** `src/dashboard/app.py` → `st.set_page_config()`

### Port Változtatás
```bash
streamlit run app.py --server.port 8502
```

---

## 🐛 Hibaelhárítás

### "No data available"
- **Ok:** ETL pipeline még nem futott
- **Megoldás:** Futtasd az ETL-eket (lásd fent)

### "Database connection error"
- **Ok:** DuckDB fájl hiányzik vagy sérült
- **Megoldás:**
  ```bash
  python src/utils/init_database.py
  ```

### Port már használatban
- **Ok:** Másik Streamlit már fut
- **Megoldás:**
  ```bash
  # Állítsd le a futó instance-t vagy használj másik portot
  streamlit run app.py --server.port 8502
  ```

### "Module not found"
- **Ok:** Hiányzó csomagok
- **Megoldás:**
  ```bash
  pip install -r requirements.txt
  ```

---

## 📈 Teljesítmény

### Betöltési Idők
- **Főoldal:** ~1 sec
- **Crime Overview:** ~2 sec (térképpel)
- **Victim & Offender:** ~1.5 sec
- **Predictive Analytics:** ~2 sec

### Optimalizálás
- **Cache:** `@st.cache_data` használata lekérdezéseknél
- **Lazy Loading:** Csak a látható adatok betöltése
- **Parquet:** Gyors olvasás az aggregált marts-okból

---

## 🔗 Hasznos Linkek

- **Streamlit Docs:** https://docs.streamlit.io/
- **Plotly Docs:** https://plotly.com/python/
- **DuckDB Docs:** https://duckdb.org/docs/
- **Projekt README:** [README.md](README.md)

---

## 📞 Támogatás

**Hiba jelentés:** GitHub Issues
**Dokumentáció:** [README.md](README.md), [PROJEKT_ÁLLAPOT.md](PROJEKT_ÁLLAPOT.md)

---

**🎉 Élvezd a dashboard-ot!** 📊
