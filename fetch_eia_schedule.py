import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

# --- Configuration ---
EIA_STORAGE_PAGE = "https://ir.eia.gov/ngs/ngs.html"
EIA_CSV_FALLBACK = "https://ir.eia.gov/ngs/wngsr.csv"
EIA_SCHEDULE_PAGE = "https://ir.eia.gov/ngs/schedule.html"
FF_CALENDAR_URLS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
]
SCHEDULE_FILE = Path("data/eia/schedule.json")

TZ_ET = ZoneInfo("America/New_York")
HEADERS = {
    "User-Agent": "NG-Weather-Tracker/1.0 (personal commodity research script)"
}

DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}"
)


class _BlockTextParser(HTMLParser):
    """Extract visible text grouped by block-level HTML elements."""

    BLOCK_TAGS = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "section"}

    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip_depth += 1
        elif tag in self.BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag in self.BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data):
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_lines(self) -> list[str]:
        raw = "".join(self._chunks)
        return [
            re.sub(r"\s+", " ", line).strip()
            for line in raw.splitlines()
            if line.strip()
        ]


class _TableParser(HTMLParser):
    """Extract all HTML table rows as lists of cleaned cell strings."""

    def __init__(self):
        super().__init__()
        self._in_cell = False
        self._current_cell: list[str] = []
        self._current_row: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._current_row = []
        elif tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._in_cell:
            text = re.sub(r"\s+", " ", "".join(self._current_cell)).strip()
            self._current_row.append(text)
            self._in_cell = False
        elif tag == "tr" and self._current_row:
            self.rows.append(self._current_row)
            self._current_row = []

    def handle_data(self, data):
        if self._in_cell:
            self._current_cell.append(data)


def parse_us_date(text: str) -> str | None:
    """Parse 'December 23, 2026' into '2026-12-23'."""
    match = DATE_RE.search(text)
    if not match:
        return None
    return datetime.strptime(match.group(0), "%B %d, %Y").strftime("%Y-%m-%d")


def parse_time_et(text: str) -> str:
    """Normalize '12:00 p.m.', 'noon', or '10:30 a.m.' into 24-hour 'HH:MM'."""
    s = text.strip().lower()
    if "noon" in s:
        return "12:00"
    match = re.search(r"(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)", s)
    if not match:
        return "10:30"
    hour = int(match.group(1))
    minute = int(match.group(2))
    meridiem = match.group(3).replace(".", "")
    if meridiem == "pm" and hour != 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}"


def report_week_ending_for_release(release_dt: date) -> date:
    """Return the EIA report week-ending Friday (most recent Friday >= 5 days before release)."""
    cutoff = release_dt - timedelta(days=5)
    days_back = (cutoff.weekday() - 4) % 7  # Friday == 4
    return cutoff - timedelta(days=days_back)


def fetch_eia_live_header() -> dict:
    """Read Next Release date and any active holiday Notice from ir.eia.gov/ngs/ngs.html."""
    next_release_date = None
    notice = ""
    notice_time_et = None

    try:
        resp = requests.get(EIA_STORAGE_PAGE, headers=HEADERS, timeout=25)
        resp.raise_for_status()

        parser = _BlockTextParser()
        parser.feed(resp.text)
        lines = parser.get_lines()
        joined = "\n".join(lines)

        m_next = re.search(r"Next Release:\s*([^\|\n]+)", joined, re.IGNORECASE)
        if m_next:
            next_release_date = parse_us_date(m_next.group(1))

        for line in lines:
            if line.lower().startswith("notice:"):
                notice = line[len("notice:"):].strip()
                break

        if notice and re.search(r"\bnoon\b|\b12:00\s*p\.?m\.?", notice, re.IGNORECASE):
            notice_time_et = "12:00"
    except requests.RequestException as exc:
        print(f"Warning: could not fetch {EIA_STORAGE_PAGE} ({exc}); trying CSV header fallback...")

    if not next_release_date:
        try:
            csv_resp = requests.get(EIA_CSV_FALLBACK, headers=HEADERS, timeout=20)
            csv_resp.raise_for_status()
            m_csv = re.search(r"Next Release:\s*([^\"\r\n]+)", csv_resp.text, re.IGNORECASE)
            if m_csv:
                next_release_date = parse_us_date(m_csv.group(1))
        except requests.RequestException as exc:
            print(f"Warning: CSV fallback failed ({exc}). Relying on schedule.html overrides.")

    return {
        "next_release_date": next_release_date,
        "notice": notice,
        "notice_time_et": notice_time_et,
    }


