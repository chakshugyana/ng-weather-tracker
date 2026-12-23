import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

# --- Configuration ---
DATA_DIR = Path("data")

MAPS = {
    "610temp": "https://www.cpc.ncep.noaa.gov/products/predictions/610day/610temp.new.gif",
    "814temp": "https://www.cpc.ncep.noaa.gov/products/predictions/814day/814temp.new.gif",
}

HEADERS = {
    "User-Agent": "NG-Weather-Tracker/1.0 (personal commodity research script)"
}


def fetch_map(url: str) -> tuple[bytes, datetime]:
    """Download a NOAA GIF and return (raw_bytes, last_modified_utc)."""
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    last_mod = resp.headers.get("Last-Modified")
    if last_mod:
        updated_dt = parsedate_to_datetime(last_mod).astimezone(timezone.utc)
    else:
        updated_dt = datetime.now(timezone.utc)

    return resp.content, updated_dt


def main():
    downloaded = {}
    latest_updated = None

    for key, url in MAPS.items():
        print(f"Downloading {key} from NOAA CPC...")
        raw_bytes, updated_dt = fetch_map(url)
        downloaded[key] = raw_bytes
        if latest_updated is None or updated_dt > latest_updated:
            latest_updated = updated_dt

    year = latest_updated.strftime("%Y")
    month = latest_updated.strftime("%m")
    date_str = latest_updated.strftime("%Y-%m-%d")
    updated_str = latest_updated.strftime("%Y-%m-%d %H:%M UTC")

    month_dir = DATA_DIR / year / month
    images_dir = month_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    meta_file = month_dir / "metadata.json"
    raw_meta = meta_file.read_text(encoding="utf-8").strip() if meta_file.exists() else ""
    records = json.loads(raw_meta) if raw_meta else {}

    if date_str in records:
        print(f"Outlook for {date_str} ({updated_str}) already exists. Skipping.")
        return

    rel_paths = {}
    for key, raw_bytes in downloaded.items():
        filename = f"{date_str}_{key}.gif"
        (images_dir / filename).write_bytes(raw_bytes)
        rel_paths[key] = f"images/{filename}"

    records[date_str] = {
        "updated_utc": updated_str,
        "img_610": rel_paths["610temp"],
        "img_814": rel_paths["814temp"],
        "ng_remarks": "",
    }

    meta_file.write_text(json.dumps(records, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Success! Archived {date_str} outlooks in {month_dir}. Run 'python build_site.py' to update HTML.")


if __name__ == "__main__":
    main()