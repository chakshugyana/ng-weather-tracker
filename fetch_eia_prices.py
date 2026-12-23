import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

# --- Configuration ---
EIA_PRICE_ENDPOINT = "https://api.eia.gov/v2/natural-gas/pri/fut/data/"
DATA_FILE = Path("data/eia/prices.json")
HISTORY_YEARS = 3  # 3 years of daily spot & NYMEX curve history

SERIES_MAP = {
    "RNGWHHD": "spot"  # Henry Hub Natural Gas Spot Price ($/MMBtu); RNGC1-4 discontinued by EIA post-2024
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


def fetch_henry_hub_prices(api_key: str, start_date: str) -> dict[str, dict[str, float]]:
    """Query EIA API v2 daily Henry Hub spot + NYMEX C1-C4 contracts via X-Params header."""
    by_date: dict[str, dict[str, float]] = {}
    offset = 0
    page_size = 5000

    while True:
        x_params = {
            "frequency": "daily",
            "data": ["value"],
            "facets": {
                "series": list(SERIES_MAP.keys()),
            },
            "start": start_date,
            "sort": [{"column": "period", "direction": "asc"}],
            "offset": offset,
            "length": page_size,
        }
        req_headers = {
            "Accept": "application/json",
            "X-Params": json.dumps(x_params),
        }
        resp = requests.get(
            EIA_PRICE_ENDPOINT,
            params={"api_key": api_key},
            headers=req_headers,
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(
                f"EIA Price API returned HTTP {resp.status_code}: {resp.text[:500]}"
            )

        payload = resp.json()
        if "error" in payload:
            raise RuntimeError(f"EIA Price API error: {payload['error']}")

        response_block = payload.get("response", {})
        rows = response_block.get("data", [])
        total_rows = int(response_block.get("total", len(rows)))

        for row in rows:
            period = row.get("period")
            series_id = row.get("series")
            raw_val = row.get("value")
            if not period or series_id not in SERIES_MAP or raw_val in (None, ""):
                continue
            key = SERIES_MAP[series_id]
            by_date.setdefault(period, {})[key] = round(float(raw_val), 3)

        offset += len(rows)
        if not rows or offset >= total_rows:
            break

    return by_date


def load_existing_prices() -> dict:
    if not DATA_FILE.exists():
        return {"fetched_utc": "", "days": {}}
    raw = DATA_FILE.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {"fetched_utc": "", "days": {}}


def print_latest_snapshot(days: dict[str, dict[str, float]]):
    if not days:
        return
    latest_date = max(days.keys())
    rec = days[latest_date]
    spot = rec.get("spot")
    c1 = rec.get("c1")
    c2 = rec.get("c2")
    c4 = rec.get("c4")

    parts = [f"Latest ({latest_date}):"]
    if spot is not None:
        parts.append(f"Spot=${spot:.2f}")
    if c1 is not None:
        parts.append(f"C1=${c1:.2f}")
    if c2 is not None and c1 is not None:
        spread_12 = c2 - c1
        structure = "Contango" if spread_12 > 0 else ("Backwardation" if spread_12 < 0 else "Flat")
        parts.append(f"C2-C1={spread_12:+.3f} ({structure})")
    if c4 is not None and c1 is not None:
        parts.append(f"C4-C1={c4 - c1:+.3f}")
    print(" | ".join(parts))


def main():
    api_key = load_api_key()
    store = load_existing_prices()
    days = store.setdefault("days", {})

    start_year = datetime.now(timezone.utc).year - HISTORY_YEARS
    start_date = f"{start_year}-01-01"
    print(f"Fetching EIA daily Henry Hub spot & NYMEX curve since {start_date}...")
    fetched = fetch_henry_hub_prices(api_key, start_date)

    new_days = 0
    revised_days = 0
    for period, values in fetched.items():
        existing = days.get(period)
        if existing is None:
            days[period] = values
            new_days += 1
        elif existing != values:
            days[period] = {**existing, **values}
            revised_days += 1

    if new_days == 0 and revised_days == 0 and DATA_FILE.exists():
        print("No new or revised Henry Hub price data. Skipping.")
        print_latest_snapshot(days)
        return

    store["fetched_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(store, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Saved {len(days)} trading days ({new_days} new, {revised_days} revised) to {DATA_FILE}.")
    print_latest_snapshot(days)


if __name__ == "__main__":
    main()