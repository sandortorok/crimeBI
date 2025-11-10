# FBI NIBRS Adatok Letöltése - Használati Útmutató

## Gyors Áttekintés

Ez a scraper automatikusan letölti az FBI NIBRS (National Incident-Based Reporting System) bűnügyi adatait az FBI Crime Data Explorer oldaláról.

## Telepítés

```bash
pip install -r requirements.txt
```

## Használat

### 1. Teszt Mód (egy állam, egy év)

```bash
python nibrs_dropdown_scraper.py --test --show-browser
```

Ez letölti az első elérhető állam első elérhető évének adatait. Jó tesztelésre.

### 2. Megadott Évek Letöltése (Összes Állam)

```bash
python nibrs_dropdown_scraper.py --years 2019,2020,2021,2022,2023
```

Ez letölti a megadott évek adatait az összes amerikai államra.

### 3. Megadott Államok és Évek

```bash
python nibrs_dropdown_scraper.py --states Alabama,Alaska --years 2020,2021,2022
```

Ez csak a megadott államok megadott éveit tölti le.

### 4. Összes Elérhető Adat Letöltése

```bash
python nibrs_dropdown_scraper.py
```

Ez letölti az összes elérhető állam összes elérhető évének adatait (ez NAGYON sok adat lehet!).

### 5. Böngésző Megjelenítése (Debug)

```bash
python nibrs_dropdown_scraper.py --show-browser --years 2022
```

A `--show-browser` kapcsoló megjeleníti a böngészőt, hogy lásd mit csinál a scraper.

## Paraméterek

| Paraméter | Leírás | Példa |
|-----------|--------|-------|
| `--states` | Államok vesszővel elválasztva | `--states Alabama,Alaska,Arizona` |
| `--years` | Évek vesszővel elválasztva | `--years 2019,2020,2021` |
| `--output` | Kimeneti könyvtár | `--output my_data` |
| `--show-browser` | Böngésző mutatása | `--show-browser` |
| `--test` | Teszt mód (1 állam, 1 év) | `--test` |

## Kimenet

A letöltött fájlok a `nibrs_downloads/` könyvtárban találhatók (vagy amit `--output` paraméterrel megadtál).

Fájlnév formátum: `XX-YYYY.zip`
- `XX` = Állam kódja (pl. AL = Alabama, NY = New York)
- `YYYY` = Év (pl. 2022)

Példa: `AL-2022.zip` = Alabama 2022-es adatai

## Fontos Megjegyzések

1. **Idő**: A teljes letöltés (51 állam × ~22 év) nagyon sokáig tarthat (több óra)
2. **Méret**: Minden ZIP fájl 5-30 MB körüli, összesen több GB adat
3. **Újraindítás**: Ha megszakad a letöltés, nyugodtan újraindíthatod - a már letöltött fájlokat nem tölti le újra
4. **Sebesség**: A scraper automatikusan vár a letöltések között, hogy ne terhelje túl a szervert

## Hibaelhárítás

### "WebDriver indítási hiba"
```bash
# Windows-on:
# Töltsd le a Chrome drivert: https://chromedriver.chromium.org/
# Vagy telepítsd: pip install webdriver-manager

# Linux-on:
sudo apt-get install chromium-chromedriver

# Mac-en:
brew install chromedriver
```

### "Nem található letöltési link"
- Lehet, hogy az oldal struktúrája megváltozott
- Próbáld `--show-browser` módban futtatni és nézd meg mi történik
- Várj egy kicsit és próbáld újra

### Lassú letöltés
- Ez normális! Az FBI szerver néha lassú lehet
- A scraper progress bart mutat minden letöltésnél

## Példa Munkamenet

```bash
# 1. Teszt futtatás
python nibrs_dropdown_scraper.py --test --show-browser

# 2. Ha működött, töltsd le a legfrissebb éveket
python nibrs_dropdown_scraper.py --years 2020,2021,2022,2023

# 3. Nézd meg mit töltöttél le
ls -lh nibrs_downloads/

# 4. Ha minden rendben, töltsd le a többit is
python nibrs_dropdown_scraper.py --years 2015,2016,2017,2018,2019
```

## Elérhető Évek

Az FBI NIBRS adatok általában 1991-től érhetők el, de nem minden államnak van minden évre adata. A scraper automatikusan átugorja azokat az év/állam kombinációkat, amelyekhez nem elérhető adat.

## Súgó

```bash
python nibrs_dropdown_scraper.py --help
```
