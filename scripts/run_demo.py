#!/usr/bin/env python3
"""
CrimeBI — 5-minute automated demo recorder.
Drives Chrome through every dashboard page and interaction while ffmpeg records.
Usage: python scripts/run_demo.py
"""

import subprocess, time, os, sys, shutil
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import (
    NoSuchElementException, TimeoutException, ElementNotInteractableException,
    StaleElementReferenceException,
)

# ── Config ────────────────────────────────────────────────────────────────────
FFMPEG     = (
    r"C:\Users\mpete\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe"
)
FFMPEG = FFMPEG if os.path.exists(FFMPEG) else (shutil.which("ffmpeg") or FFMPEG)
BASE_URL   = "http://localhost:8501"
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "demo_output")
TIMESTAMP  = datetime.now().strftime("%Y-%m-%d_%H-%M")
OUTPUT     = os.path.join(OUTPUT_DIR, f"crimeBI_demo_{TIMESTAMP}.mp4")

# Page URLs (Streamlit routing)
PAGES = {
    "home":        BASE_URL,
    "overview":    BASE_URL + "/Crime_Overview",
    "victim":      BASE_URL + "/Victim_Offender_Analytics",
    "predictive":  BASE_URL + "/Predictive_Analytics",
    "demographic": BASE_URL + "/Demographic_Correlation",
}

# ── Helpers ───────────────────────────────────────────────────────────────────

def log(msg):
    print(f"[DEMO] {msg}", flush=True)


def wait_ready(driver, extra=2.5):
    """Wait for page JS + Streamlit render cycle."""
    try:
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
    except TimeoutException:
        pass
    time.sleep(extra)


def slow_scroll(driver, distance=None, steps=8, pause=0.6):
    """Scroll down the page slowly, then back to top."""
    start = driver.execute_script("return window.pageYOffset || document.documentElement.scrollTop || 0")
    height = distance or driver.execute_script("return document.body.scrollHeight")
    step   = height // steps
    for i in range(1, steps + 1):
        driver.execute_script(f"window.scrollTo({{top: {start + step * i}, behavior: 'smooth'}})")
        time.sleep(pause)
    time.sleep(0.8)


def hover_charts(driver, count=3, pause=2.0):
    """Hover over the first N Plotly charts, moving across each one."""
    charts = driver.find_elements(By.CSS_SELECTOR, ".js-plotly-plot")
    for chart in charts[:count]:
        try:
            ac = ActionChains(driver)
            ac.move_to_element(chart).perform()
            time.sleep(pause)
            # Sweep across the chart
            ac.move_by_offset(60, 0).perform();  time.sleep(0.6)
            ac.move_by_offset(60, 0).perform();  time.sleep(0.6)
            ac.move_by_offset(-80, 20).perform(); time.sleep(0.5)
        except Exception:
            pass


def hover_chart(driver, index, pause=1.8):
    """Hover over one Plotly chart by index."""
    charts = driver.find_elements(By.CSS_SELECTOR, ".js-plotly-plot")
    if index >= len(charts):
        return
    try:
        chart = charts[index]
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", chart)
        time.sleep(0.8)
        ac = ActionChains(driver)
        ac.move_to_element(chart).perform()
        time.sleep(pause)
        ac.move_by_offset(70, 0).perform()
        time.sleep(0.5)
        ac.move_by_offset(-90, 25).perform()
        time.sleep(0.5)
    except Exception:
        pass


def click_sidebar_link(driver, partial_text):
    """Click a sidebar nav link by text fragment."""
    for xpath in [
        f"//a[contains(normalize-space(.), '{partial_text}')]",
        f"//span[contains(normalize-space(.), '{partial_text}')]/ancestor::a",
        f"//li[contains(., '{partial_text}')]//a",
    ]:
        try:
            el = WebDriverWait(driver, 6).until(
                EC.element_to_be_clickable((By.XPATH, xpath))
            )
            driver.execute_script("arguments[0].scrollIntoView(true);", el)
            time.sleep(0.3)
            el.click()
            return True
        except (TimeoutException, NoSuchElementException):
            continue
    log(f"  Sidebar link not found: {partial_text}")
    return False


def goto(driver, url, wait=4.0):
    """Navigate to URL and wait for Streamlit to render."""
    driver.get(url)
    wait_ready(driver, extra=wait)


def interact_multiselect(driver, index=0, pick_count=2):
    """Open the Nth multiselect in the sidebar and pick a few options."""
    try:
        selects = driver.find_elements(
            By.CSS_SELECTOR, "[data-baseweb='select']"
        )
        if not selects or index >= len(selects):
            return
        sel = selects[index]
        driver.execute_script("arguments[0].scrollIntoView(true);", sel)
        time.sleep(0.4)
        sel.click()
        time.sleep(1.2)
        opts = driver.find_elements(By.CSS_SELECTOR, "[role='option']")
        for opt in opts[:pick_count]:
            try:
                opt.click()
                time.sleep(0.5)
            except Exception:
                pass
        # Close dropdown by pressing Escape
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        time.sleep(2.5)   # wait for Streamlit re-render
    except Exception as e:
        log(f"  multiselect error: {e}")


