# US Natural Gas Market Intelligence Hub

An automated, zero-backend static web dashboard hosted on **GitHub Pages** that aggregates **NOAA weather outlooks**, **EIA weekly natural gas storage**, **EIA release schedules & consensus forecasts**, **Henry Hub spot prices**, and **EIA STEO supply/demand fundamentals** for collective energy market analysis.

---

## What It Tracks

### 1. Main Hub (`index.html`)
* **Market Snapshot:** Latest Henry Hub spot price ($/MMBtu), US dry gas production, total demand + exports, and LNG exports (Bcf/d).
* **EIA Storage Release Calendar:** Live upcoming release date and time in both **IST** and **ET** (with automatic holiday-shift notices), consensus **Forecast**, **Previous**, and an intentionally blank **Actual** cell that populates right after release—followed by the **last 4 completed weeks** and a 4-week look-ahead with EIA holiday exceptions.
* **NOAA Outlook Index:** Daily release window (ET/IST) and links to every archived monthly weather report.

### 2. EIA Weekly Storage Dashboard (`storage/index.html`)
* **KPI Cards:** Lower 48 working gas (Bcf), weekly net injection/withdrawal vs. 5-year average flow, Year-over-Year variance, and vs. 5-Year Average surplus/deficit.
* **Interactive Charts (Chart.js):**
  * **5-Year Seasonal Storage Band:** Current year vs. prior year, 5-year average, and 5-year min–max band.
  * **Weekly Net Flows (52 Weeks):** Color-coded injections (green) and withdrawals (red) overlaid with the 5-year average weekly flow.
* **Regional Breakdown & 52-Week History:** East, Midwest, Mountain, Pacific, and South Central (split into Salt & Nonsalt caverns), plus an agent-ready `NG Storage Remarks` column.

### 3. Prices & Supply/Demand Fundamentals (`market/index.html`)
* **Henry Hub Daily Spot Price:** 2-year daily price curve (`RNGWHHD`) with a 30-day moving average.
* **US Supply vs. Total Demand Balance (EIA STEO):** Historical monthly data seamlessly transitioning into dashed 12–24 month EIA forecast lines.
* **Demand Breakdown:** Stacked monthly bars for Electric Power, Industrial, Residential, Commercial, and LNG Exports.
* **Top Producing Basins:** Marketed production trends across Appalachia, Permian, Haynesville, Eagle Ford, and Bakken.
* **Monthly Balance Table:** Recent history + 6-month STEO forecast with implied balance and `NG Market Remarks`.

### 4. NOAA Monthly Temperature Archives (`data/YYYY/MM/index.html`)
* Daily side-by-side **6–10 Day** and **8–14 Day** US temperature probability outlook maps from NOAA CPC.
* Sticky date-jump navigation pills, automatic **EST/EDT, IST, and UTC** timestamps, and a blank `NG Forecast Remarks` column.

---

## Architecture

The project uses a decoupled **3-layer pipeline** powered by Python's standard library + `requests` (no database or web server required):

1. **Data Fetchers (`fetch_*.py`, `backfill_month.py`):** Pull external APIs/feeds and save raw JSON + GIFs strictly under `data/`. All fetchers are idempotent and skip writes when nothing changed.
2. **Analysis Layer *(Roadmap)*:** Every dataset (`metadata.json`, `storage.json`, `fundamentals.json`) reserves an editable `ng_remarks` field so a future NG trend analysis agent can read `data/`, compute weather + fundamental signals, and write insights back without touching HTML.
3. **Static Site Builder (`build_site.py`, `build_market.py`):** Reads local JSON under `data/` and renders all HTML pages (`index.html`, `storage/index.html`, `market/index.html`, and monthly NOAA archives).

### Directory Structure

```text
ng-weather-tracker/
├── .github/workflows/
│   └── daily_noaa_fetch.yml    # Automated fast EIA + daily full sync & GitHub Pages deploy
├── fetch_noaa_maps.py          # Daily NOAA CPC 6–10 & 8–14 day outlook fetcher
├── backfill_month.py           # Interactive script to backfill missing NOAA maps for any month
├── fetch_eia_storage.py        # Hybrid EIA storage fetcher (API v2 6-yr history + fast wngsr.json)
├── fetch_eia_schedule.py       # EIA release calendar, holiday overrides & consensus forecast fetcher
├── fetch_eia_prices.py         # EIA API v2 daily Henry Hub spot price fetcher (3-yr history)
├── fetch_eia_fundamentals.py   # EIA API v2 STEO monthly supply, demand, LNG & basin fetcher
├── build_market.py             # Renders market/index.html (prices & fundamentals charts)
├── build_site.py               # Master renderer: rebuilds NOAA pages, storage, market & root hub
├── index.html                  # Generated root hub
├── storage/index.html          # Generated EIA storage dashboard
├── market/index.html           # Generated Henry Hub & STEO fundamentals dashboard
├── data/
│   ├── YYYY/MM/                # Archived NOAA GIFs, metadata.json & monthly index.html
│   └── eia/
│       ├── storage.json        # 6+ years of weekly Lower 48 & regional storage
│       ├── schedule.json       # Live Next Release, holiday overrides & saved consensus forecasts
│       ├── prices.json         # Daily Henry Hub spot prices
│       └── fundamentals.json   # Monthly EIA STEO supply/demand history + forecasts
├── requirements.txt            # Only `requests` (all timezone/HTML/JSON logic uses stdlib)
└── .env                        # Local EIA_API_KEY secret (git-ignored; never committed)
```

