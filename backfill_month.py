import calendar
import json
import time
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

from fetch_noaa_maps import (
    DATA_DIR,
    HEADERS,
    rebuild_root_index,
    render_month_html,
)

ARCHIVE_BASE = "https://www.cpc.ncep.noaa.gov/products/archives/short_range"
REQUEST_DELAY_SEC = 0.5  # Polite pause between daily requests to NOAA


def prompt_year_month() -> tuple[int, int]:
    """Prompt the user for a target month in YYYY-MM format."""
    default_ym = datetime.now(timezone.utc).strftime("%Y-%m")
    raw = input(f"Enter month to backfill (YYYY-MM) [{default_ym}]: ").strip() or default_ym
    try:
        parsed = datetime.strptime(raw, "%Y-%m")
    except ValueError:
        raise SystemExit(f"Invalid format '{raw}'. Use YYYY-MM (for example: 2026-12).")
    return parsed.year, parsed.month


def get_target_dates(year: int, month: int) -> list[date]:
    """Return every date in the month up to today (UTC)."""
    today_utc = datetime.now(timezone.utc).date()
    days_in_month = calendar.monthrange(year, month)[1]
    first_day = date(year, month, 1)

    if first_day > today_utc:
        return []

    last_day = min(date(year, month, days_in_month), today_utc)
    return [date(year, month, d) for d in range(1, last_day.day + 1)]


def load_metadata(meta_file: Path) -> dict:
    """Safely load metadata.json, treating missing or empty files as {}."""
    if not meta_file.exists():
        return {}
    raw = meta_file.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {}


def is_date_complete(date_str: str, records: dict, month_dir: Path) -> bool:
    """Check that both metadata entry and image files exist on disk."""
    if date_str not in records:
        return False
    rec = records[date_str]
    img_610 = month_dir / rec.get("img_610", "")
    img_814 = month_dir / rec.get("img_814", "")
    return img_610.is_file() and img_814.is_file()


def fetch_archive_pair(
    session: requests.Session, target_date: date
) -> tuple[dict[str, bytes], str] | None:
    """Download both archived NOAA maps for a given date. Returns None if unavailable."""
    folder = target_date.strftime("%Y/%m/%d")
    ymd = target_date.strftime("%Y%m%d")
    urls = {
        "610temp": f"{ARCHIVE_BASE}/{folder}/610temp.{ymd}.fcst.gif",
        "814temp": f"{ARCHIVE_BASE}/{folder}/814temp.{ymd}.fcst.gif",
    }

    downloaded = {}
    latest_updated = None

    for key, url in urls.items():
        resp = session.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()

        content_type = resp.headers.get("Content-Type", "").lower()
        if "image" not in content_type:
            return None

        downloaded[key] = resp.content
        last_mod = resp.headers.get("Last-Modified")
        if last_mod:
            dt = parsedate_to_datetime(last_mod).astimezone(timezone.utc)
            if latest_updated is None or dt > latest_updated:
                latest_updated = dt

    updated_str = (
        latest_updated.strftime("%Y-%m-%d %H:%M UTC")
        if latest_updated
        else f"{target_date.isoformat()} (NOAA Archive)"
    )
    return downloaded, updated_str


def main():
    year, month = prompt_year_month()
    year_str = f"{year:04d}"
    month_str = f"{month:02d}"
    month_label = f"{calendar.month_name[month]} {year}"

    target_dates = get_target_dates(year, month)
    if not target_dates:
        print(f"{month_label} is in the future. Nothing to backfill.")
        return

    month_dir = DATA_DIR / year_str / month_str
    images_dir = month_dir / "images"
    meta_file = month_dir / "metadata.json"

    records = load_metadata(meta_file)
    missing_dates = [
        d for d in target_dates if not is_date_complete(d.isoformat(), records, month_dir)
    ]

    print(f"\nMonth: {month_label} ({len(target_dates)} elapsed days)")
    print(f"Already archived: {len(target_dates) - len(missing_dates)}")
    print(f"Missing days:     {len(missing_dates)}")

    if not missing_dates:
        print("All elapsed days for this month are already up to date.")
        return

    preview = ", ".join(d.strftime("%d") for d in missing_dates)
    print(f"Missing day numbers: {preview}")

    confirm = input("\nDownload missing forecasts from NOAA archive? [Y/n]: ").strip().lower()
    if confirm not in ("", "y", "yes"):
        print("Cancelled.")
        return

    images_dir.mkdir(parents=True, exist_ok=True)
    added = 0
    unavailable = []

    session = requests.Session()
    try:
        for idx, d in enumerate(missing_dates, start=1):
            date_str = d.isoformat()
            print(f"[{idx}/{len(missing_dates)}] Fetching {date_str}...", end=" ", flush=True)

            try:
                result = fetch_archive_pair(session, d)
            except requests.RequestException as exc:
                print(f"ERROR ({exc})")
                unavailable.append(date_str)
                continue

            if result is None:
                print("not available on archive (404)")
                unavailable.append(date_str)
                continue

            downloaded, updated_str = result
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
            added += 1
            print("OK")

            if idx < len(missing_dates):
                time.sleep(REQUEST_DELAY_SEC)
    finally:
        session.close()
        # Persist progress even if interrupted partway with Ctrl+C
        if added > 0:
            meta_file.write_text(
                json.dumps(records, indent=2, sort_keys=True), encoding="utf-8"
            )
            month_html = render_month_html(year_str, month_str, records)
            (month_dir / "index.html").write_text(month_html, encoding="utf-8")
            rebuild_root_index()

    print(f"\nDone! Added {added} day(s) to {month_dir / 'index.html'}.")
    if unavailable:
        print(f"Skipped/unavailable ({len(unavailable)}): {', '.join(unavailable)}")


if __name__ == "__main__":
    main()