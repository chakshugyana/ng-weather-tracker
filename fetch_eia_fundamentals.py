import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

# --- Configuration ---
EIA_STEO_ENDPOINT = "https://api.eia.gov/v2/steo/data/"
DATA_FILE = Path("data/eia/fundamentals.json")
HISTORY_YEARS = 3  # Pull 3 years of history + full EIA 12-24 month STEO forecast

# Verified live EIA STEO series IDs (Bcf/d except NGHHUUS in $/MMBtu)
STEO_SERIES_MAP = {
    # Core Supply & Trade (Bcf/d)
    "NGPRPUS": "dry_prod",
    "NGMPPUS": "marketed_prod",
    "NGIMPUS": "imports_total",
    "NGIMPUS_PIPE": "imports_pipe",
    "NGIMPUS_LNG": "imports_lng",
    "NGEXPUS": "exports_total",
    "NGEXPUS_LNG": "exports_lng",
    "NGEXPUS_PIPE": "exports_pipe",
    "NGNIPUS": "net_imports",
    "NGNWPUS": "net_withdrawals",
    # Domestic Consumption by Sector (Bcf/d)
    "NGTCPUS": "consumption_total",
    "NGEPCON": "cons_power",
    "NGINX": "cons_industrial",
    "NGRCPUS": "cons_residential",
    "NGCCPUS": "cons_commercial",
    "NGLPPUS": "cons_lease_plant",
    "NGACPUS": "cons_pipeline",
    # Key Producing Basins - Marketed Production (Bcf/d)
    "NGMPAP": "basin_appalachia",
    "NGMPPM": "basin_permian",
    "NGMPHA": "basin_haynesville",
    "NGMPEF": "basin_eagle_ford",
    "NGMPBK": "basin_bakken",
    # Henry Hub Monthly Price History & Forecast ($/MMBtu)
    "NGHHUUS": "hh_steo_price",
}


def load_api_key() -> str:
    """Read EIA_API_KEY from environment (GitHub Actions) or local .env file."""
    key = os.environ.get("EIA_API_KEY", "").strip()
    if key:
        return key

    env_file = Path(".env")
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "EIA_API_KEY":
                return v.strip().strip('"').strip("'")

    raise SystemExit(
        "EIA_API_KEY not found. Add EIA_API_KEY=... to .env locally or set it in GitHub Secrets."
    )


def fetch_steo_fundamentals(api_key: str, start_ym: str) -> dict[str, dict[str, float]]:
    """Query EIA API v2 STEO monthly series via X-Params header."""
    by_month: dict[str, dict[str, float]] = {}
    offset = 0
    page_size = 5000

    while True:
        x_params = {
            "frequency": "monthly",
            "data": ["value"],
            "facets": {
                "seriesId": list(STEO_SERIES_MAP.keys()),
            },
            "start": start_ym,
            "sort": [{"column": "period", "direction": "asc"}],
            "offset": offset,
            "length": page_size,
        }
        req_headers = {
            "Accept": "application/json",
            "X-Params": json.dumps(x_params),
        }
        resp = requests.get(
            EIA_STEO_ENDPOINT,
            params={"api_key": api_key},
            headers=req_headers,
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(
                f"EIA STEO API returned HTTP {resp.status_code}: {resp.text[:500]}"
            )

        payload = resp.json()
        if "error" in payload:
            raise RuntimeError(f"EIA STEO API error: {payload['error']}")

        response_block = payload.get("response", {})
        rows = response_block.get("data", [])
        total_rows = int(response_block.get("total", len(rows)))

        for row in rows:
            period = row.get("period")
            series_id = row.get("seriesId")
            raw_val = row.get("value")
            if not period or series_id not in STEO_SERIES_MAP or raw_val in (None, ""):
                continue
            key = STEO_SERIES_MAP[series_id]
            by_month.setdefault(period, {})[key] = round(float(raw_val), 2)

        offset += len(rows)
        if not rows or offset >= total_rows:
            break

    return by_month


def load_existing() -> dict:
    if not DATA_FILE.exists():
        return {"fetched_utc": "", "months": {}}
    raw = DATA_FILE.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {"fetched_utc": "", "months": {}}


def main():
    api_key = load_api_key()
    store = load_existing()
    months = store.setdefault("months", {})

    start_year = datetime.now(timezone.utc).year - HISTORY_YEARS
    start_ym = f"{start_year}-01"
    print(f"Fetching EIA STEO natural gas fundamentals since {start_ym}...")
    fetched = fetch_steo_fundamentals(api_key, start_ym)

    new_months = 0
    revised_months = 0
    for period, values in fetched.items():
        existing = months.get(period)
        existing_remarks = existing.get("ng_remarks", "") if existing else ""
        updated_entry = {**values, "ng_remarks": existing_remarks}

        if existing is None:
            months[period] = updated_entry
            new_months += 1
        elif existing != updated_entry:
            months[period] = updated_entry
            revised_months += 1

    if new_months == 0 and revised_months == 0 and DATA_FILE.exists():
        print("No new or revised EIA STEO fundamentals. Skipping.")
        return

    store["fetched_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(store, indent=2, sort_keys=True), encoding="utf-8")
    all_periods = sorted(months.keys())
    print(
        f"Saved {len(months)} months ({all_periods[0]} to {all_periods[-1]}; "
        f"{new_months} new, {revised_months} revised) to {DATA_FILE}."
    )


if __name__ == "__main__":
    main()