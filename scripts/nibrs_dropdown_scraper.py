#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FBI NIBRS Dropdown Scraper
Automatikus letöltés állam és év kiválasztással
"""

import time
import os
import sys
import requests
import re

# Windows console encoding fix
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

from pathlib import Path
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException


class NIBRSDropdownScraper:
    def __init__(self, download_dir="nibrs_downloads", headless=False):
        """Inicializálás"""
        self.download_dir = Path(download_dir).absolute()
        self.download_dir.mkdir(exist_ok=True)

        # Chrome beállítások
        chrome_options = Options()
        if headless:
            chrome_options.add_argument('--headless')
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')
        chrome_options.add_argument('--disable-gpu')
        chrome_options.add_argument('--window-size=1920,1080')
        chrome_options.add_argument('--start-maximized')

        # Letöltési beállítások
        prefs = {
            "download.default_directory": str(self.download_dir),
            "download.prompt_for_download": False,
            "download.directory_upgrade": True,
            "safebrowsing.enabled": True
        }
        chrome_options.add_experimental_option("prefs", prefs)

        self.driver = None
        self.chrome_options = chrome_options
        self.wait = None

    def start_driver(self):
        """WebDriver indítása"""
        try:
            self.driver = webdriver.Chrome(options=self.chrome_options)
            self.wait = WebDriverWait(self.driver, 20)
            print("✓ Chrome WebDriver elindítva")
            return True
        except Exception as e:
            print(f"✗ Hiba a WebDriver indításakor: {e}")
            return False

    def navigate_to_page(self):
        """Navigálás a downloads oldalra"""
        try:
            url = "https://cde.ucr.cjis.gov/LATEST/webapp/#/pages/downloads"
            print(f"\nNavigálás: {url}")
            self.driver.get(url)

            # Várunk, hogy az oldal betöltődjön
            print("Várakozás az oldal betöltésére...")
            time.sleep(3)

            # Scroll le majd fel, hogy minden betöltődjön
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(0.5)
            self.driver.execute_script("window.scrollTo(0, 0);")
            time.sleep(0.5)

            print("✓ Oldal betöltve")
            return True

        except Exception as e:
            print(f"✗ Hiba a navigáció során: {e}")
            return False

    def get_available_states(self):
        """Elérhető államok lekérése"""
        try:
            print("\nÁllamok keresése...")

            # Kattintsunk a state dropdown gombra
            state_button_xpath = '//*[@id="dwnnibrs-crime-loc-select"]/button'
            state_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, state_button_xpath))
            )

            # Scroll az elemhez
            self.driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", state_button)
            time.sleep(0.3)

            # Próbáljuk JavaScript-tel kattintani (megbízhatóbb)
            try:
                self.driver.execute_script("arguments[0].click();", state_button)
                print("✓ State dropdown megnyitva (JavaScript)")
            except:
                # Ha az sem működik, próbáljuk normál kattintással
                state_button.click()
                print("✓ State dropdown megnyitva")

            time.sleep(0.5)

            # Keressük meg az összes opciót
            # Az opciók nb-option-117, nb-option-118, stb. ID-kkal rendelkeznek
            options = self.driver.find_elements(By.XPATH, '//*[starts-with(@id, "nb-option-")]')

            states = []
            for option in options:
                option_id = option.get_attribute('id')
                option_text = option.text.strip()

                if option_text:  # Csak ha van szöveg
                    states.append({
                        'id': option_id,
                        'name': option_text
                    })

            print(f"✓ {len(states)} állam találva")

            # Zárjuk be a dropdownt (kattints máshova vagy ESC)
            self.driver.find_element(By.TAG_NAME, 'body').click()
            time.sleep(1)

            return states

        except Exception as e:
            print(f"✗ Hiba az államok lekérése során: {e}")
            import traceback
            traceback.print_exc()
            return []

    def get_available_years(self):
        """Elérhető évek lekérése (először ki kell választani egy államot)"""
        try:
            # Kattintsunk a year dropdown gombra
            year_button_xpath = '//*[@id="dwnnibrs-crime-year-select"]/button'

            # Várjunk, hogy megjelenjen
            year_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, year_button_xpath))
            )

            # NE görgessünk, maradjon ahol van
            time.sleep(0.3)

            # JavaScript kattintás
            self.driver.execute_script("arguments[0].click();", year_button)
            print("  ✓ Year dropdown megnyitva")
            time.sleep(0.5)

            # Keressük meg az összes év opciót
            options = self.driver.find_elements(By.XPATH, '//*[starts-with(@id, "nb-option-")]')

            years = []
            for option in options:
                option_id = option.get_attribute('id')
                option_text = option.text.strip()

                # Ellenőrizzük, hogy számot tartalmaz-e (év)
                if option_text and option_text.isdigit():
                    years.append({
                        'id': option_id,
                        'year': int(option_text)
                    })

            print(f"  ✓ {len(years)} év találva: {[y['year'] for y in years]}")

            # Zárjuk be a dropdownt
            self.driver.find_element(By.TAG_NAME, 'body').click()
            time.sleep(1)

            return years

        except Exception as e:
            print(f"  ✗ Hiba az évek lekérése során: {e}")
            return []

    def select_state(self, state_id):
        """Állam kiválasztása ID alapján"""
        try:
            # Nyissuk meg a dropdown-ot
            state_button_xpath = '//*[@id="dwnnibrs-crime-loc-select"]/button'
            state_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, state_button_xpath))
            )

            self.driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", state_button)
            time.sleep(0.3)

            # JavaScript kattintás
            self.driver.execute_script("arguments[0].click();", state_button)
            time.sleep(0.5)

            # Válasszuk ki az opciót
            option = self.wait.until(
                EC.presence_of_element_located((By.ID, state_id))
            )

            # JavaScript kattintás
            self.driver.execute_script("arguments[0].click();", option)
            time.sleep(0.8)

            return True

        except Exception as e:
            print(f"    ✗ Hiba az állam kiválasztása során: {e}")
            return False

    def select_year(self, year_id):
        """Év kiválasztása ID alapján"""
        try:
            # Nyissuk meg a dropdown-ot
            year_button_xpath = '//*[@id="dwnnibrs-crime-year-select"]/button'
            year_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, year_button_xpath))
            )

            # NE görgessünk, egyszerűen kattintsunk
            time.sleep(0.3)

            # JavaScript kattintás
            self.driver.execute_script("arguments[0].click();", year_button)
            time.sleep(0.5)

            # Válasszuk ki az opciót
            option = self.wait.until(
                EC.presence_of_element_located((By.ID, year_id))
            )

            # JavaScript kattintás
            self.driver.execute_script("arguments[0].click();", option)
            time.sleep(0.8)

            return True

        except Exception as e:
            print(f"    ✗ Hiba az év kiválasztása során: {e}")
            return False

    def wait_for_download_link(self, timeout=15):
        """Várunk a download linkre"""
        try:
            print("    Várakozás a letöltési linkre...")

            # Várunk egy kicsit, hogy az oldal frissüljön
            time.sleep(1)

            # Keressük a download linket
            # A link ID formátuma: dwnnibrsbtnlink-https://...
            start_time = time.time()

            while time.time() - start_time < timeout:
                # Keresés különböző módszerekkel
                download_links = self.driver.find_elements(By.XPATH,
                    '//a[starts-with(@id, "dwnnibrsbtnlink-")]')

                if download_links:
                    # Nézzük meg, hogy van-e AWS S3 link
                    for link in download_links:
                        href = link.get_attribute('href')
                        if href and 's3.us-gov' in href:
                            print(f"    ✓ Download link megtalálva")
                            return href

                time.sleep(1)

            print(f"    ✗ Időtúllépés: nem található download link {timeout} másodperc alatt")
            return None

        except Exception as e:
            print(f"    ✗ Hiba a download link keresése során: {e}")
            return None

    def download_file(self, url, filename):
        """Fájl letöltése URL-ről"""
        try:
            print(f"    Letöltés: {filename}")

            response = requests.get(url, stream=True, timeout=300)
            response.raise_for_status()

            filepath = self.download_dir / filename
            file_size = int(response.headers.get('content-length', 0))

            with open(filepath, 'wb') as f:
                downloaded_bytes = 0
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
                    downloaded_bytes += len(chunk)

                    # Progress bar
                    if file_size > 0:
                        progress = (downloaded_bytes / file_size) * 100
                        bar_length = 30
                        filled = int(bar_length * downloaded_bytes / file_size)
                        bar = '█' * filled + '-' * (bar_length - filled)
                        print(f"      [{bar}] {progress:.1f}%", end='\r')

            size_mb = file_size / 1024 / 1024
            print(f"      ✓ Letöltve: {size_mb:.2f} MB                    ")
            return True

        except Exception as e:
            print(f"      ✗ Hiba a letöltés során: {e}")
            return False

    def download_all(self, states_to_download=None, years_to_download=None):
        """Összes kombináció letöltése"""
        try:
            # Navigálás
            if not self.navigate_to_page():
                return False

            # Elérhető államok lekérése (csak egyszer nyitjuk meg a dropdownt)
            print("\n=== ELÉRHETŐ LEHETŐSÉGEK FELMÉRÉSE ===")
            all_states = self.get_available_states()
            if not all_states:
                print("✗ Nem található állam")
                return False

            # Szűrés, ha meg van adva
            if states_to_download:
                all_states = [s for s in all_states if s['name'] in states_to_download]

            print(f"\n{'='*70}")
            print(f"Letöltendő államok száma: {len(all_states)}")
            print('='*70)

            # Statisztikák
            total_downloaded = 0
            total_failed = 0
            total_skipped = 0

            # Végigmegyünk az államokon
            for state_idx, state in enumerate(all_states, 1):
                state_name = state['name']
                state_id = state['id']

                print(f"\n[{state_idx}/{len(all_states)}] {state_name}")
                print("-" * 70)

                # Állam kiválasztása
                if not self.select_state(state_id):
                    print(f"  ✗ Nem sikerült kiválasztani: {state_name}")
                    total_skipped += 1
                    continue

                print(f"  ✓ Állam kiválasztva: {state_name}")

                # Elérhető évek lekérése (csak egyszer nyitjuk meg ehhez az államhoz)
                available_years = self.get_available_years()
                if not available_years:
                    print(f"  ✗ Nem található év {state_name} államhoz")
                    total_skipped += 1
                    continue

                # Szűrés, ha meg van adva
                if years_to_download:
                    available_years = [y for y in available_years if y['year'] in years_to_download]

                print(f"  Elérhető évek: {len(available_years)} db")

                # Végigmegyünk az éveken
                for year_idx, year_info in enumerate(available_years, 1):
                    year = year_info['year']
                    year_id = year_info['id']

                    print(f"\n  [{state_name}] {year} ({year_idx}/{len(available_years)})")

                    # Év kiválasztása
                    if not self.select_year(year_id):
                        print(f"    ✗ Nem sikerült kiválasztani: {year}")
                        total_failed += 1
                        continue

                    print(f"    ✓ Év kiválasztva: {year}")

                    # Várunk a download linkre
                    download_url = self.wait_for_download_link()

                    if not download_url:
                        print(f"    ✗ Nem található download link")
                        total_failed += 1
                        continue

                    # Fájlnév kinyerése
                    # Formátum: STATE-YEAR.zip (pl. AL-2022.zip)
                    match = re.search(r'/([A-Z]{2}-\d{4}\.zip)', download_url)
                    if match:
                        filename = match.group(1)
                    else:
                        filename = f"{state_name.replace(' ', '_')}-{year}.zip"

                    # Ellenőrizzük, hogy már létezik-e
                    filepath = self.download_dir / filename
                    if filepath.exists():
                        print(f"    ⊘ Már létezik: {filename}")
                        total_skipped += 1
                        continue

                    # Letöltés
                    if self.download_file(download_url, filename):
                        total_downloaded += 1
                    else:
                        total_failed += 1

                    # Kis szünet a következő letöltés előtt
                    time.sleep(0.2)

            # Összesítés
            print(f"\n{'='*70}")
            print("VÉGSŐ ÖSSZESÍTÉS")
            print('='*70)
            print(f"✓ Sikeres letöltések: {total_downloaded}")
            print(f"⊘ Kihagyva (már létezik): {total_skipped}")
            print(f"✗ Sikertelen: {total_failed}")
            print('='*70)

            return True

        except Exception as e:
            print(f"\n✗ Hiba a letöltés során: {e}")
            import traceback
            traceback.print_exc()
            return False

    def close(self):
        """WebDriver bezárása"""
        if self.driver:
            self.driver.quit()
            print("\n✓ WebDriver bezárva")


def main():
    import argparse

    parser = argparse.ArgumentParser(description='FBI NIBRS Dropdown Scraper - Automatikus letöltés')
    parser.add_argument('--states', type=str, help='Államok vesszővel elválasztva (pl. Alabama,Alaska). Ha nincs megadva, az összes állam letöltődik.')
    parser.add_argument('--years', type=str, help='Évek vesszővel elválasztva (pl. 2020,2021,2022). Ha nincs megadva, az összes elérhető év letöltődik.')
    parser.add_argument('--output', type=str, default='nibrs_downloads', help='Kimeneti könyvtár (alapértelmezett: nibrs_downloads)')
    parser.add_argument('--show-browser', action='store_true', help='Böngésző mutatása (nem headless mód)')
    parser.add_argument('--test', action='store_true', help='Teszt mód: csak az első állam és év')

    args = parser.parse_args()

    # Feldolgozás
    states_to_download = None
    if args.states:
        states_to_download = [s.strip() for s in args.states.split(',')]

    years_to_download = None
    if args.years:
        years_to_download = [int(y.strip()) for y in args.years.split(',') if y.strip().isdigit()]

    headless = not args.show_browser

    print("=" * 70)
    print("FBI NIBRS Dropdown Scraper")
    print("=" * 70)

    if args.test:
        print("\n⚠ TESZT MÓD: Csak az első állam és év kerül letöltésre\n")

    print(f"Államok: {'Összes' if not states_to_download else ', '.join(states_to_download)}")
    print(f"Évek: {'Összes elérhető' if not years_to_download else ', '.join(map(str, years_to_download))}")
    print(f"Kimeneti könyvtár: {args.output}")
    print(f"Mód: {'Headless' if headless else 'Böngésző látható'}")
    print()

    # Scraper indítása
    scraper = NIBRSDropdownScraper(download_dir=args.output, headless=headless)

    if not scraper.start_driver():
        print("\n✗ WebDriver indítási hiba")
        return

    try:
        # Teszt mód: csak első állam és év
        if args.test:
            # Navigálás
            if scraper.navigate_to_page():
                states = scraper.get_available_states()
                if states:
                    state = states[0]
                    print(f"\nTeszt állam: {state['name']}")

                    if scraper.select_state(state['id']):
                        years = scraper.get_available_years()
                        if years:
                            year = years[0]
                            print(f"Teszt év: {year['year']}")

                            if scraper.select_year(year['id']):
                                download_url = scraper.wait_for_download_link()
                                if download_url:
                                    print(f"\n✓ Teszt sikeres!")
                                    print(f"Download URL: {download_url[:100]}...")

                                    # Letöltés
                                    filename = f"TEST-{state['name'].replace(' ', '_')}-{year['year']}.zip"
                                    scraper.download_file(download_url, filename)
        else:
            # Normál mód: összes letöltése
            scraper.download_all(states_to_download, years_to_download)

    finally:
        scraper.close()

    print(f"\n{'='*70}")
    print("Letöltés befejezve!")
    print(f"Fájlok helye: {Path(args.output).absolute()}")
    print('='*70)


if __name__ == "__main__":
    main()
