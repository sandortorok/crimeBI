# CrimeBI Demo Guide — University Presentation

**Total runtime:** ~6–8 minutes  
**Dashboard URL:** http://localhost:8501  
**Start recorder:** `.\scripts\record_demo.ps1` (in a separate terminal)

---

## Before You Start

- [ ] Open browser to http://localhost:8501 and wait for it to fully load
- [ ] Set browser to fullscreen (`F11`)
- [ ] Run `.\scripts\record_demo.ps1` in a separate PowerShell window
- [ ] Alt+Tab to the browser when the countdown starts

---

## Scene 1 — Introduction (0:00–0:30)

**Page:** Home / main app landing

**What to do:**
1. Let the home page load fully — show the title "USA Crime Intelligence Platform"
2. Slowly scroll down to show any overview stats or cards
3. Pause for 3 seconds on the main header

**Talking point:**
> "This is the USA Crime Intelligence Platform — a Business Intelligence system built on FBI NIBRS crime data and US Census demographics, covering 51 states from 2020 to 2024."

---

## Scene 2 — Crime Overview (0:30–2:30)

**Page:** 1 — Crime Overview

**What to do:**
1. Click "Crime Overview" in the sidebar
2. Wait for charts to load completely
3. **Filter demo:** Change the year filter (e.g., select 2023) — wait for refresh
4. **State filter:** Select a few states (e.g., CA, TX, NY)
5. Hover over the trend line chart to show tooltips
6. Scroll down to the US map / heatmap — pause here for 5 seconds
7. Hover over a few states on the map

**Talking point:**
> "The Crime Overview page shows nationwide incident trends with interactive filters by year and state. The choropleth map highlights crime density across the US — darker regions indicate higher incident rates."

---

## Scene 3 — Victim & Offender Analytics (2:30–4:00)

**Page:** 2 — Victim & Offender Analytics

**What to do:**
1. Click "Victim & Offender Analytics" in the sidebar
2. Let all charts render
3. Show the age distribution chart — hover over bars
4. Show the offense type breakdown (pie or bar chart)
5. Scroll down to show offender demographics
6. Change a filter if available and let it refresh

**Talking point:**
> "The Victim and Offender Analytics page breaks down incidents by demographic attributes — age, sex, race — for both victims and offenders, helping identify patterns in crime profiles."

---

## Scene 4 — Predictive Analytics (4:00–5:30)

**Page:** 3 — Predictive Analytics

**What to do:**
1. Click "Predictive Analytics" in the sidebar
2. Wait for the Prophet forecast chart to render
3. Zoom into the forecast area (future dates) — show confidence intervals
4. Scroll down to the Anomaly Detection section
5. Point out flagged anomaly points on the chart
6. If there's a state/crime-type selector, change it and show a different forecast

**Talking point:**
> "The Predictive Analytics page uses Facebook's Prophet model for time-series forecasting of future crime rates, along with an Isolation Forest model for anomaly detection — flagging statistically unusual spikes in incidents."

---

## Scene 5 — Demographic Correlation (5:30–7:00)

**Page:** 4 — Demographic Correlation

**What to do:**
1. Click "Demographic Correlation" in the sidebar
2. Show the correlation heatmap (crime rate vs Census variables)
3. Highlight the strongest correlations (e.g., income vs crime, unemployment vs crime)
4. If there is a scatter plot, hover over data points
5. Scroll through any regression or significance metrics shown

**Talking point:**
> "The Demographic Correlation page integrates US Census Bureau ACS5 data — linking crime rates to socioeconomic indicators like median income, unemployment, and education level at the state level."

---

## Scene 6 — Closing Summary (7:00–8:00)

**What to do:**
1. Navigate back to the home/overview page
2. Let the summary metrics show (total incidents, states covered, years)
3. Slowly scroll through one final time
4. End on a chart or the map for a strong visual finish

**Talking point:**
> "In summary — this platform integrates over 13 million crime incidents across 51 states and 5 years, enriched with Census demographics, processed through a full ETL pipeline into a DuckDB data warehouse, and visualized with machine learning-powered analytics."

---

## Stopping the Recording

1. Alt+Tab back to the PowerShell recording window
2. Press **Q** and Enter to stop ffmpeg
3. Find your video in: `demo_output\crimeBI_demo_YYYY-MM-DD_HH-mm.mp4`

---

## Tips for a Polished Recording

- **Move the mouse slowly** — fast movements look unprofessional on video
- **Pause 2–3 seconds** on each chart after it loads before moving on
- **Use fullscreen browser** (`F11`) to hide the address bar
- **Close notifications** — turn on Do Not Disturb before recording
- **Disable taskbar auto-hide issues** — pin the taskbar or go borderless