def interact_slider(driver, direction="right", steps=3):
    """Nudge a Streamlit slider."""
    try:
        sliders = driver.find_elements(
            By.CSS_SELECTOR, "[data-testid='stSlider'] input[type='range']"
        )
        if not sliders:
            return
        s = sliders[0]
        driver.execute_script("arguments[0].scrollIntoView(true);", s)
        time.sleep(0.5)
        key = Keys.RIGHT if direction == "right" else Keys.LEFT
        for _ in range(steps):
            s.send_keys(key)
            time.sleep(0.4)
        time.sleep(2.0)
    except Exception:
        pass


def click_tab(driver, label):
    """Click a Streamlit tab by label text."""
    try:
        tab = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable(
                (By.XPATH, f"//button[normalize-space(.)='{label}']")
            )
        )
        tab.click()
        time.sleep(2.5)
    except Exception:
        pass


def expand_expander(driver, index=0):
    """Expand the Nth collapsed expander."""
    try:
        expanders = driver.find_elements(
            By.CSS_SELECTOR, "[data-testid='stExpander'] summary"
        )
        if index < len(expanders):
            driver.execute_script("arguments[0].scrollIntoView(true);", expanders[index])
            time.sleep(0.5)
            expanders[index].click()
            time.sleep(2.0)
    except Exception:
        pass


def change_selectbox(driver, index=0, option_index=3):
    """Change the Nth selectbox to a specific option."""
    try:
        boxes = driver.find_elements(By.CSS_SELECTOR, "[data-baseweb='select']")
        if index >= len(boxes):
            return
        boxes[index].click()
        time.sleep(1.2)
        opts = driver.find_elements(By.CSS_SELECTOR, "[role='option']")
        if option_index < len(opts):
            opts[option_index].click()
            time.sleep(2.5)
        else:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    except Exception:
        pass


def change_selectbox_by_text(driver, text, index=0):
    """Change the Nth selectbox to the first option containing text."""
    try:
        boxes = driver.find_elements(By.CSS_SELECTOR, "[data-baseweb='select']")
        if index >= len(boxes):
            return False
        boxes[index].click()
        time.sleep(1.2)
        opts = driver.find_elements(By.CSS_SELECTOR, "[role='option']")
        for opt in opts:
            if text.lower() in opt.text.lower():
                opt.click()
                time.sleep(3.0)
                return True
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    except Exception:
        pass
    return False


def scroll_to_text(driver, text, pause=1.5):
    """Scroll the first visible element containing text into view."""
    try:
        el = driver.find_element(By.XPATH, f"//*[contains(normalize-space(.), '{text}')]")
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", el)
        time.sleep(pause)
        return True
    except Exception:
        return False


def scroll_to_chart(driver, index, pause=1.5):
    """Scroll a Plotly chart by index into the center of the viewport."""
    try:
        charts = driver.find_elements(By.CSS_SELECTOR, ".js-plotly-plot")
        if index < len(charts):
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", charts[index])
            time.sleep(pause)
            return True
    except Exception:
        pass
    return False


# ── Scenes ────────────────────────────────────────────────────────────────────

def scene_home(driver):
    """20 s — landing page, KPIs, nav cards."""
    log("Scene 1: Home")
    goto(driver, PAGES["home"], wait=4)
    time.sleep(3)
    slow_scroll(driver, steps=4, pause=0.8)
    time.sleep(2)


def scene_crime_overview(driver):
    """75 s — filters, trend chart, offense bars, map, table."""
    log("Scene 2: Crime Overview")
    goto(driver, PAGES["overview"], wait=5)

    # Let everything render
    time.sleep(3)
    hover_charts(driver, count=2, pause=2.0)

    # Interact: pick a few states from the States multiselect (index 1 in sidebar)
    log("  Applying state filter...")
    interact_multiselect(driver, index=1, pick_count=3)

    # Hover the updated charts
    hover_charts(driver, count=3, pause=1.8)

    # Scroll to the map
    slow_scroll(driver, steps=7, pause=0.9)

    # Expand the state crime rates table
    log("  Opening state rates table...")
    expand_expander(driver, index=0)
    time.sleep(2)

    slow_scroll(driver, distance=400, steps=4, pause=0.7)
    time.sleep(2)

    # Reset filters: clear the state selection
    try:
        clears = driver.find_elements(By.CSS_SELECTOR, "[aria-label='Clear all']")
        if clears:
            clears[0].click()
            time.sleep(2)
    except Exception:
        pass

    time.sleep(2)