def fetch_eia_holiday_overrides() -> list[dict]:
    """Parse upcoming and recent holiday alternate release dates from ir.eia.gov/ngs/schedule.html."""
    resp = requests.get(EIA_SCHEDULE_PAGE, headers=HEADERS, timeout=25)
    resp.raise_for_status()

    parser = _TableParser()
    parser.feed(resp.text)

    overrides = []
    for row in parser.rows:
        if len(row) < 4:
            continue
        iso_date = parse_us_date(row[0])
        if not iso_date:
            continue
        rel_date = date.fromisoformat(iso_date)
        week_ending = report_week_ending_for_release(rel_date).isoformat()
        overrides.append(
            {
                "release_date": iso_date,
                "release_day": row[1],
                "time_et": parse_time_et(row[2]),
                "holiday": row[3],
                "week_ending": week_ending,
            }
        )

    overrides.sort(key=lambda item: item["release_date"])
    return overrides


def _parse_bcf_number(raw: str | None) -> int | None:
    """Convert Forex Factory strings like '-100B' or '53B' into integer Bcf."""
    if not raw:
        return None
    cleaned = re.sub(r"[^0-9.\-+]", "", str(raw))
    if not cleaned or cleaned in ("-", "+"):
        return None
    try:
        return int(round(float(cleaned)))
    except ValueError:
        return None


def fetch_consensus_forecasts() -> dict[str, int]:
    """Fetch USD Natural Gas Storage consensus forecast (Bcf) from Forex Factory JSON feeds."""
    found: dict[str, int] = {}
    for url in FF_CALENDAR_URLS:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            if not resp.ok or "json" not in resp.headers.get("Content-Type", "").lower():
                continue
            events = resp.json()
        except (requests.RequestException, ValueError):
            continue

        if not isinstance(events, list):
            continue

        for ev in events:
            if not isinstance(ev, dict):
                continue
            if (ev.get("country") or "").upper() != "USD":
                continue
            title = (ev.get("title") or "").lower()
            if "natural gas storage" not in title:
                continue

            forecast_val = _parse_bcf_number(ev.get("forecast"))
            raw_dt = ev.get("date")
            if forecast_val is None or not raw_dt:
                continue

            try:
                ev_date = datetime.fromisoformat(raw_dt).astimezone(TZ_ET).date()
            except ValueError:
                continue

            week_ending = report_week_ending_for_release(ev_date).isoformat()
            found[week_ending] = forecast_val

    return found


def load_schedule() -> dict:
    if not SCHEDULE_FILE.exists():
        return {}
    raw = SCHEDULE_FILE.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {}


def save_schedule_if_changed(existing: dict, updated: dict) -> bool:
    """Write schedule.json only when meaningful schedule/forecast data actually changed."""
    compare_old = {k: v for k, v in existing.items() if k != "fetched_utc"}
    compare_new = {k: v for k, v in updated.items() if k != "fetched_utc"}
    if compare_old == compare_new and SCHEDULE_FILE.exists():
        return False

    updated["fetched_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    SCHEDULE_FILE.parent.mkdir(parents=True, exist_ok=True)
    SCHEDULE_FILE.write_text(json.dumps(updated, indent=2, sort_keys=True), encoding="utf-8")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Fetch EIA storage release calendar, holiday overrides, and consensus forecast."
    )
    parser.add_argument(
        "--set-forecast",
        nargs=2,
        metavar=("WEEK_ENDING", "BCF"),
        help="Manually record/override consensus forecast (e.g., --set-forecast 2026-12-18 -100).",
    )
    args = parser.parse_args()

    existing = load_schedule()
    forecasts = dict(existing.get("forecasts", {}))

    if args.set_forecast:
        week_str, bcf_str = args.set_forecast
        date.fromisoformat(week_str)  # Validate YYYY-MM-DD
        forecasts[week_str] = int(bcf_str)
        updated = {**existing, "forecasts": forecasts}
        save_schedule_if_changed(existing, updated)
        print(f"Saved manual forecast for week ending {week_str}: {int(bcf_str):+d} Bcf.")
        return

    print("Fetching EIA live release header and holiday schedule...")
    live_header = fetch_eia_live_header()
    overrides = fetch_eia_holiday_overrides()

    print("Checking consensus forecast feed...")
    new_forecasts = fetch_consensus_forecasts()
    if new_forecasts:
        forecasts.update(new_forecasts)
        print(f"Captured consensus forecast(s): {new_forecasts}")
    else:
        print("No new consensus forecast returned (feed may be rate-limited or not yet posted).")

    updated = {
        "next_release_date": live_header["next_release_date"],
        "notice": live_header["notice"],
        "notice_time_et": live_header["notice_time_et"],
        "holiday_overrides": overrides,
        "forecasts": forecasts,
    }

    if save_schedule_if_changed(existing, updated):
        print(
            f"Saved EIA schedule to {SCHEDULE_FILE} "
            f"(Next Release: {updated['next_release_date']}, {len(overrides)} holiday entries)."
        )
    else:
        print("EIA release schedule and forecasts unchanged. Skipping.")


if __name__ == "__main__":
    main()