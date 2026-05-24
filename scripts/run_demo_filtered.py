#!/usr/bin/env python3
"""
Filtered CrimeBI automated demo recorder.

This is the current demo maker for the Streamlit dashboard. It records the
screen, demonstrates the shared report filters, and deliberately leaves the
Year range slider unchanged because the active dataset is 2024-only.

Usage:
    python scripts/run_demo_filtered.py
    python scripts/run_demo_filtered.py --no-edit
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "demo_output"
BASE_URL = "http://localhost:8501"

FFMPEG_DEFAULT = (
    r"C:\Users\mpete\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe"
)
FFMPEG = FFMPEG_DEFAULT if Path(FFMPEG_DEFAULT).exists() else (shutil.which("ffmpeg") or FFMPEG_DEFAULT)

PAGES = {
    "home": BASE_URL,
    "overview": f"{BASE_URL}/Crime_Overview",
    "victim": f"{BASE_URL}/Victim_Offender_Analytics",
    "predictive": f"{BASE_URL}/Predictive_Analytics",
    "demographic": f"{BASE_URL}/Demographic_Correlation",
}

FILTER_STATES = ["CA", "TX"]


def log(message):
    print(f"[FILTERED DEMO] {message}", flush=True)


def wait_ready(driver, extra=2.5):
    try:
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
    except TimeoutException:
        pass
    time.sleep(extra)


def goto(driver, url, wait=3.5):
    driver.get(url)
    wait_ready(driver, extra=wait)


def scroll_to_top(driver, pause=0.8):
    driver.execute_script("window.scrollTo({top: 0, behavior: 'smooth'});")
    time.sleep(pause)


def slow_scroll(driver, steps=5, pause=0.65, distance=None):
    start = driver.execute_script("return window.pageYOffset || document.documentElement.scrollTop || 0")
    if distance is None:
        distance = driver.execute_script("return Math.max(document.body.scrollHeight - window.innerHeight, 500)")
    step = max(int(distance / max(steps, 1)), 120)
    for i in range(1, steps + 1):
        driver.execute_script(f"window.scrollTo({{top: {start + step * i}, behavior: 'smooth'}});")
        time.sleep(pause)


def chart_count(driver):
    return len(driver.find_elements(By.CSS_SELECTOR, ".js-plotly-plot"))


def hover_chart(driver, index, pause=1.4):
    charts = driver.find_elements(By.CSS_SELECTOR, ".js-plotly-plot")
    if index >= len(charts):
        return
    try:
        chart = charts[index]
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", chart)
        time.sleep(0.7)
        actions = ActionChains(driver)
        actions.move_to_element(chart).perform()
        time.sleep(pause)
        actions.move_by_offset(70, 0).perform()
        time.sleep(0.4)
        actions.move_by_offset(-100, 25).perform()
        time.sleep(0.4)
    except Exception:
        pass


def hover_visible_charts(driver, limit=3):
    for index in range(min(limit, chart_count(driver))):
        hover_chart(driver, index)


def selectbox_candidates(driver, label):
    xpath = (
        f"//*[self::label or self::p or self::div or self::span]"
        f"[normalize-space()='{label}']/following::*[@data-baseweb='select'][1]"
    )
    return driver.find_elements(By.XPATH, xpath)


def open_select_by_label(driver, label):
    boxes = selectbox_candidates(driver, label)
    if not boxes:
        return False
    box = boxes[0]
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", box)
    time.sleep(0.5)
    box.click()
    time.sleep(1.0)
    return True


def choose_open_option(driver, option_text):
    options = driver.find_elements(By.CSS_SELECTOR, "[role='option']")
    for option in options:
        text = option.text.strip()
        if text == option_text or option_text.lower() in text.lower():
            option.click()
            time.sleep(1.7)
            return True
    return False


def apply_multiselect_filter(driver, label, values):
    for value in values:
        if not open_select_by_label(driver, label):
            log(f"Could not find filter: {label}")
            return
        if not choose_open_option(driver, value):
            log(f"Could not select {value} in {label}")
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        time.sleep(0.5)
    time.sleep(3.0)


def change_select_by_label(driver, label, option_text):
    if not open_select_by_label(driver, label):
        log(f"Could not find selectbox: {label}")
        return False
    ok = choose_open_option(driver, option_text)
    if not ok:
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    time.sleep(3.0)
    return ok


def click_tab(driver, label):
    try:
        tab = WebDriverWait(driver, 8).until(
            EC.element_to_be_clickable((By.XPATH, f"//button[contains(normalize-space(.), '{label}')]"))
        )
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", tab)
        time.sleep(0.4)
        tab.click()
        time.sleep(2.5)
    except Exception:
        log(f"Could not switch tab: {label}")


def demonstrate_report_filters(driver):
    """Use state filters, but intentionally do not touch the Year range slider."""
    log("Applying multiple-state filter without changing year range")
    apply_multiselect_filter(driver, "States", FILTER_STATES)


def scene_home(driver):
    log("Scene 1: Home")
    goto(driver, PAGES["home"], wait=3.5)
    time.sleep(2)
    slow_scroll(driver, steps=3, pause=0.7, distance=500)
    time.sleep(1)


def scene_overview(driver):
    log("Scene 2: Crime Overview normal view, then filtered view")
    goto(driver, PAGES["overview"], wait=4.5)

    # First show the normal, unfiltered report so the viewer sees the baseline.
    log("  Showing normal unfiltered overview")
    hover_visible_charts(driver, limit=2)
    slow_scroll(driver, steps=4, pause=0.75)
    hover_visible_charts(driver, limit=4)
    time.sleep(1.2)

    # Then go back to the filters and select multiple states. The year slider is
    # deliberately untouched because the active data is 2024-only.
    scroll_to_top(driver, pause=1.0)
    demonstrate_report_filters(driver)
    hover_visible_charts(driver, limit=2)
    slow_scroll(driver, steps=5, pause=0.75)
    hover_visible_charts(driver, limit=4)
    time.sleep(1.5)


def scene_victim_offender(driver):
    log("Scene 3: Victim & Offender demographics")
    goto(driver, PAGES["victim"], wait=4.5)
    time.sleep(2)
    hover_visible_charts(driver, limit=4)
    slow_scroll(driver, steps=4, pause=0.75)
    click_tab(driver, "Offenders")
    hover_visible_charts(driver, limit=4)
    slow_scroll(driver, steps=5, pause=0.75)
    time.sleep(1.5)


def scene_predictive(driver):
    log("Scene 4: Predictive Analytics")
    goto(driver, PAGES["predictive"], wait=5.5)
    time.sleep(2)
    change_select_by_label(driver, "Forecast state", "California")
    hover_chart(driver, 0, pause=2.0)
    slow_scroll(driver, steps=5, pause=0.75)
    for index in range(1, min(chart_count(driver), 4)):
        hover_chart(driver, index)
    slow_scroll(driver, steps=4, pause=0.75)
    time.sleep(1.5)


def scene_demographic(driver):
    log("Scene 5: Demographic Correlation + state drill-down")
    goto(driver, PAGES["demographic"], wait=4.5)
    time.sleep(2)
    hover_visible_charts(driver, limit=4)
    slow_scroll(driver, steps=4, pause=0.75)
    change_select_by_label(driver, "Select state", "California")
    for index in range(4, min(chart_count(driver), 8)):
        hover_chart(driver, index)
    slow_scroll(driver, steps=3, pause=0.75)
    time.sleep(1.5)


def scene_closing(driver):
    log("Scene 6: Closing")
    goto(driver, PAGES["home"], wait=3.5)
    time.sleep(2)


def start_recording(output):
    log("Starting screen recording")
    proc = subprocess.Popen(
        [
            FFMPEG,
            "-f", "gdigrab", "-framerate", "30",
            "-video_size", "1920x1080", "-i", "desktop",
            "-c:v", "libx264", "-preset", "slow", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-y", str(output),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(2)
    return proc


def stop_recording(proc):
    log("Stopping screen recording")
    try:
        proc.stdin.write(b"q\n")
        proc.stdin.flush()
        proc.wait(timeout=15)
    except Exception:
        proc.terminate()


def make_driver():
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
    return driver


def run_editor(raw_video):
    edit_script = ROOT / "scripts" / "edit_demo.py"
    if not edit_script.exists():
        log("edit_demo.py not found; skipping final edit")
        return
    log("Running video editor on the new raw demo")
    subprocess.run([sys.executable, str(edit_script), str(raw_video)], check=True, cwd=str(ROOT))


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-edit", action="store_true", help="Record raw video only")
    return parser.parse_args()


def main():
    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    output = OUTPUT_DIR / f"crimeBI_demo_filtered_{timestamp}.mp4"

    proc = start_recording(output)
    driver = make_driver()
    try:
        scene_home(driver)
        scene_overview(driver)
        scene_victim_offender(driver)
        scene_predictive(driver)
        scene_demographic(driver)
        scene_closing(driver)
        log("All scenes complete")
        time.sleep(2)
    finally:
        stop_recording(proc)
        driver.quit()

    log(f"Raw demo: {output.resolve()}")
    if not args.no_edit:
        run_editor(output)


if __name__ == "__main__":
    main()