def scene_victim_offender(driver):
    """60 s — Victims tab, Offenders tab, severity chart, expanders."""
    log("Scene 3: Victim & Offender Analytics")
    goto(driver, PAGES["victim"], wait=5)
    time.sleep(3)

    # Victims tab (default) — browse charts
    hover_charts(driver, count=3, pause=1.8)
    slow_scroll(driver, steps=5, pause=0.8)
    time.sleep(1)

    # Switch to Offenders tab
    log("  Switching to Offenders tab...")
    click_tab(driver, "Offenders")
    hover_charts(driver, count=3, pause=1.8)
    slow_scroll(driver, steps=4, pause=0.8)
    time.sleep(1)

    # Scroll to severity pie
    slow_scroll(driver, steps=3, pause=0.7)
    hover_charts(driver, count=1, pause=2.0)

    # Expand raw data tables
    expand_expander(driver, index=0)
    time.sleep(1.5)
    expand_expander(driver, index=1)
    time.sleep(1.5)

    time.sleep(2)


def scene_predictive(driver):
    """75 s — forecast, change state, anomaly scatter, crime rate map."""
    log("Scene 4: Predictive Analytics")
    goto(driver, PAGES["predictive"], wait=7)
    time.sleep(3)

    # Forecast chart — hover over historical + forecast regions
    hover_charts(driver, count=1, pause=2.5)

    # Change forecast state in sidebar
    log("  Selecting a state for forecast...")
    change_selectbox(driver, index=0, option_index=4)   # e.g. 5th state alphabetically
    time.sleep(4)
    hover_charts(driver, count=1, pause=2.0)

    # Change forecast horizon slider
    log("  Adjusting forecast horizon...")
    interact_slider(driver, direction="right", steps=4)

    # Scroll to anomaly section
    slow_scroll(driver, steps=5, pause=0.9)

    # Hover anomaly scatter
    hover_charts(driver, count=1, pause=2.2)

    # Expand top anomalies table
    expand_expander(driver, index=0)
    time.sleep(2)

    # Scroll to crime rate map
    slow_scroll(driver, steps=5, pause=0.9)
    hover_charts(driver, count=1, pause=2.5)

    # Scroll to model status section
    slow_scroll(driver, steps=3, pause=0.7)
    time.sleep(2)


def scene_demographic(driver):
    """Demographic correlation: national graphs plus visual state drill-down."""
    log("Scene 5: Demographic Correlation")
    goto(driver, PAGES["demographic"], wait=5)
    time.sleep(3)

    # KPIs: highest crime-rate state, income/crime correlation, high-severity share,
    # and average clearance rate.
    time.sleep(2)

    # National comparison: Census indicators vs crime metrics.
    hover_charts(driver, count=4, pause=1.8)
    slow_scroll(driver, steps=5, pause=0.9)

    # Drill-down: pick a state and show the state-specific graphs.
    log("  Selecting state drill-down...")
    if not change_selectbox_by_text(driver, "Arkansas", index=0):
        change_selectbox(driver, index=0, option_index=2)
    time.sleep(3)

    # New drill-down visualizations: top offense categories, property-loss
    # drivers, severity mix labels, and clearance-vs-volume scatter.
    # The first four charts on this page are the national correlation charts;
    # the selected-state drill-down starts at chart index 4.
    for chart_index in (4, 5, 6, 7):
        scroll_to_chart(driver, chart_index, pause=1.5)
        hover_chart(driver, chart_index, pause=1.5)

    # Keep tables as secondary proof/details.
    expand_expander(driver, index=0)
    time.sleep(1.5)
    expand_expander(driver, index=1)
    slow_scroll(driver, distance=450, steps=4, pause=0.6)
    time.sleep(2)

def scene_closing(driver):
    """20 s — back to home for a clean finish."""
    log("Scene 6: Closing")
    goto(driver, PAGES["home"], wait=4)
    time.sleep(3)
    slow_scroll(driver, steps=3, pause=0.9)
    time.sleep(3)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. Start ffmpeg
    log("Starting screen recording...")
    ffmpeg_proc = subprocess.Popen(
        [
            FFMPEG,
            "-f", "gdigrab", "-framerate", "30",
            "-video_size", "1920x1080", "-i", "desktop",
            "-c:v", "libx264", "-preset", "slow", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-y", OUTPUT,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    log(f"Recording to: {OUTPUT}")
    time.sleep(2)

    # 2. Launch Chrome
    log("Launching Chrome...")
    opts = Options()
    opts.add_argument("--start-maximized")
    opts.add_argument("--disable-infobars")
    opts.add_argument("--disable-notifications")
    opts.add_argument("--force-device-scale-factor=1")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)

    driver = webdriver.Chrome(options=opts)
    driver.maximize_window()
    time.sleep(1)

    try:
        scene_home(driver)
        scene_crime_overview(driver)
        scene_victim_offender(driver)
        scene_predictive(driver)
        scene_demographic(driver)
        scene_closing(driver)
        log("All scenes complete.")
        time.sleep(2)
    finally:
        # 3. Stop recording
        log("Stopping recording...")
        try:
            ffmpeg_proc.stdin.write(b"q\n")
            ffmpeg_proc.stdin.flush()
            ffmpeg_proc.wait(timeout=15)
        except Exception:
            ffmpeg_proc.terminate()
        driver.quit()

    log(f"Done: {os.path.abspath(OUTPUT)}")


if __name__ == "__main__":
    main()
