# NOAA US Weather Outlook Tracker (NG Analysis)

Automated archiver for daily **NOAA Climate Prediction Center (CPC)** U.S. temperature outlooks used in Natural Gas (NG) demand and weather-trend analysis.

Each run fetches the latest **6–10 Day** and **8–14 Day** temperature outlook maps, archives the raw `.gif` files by year and month, and generates static HTML pages with side-by-side map tables and clickable date jump-links.

---

## Data Sources

NOAA CPC publishes updated outlooks daily between **3:00 PM and 4:00 PM US Eastern Time** (approx. 1:30–2:30 AM IST in winter / 12:30–1:30 AM IST in summer) at fixed URLs:

| Outlook Window | Source URL |
|---|---|
| **6–10 Day Temp** | `https://www.cpc.ncep.noaa.gov/products/predictions/610day/610temp.new.gif` |
| **8–14 Day Temp** | `https://www.cpc.ncep.noaa.gov/products/predictions/814day/814temp.new.gif` |

---

## Folder Structure

```text
ng-weather-tracker/
├── .venv/                           # Local virtual environment (git-ignored)
├── .gitignore                       # Excludes .venv, Python caches, and OS files
├── requirements.txt                 # Direct Python dependencies (committed)
├── README.md                        # Project documentation (this file)
├── fetch_noaa_maps.py               # Main downloader and static HTML generator
├── index.html                       # Auto-generated root menu linking all months
└── data/                            # Archived maps and monthly HTML reports
    └── 2026/                        # Year directory (YYYY)
        └── 12/                      # Month directory (MM, zero-padded 01–12)
            ├── index.html           # Monthly HTML table with clickable date pills
            ├── metadata.json        # Source-of-truth log of captured dates
            └── images/              # Raw NOAA GIFs referenced by index.html
                ├── 2026-12-23_610temp.gif
                └── 2026-12-23_814temp.gif
```

### Why Each File Exists

* **`requirements.txt`**: Declares `requests` so any local machine or GitHub Actions runner reproduces the exact environment via `pip install -r requirements.txt`.
* **`data/YYYY/MM/metadata.json`**: Stores a structured record of every captured date, its NOAA `Last-Modified` timestamp, and relative image paths. Keeping structured state in JSON means the script **regenerates `index.html` cleanly from scratch** on each update instead of fragilely searching and injecting rows into raw HTML.
* **`data/YYYY/MM/images/`**: Keeps binary `.gif` assets isolated from the HTML and JSON files so each month folder stays clean and easy to inspect.
* **`data/YYYY/MM/index.html`**: The monthly view. Contains a sticky top bar of date links (`href="#YYYY-MM-DD"`) that jump directly to and highlight the corresponding table row (`<tr id="YYYY-MM-DD">`), with the 6–10 Day and 8–14 Day maps displayed side by side.
* **`index.html` (root)**: Automatically scans `data/*/*/index.html` and builds a reverse-chronological menu of all archived months. Because all links use relative paths, the archive works both by double-clicking locally and when served via GitHub Pages.

---

## Local Setup & Usage

### 1. Create and activate the virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the archiver
```bash
python fetch_noaa_maps.py
```

### 4. View the archive
Open `index.html` (or any `data/YYYY/MM/index.html`) directly in your browser. Click any date pill at the top to jump to that day's row, or click any map image to open the full-resolution GIF in a new tab.

---

## Code Walkthrough (`fetch_noaa_maps.py`)

The script is organized into four small, single-purpose functions and a configuration block at the top.

### Configuration Block
* `DATA_DIR` / `ROOT_INDEX`: `pathlib.Path` objects defining where data and the root index live.
* `NEWEST_FIRST`: Controls row order inside each monthly table (`True` places the latest forecast at the top; set to `False` for day 1 through day 31).
* `MAPS`: Dictionary mapping short keys (`610temp`, `814temp`) to NOAA's fixed image URLs. Adding precipitation maps later only requires adding entries here and a matching column in the HTML template.
* `HEADERS`: Sends a polite, descriptive `User-Agent` header on HTTP requests.

### 1. `fetch_map(url)`
* Issues an HTTP `GET` request via `requests.get(..., timeout=30)` and calls `resp.raise_for_status()` so network or HTTP errors fail loudly rather than writing corrupt files.
* Reads NOAA's `Last-Modified` HTTP response header and parses it into a UTC `datetime` using `email.utils.parsedate_to_datetime`.
* **Why `Last-Modified` matters:** Instead of stamping the map with your local system clock (which in IST is already the next calendar date after NOAA's 3–4 PM ET release), it uses NOAA's official publication timestamp.

### 2. `main()` (Orchestration & Deduplication)
1. Downloads both maps into memory first and tracks the latest `Last-Modified` timestamp across the pair.
2. Derives `year` (`YYYY`), `month` (`MM`), and `date_str` (`YYYY-MM-DD`) from that timestamp and creates `data/YYYY/MM/images/` if it does not yet exist (`mkdir(parents=True, exist_ok=True)`).
3. Loads existing entries from `data/YYYY/MM/metadata.json`.
4. **Idempotency check:** If `date_str` is already present in `metadata.json`, the script exits immediately without overwriting images or duplicating rows. This makes it safe to run manually multiple times a day or schedule with retries.
5. Writes both `.gif` files to `images/`, updates `metadata.json`, regenerates the monthly `index.html`, and refreshes the root `index.html`.

### 3. `render_month_html(year, month, records)`
* Sorts all logged dates in `records` according to `NEWEST_FIRST`.
* Builds two synchronized HTML sections:
  * **Sticky navigation bar (`<nav class="date-nav">`)**: Generates an `<a href="#2026-12-23">` pill for every recorded date.
  * **Forecast table (`<tbody>`)**: Generates one `<tr id="2026-12-23">` row per date with three cells—Date/Metadata, 6–10 Day map, and 8–14 Day map.
* Uses CSS `tr:target` and `scroll-margin-top` so clicking a date pill scrolls smoothly below the sticky header and highlights the selected day's row.
* Escapes dynamic values with `html.escape()` and enables `loading="lazy"` on images so long monthly pages stay fast to scroll.

### 4. `rebuild_root_index()`
* Scans `data/*/*/index.html` using `Path.glob`, sorts newest-first, converts numeric months (`12`) into readable labels (`December 2026`) via Python's `calendar.month_name`, and writes the top-level `index.html` navigation page.