---

## Data Sources

| Dataset | Source | Update Frequency |
|---|---|---|
| 6–10 & 8–14 Day US Temp Outlooks | [NOAA Climate Prediction Center](https://www.cpc.ncep.noaa.gov/) | Daily (3:00–4:00 PM ET) |
| Weekly NG Storage (Instant Release) | EIA Information Release (`ir.eia.gov/ngs/wngsr.json`) | Weekly (Thu 10:30 AM ET; holiday-adjusted Wed/Fri/Mon) |
| Weekly NG Storage (6-Yr History & Revisions) | [EIA Open Data API v2](https://www.eia.gov/opendata/) (`natural-gas/stor/wkly`) | Weekly (synced daily) |
| Release Schedule & Holiday Overrides | `ir.eia.gov/ngs/ngs.html`, `wngsr.csv`, `schedule.html` | Checked daily |
| Weekly Consensus Storage Forecast | Forex Factory Public Calendar JSON (`nfs.faireconomy.media`) | Checked weekly (persisted in `schedule.json`) |
| Henry Hub Spot Price (`RNGWHHD`) | EIA Open Data API v2 (`natural-gas/pri/fut`) | Daily series, published Wednesdays |
| Supply, Demand, LNG & Basin Output | EIA Open Data API v2 (`steo`) | Monthly (~2nd Tuesday) |

---

## Local Setup

### 1. Prerequisites
* Python 3.11+ (uses built-in `zoneinfo` for automatic EST/EDT ↔ IST conversion)
* A free **EIA Open Data API v2 key** from [eia.gov/opendata/register.php](https://www.eia.gov/opendata/register.php)

### 2. Install & Configure
```bash
python3 -m venv .ng-tracker
source .ng-tracker/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the project root (ignored by Git):
```text
EIA_API_KEY=your_eia_api_v2_key_here
```

### 3. Common Commands

```bash
# Run full data sync locally
python fetch_noaa_maps.py
python fetch_eia_storage.py
python fetch_eia_schedule.py
python fetch_eia_prices.py
python fetch_eia_fundamentals.py

# Fast EIA storage-only refresh right at release time (no API key required)
python fetch_eia_storage.py --fast

# Manually set or override a weekly consensus forecast (Bcf)
python fetch_eia_schedule.py --set-forecast 2026-12-18 -100

# Interactively backfill missing NOAA maps for any month (YYYY-MM)
python backfill_month.py

# Rebuild all HTML pages from local JSON (no network calls)
python build_site.py
```

---

## Automation & Deployment (GitHub Actions + Pages)

The workflow in `.github/workflows/daily_noaa_fetch.yml` runs on an `America/New_York` timezone schedule (automatically tracking US Daylight Saving Time) and deploys `_site/` (`index.html`, `data/`, `storage/`, `market/`) to GitHub Pages only when data changes:

| Schedule (US Eastern) | IST Equivalent (Winter / Summer) | Mode | Action |
|---|---|---|---|
| **Thu 10:31 AM** | 9:01 PM / 8:01 PM | `fast-eia` | Instant `wngsr.json` storage pull + schedule + site rebuild |
| **Wed, Fri 10:31 AM** | 9:01 PM / 8:01 PM | `fast-eia` | Holiday-shifted 10:30 AM ET storage releases |
| **Mon, Wed, Fri 12:02 PM** | 10:32 PM / 9:32 PM | `fast-eia` | Holiday-shifted noon ET storage releases |
| **Daily 4:17 PM & 5:17 PM** | 2:47 AM & 3:47 AM / 1:47 AM & 2:47 AM *(next day)* | `full` | Full sync: NOAA maps + EIA API v2 storage, prices, STEO & schedule |

### Repository Settings Required
1. **GitHub Secret:** Add `EIA_API_KEY` under **Settings → Secrets and variables → Actions → Repository secrets**.
2. **GitHub Pages:** Set **Settings → Pages → Build and deployment → Source** to **GitHub Actions**.
3. **Manual Runs:** Trigger on demand anytime via **Actions → US NG Market Hub Sync & Deploy → Run workflow** (choose `fast-eia` or `full`).

---

## Roadmap

* [x] Automated NOAA 6–10 & 8–14 day weather map archiving + interactive monthly backfill
* [x] Hybrid EIA weekly storage dashboard (API v2 6-year seasonal bands + instant `wngsr.json` release updates)
* [x] Multi-timezone (ET / IST) EIA release calendar with holiday overrides & consensus tracking
* [x] Daily Henry Hub spot prices & EIA STEO supply/demand/LNG/basin fundamentals dashboard
* [ ] Automated NG trend analysis agent to synthesize weather outlooks, storage surprises, and supply/demand balance into `ng_remarks`