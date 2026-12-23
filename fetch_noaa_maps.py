import calendar
import html
import json
import sys
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

# --- Configuration ---
DATA_DIR = Path("data")
ROOT_INDEX = Path("index.html")
NEWEST_FIRST = True  # Set to False for chronological (day 01 -> 31) order

TZ_ET = ZoneInfo("America/New_York")
TZ_IST = ZoneInfo("Asia/Kolkata")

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


def format_timestamps(updated_utc: str) -> list[tuple[str, str]]:
    """Convert stored 'YYYY-MM-DD HH:MM UTC' into (tz_label, formatted_time) pairs."""
    try:
        dt_utc = datetime.strptime(updated_utc, "%Y-%m-%d %H:%M UTC").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return [("UTC", updated_utc)]

    dt_et = dt_utc.astimezone(TZ_ET)
    dt_ist = dt_utc.astimezone(TZ_IST)

    return [
        (dt_et.tzname() or "ET", dt_et.strftime("%Y-%m-%d %H:%M")),
        ("IST", dt_ist.strftime("%Y-%m-%d %H:%M")),
        ("UTC", dt_utc.strftime("%Y-%m-%d %H:%M")),
    ]


def render_month_html(year: str, month: str, records: dict) -> str:
    """Build a static monthly HTML report with multi-TZ dates, 2 map cells, and NG remarks."""
    month_name = calendar.month_name[int(month)]
    sorted_dates = sorted(records.keys(), reverse=NEWEST_FIRST)

    nav_links = "\n        ".join(
        f'<a class="date-pill" href="#{d}">{d}</a>' for d in sorted_dates
    )

    rows = []
    for date_str in sorted_dates:
        rec = records[date_str]
        img_610 = html.escape(rec["img_610"])
        img_814 = html.escape(rec["img_814"])
        remarks = html.escape(rec.get("ng_remarks", ""))

        tz_lines = "\n            ".join(
            f'<div class="tz-row"><span class="tz-tag">{html.escape(label)}</span>'
            f'<span class="tz-val">{html.escape(val)}</span></div>'
            for label, val in format_timestamps(rec["updated_utc"])
        )

        rows.append(
            f"""      <tr id="{date_str}">
        <td class="date-col">
          <div class="date-label">{date_str}</div>
          <div class="tz-list">
            {tz_lines}
          </div>
          <a class="top-link" href="#top">&uarr; Top</a>
        </td>
        <td class="map-col">
          <a href="{img_610}" target="_blank" rel="noopener">
            <img src="{img_610}" alt="6-10 Day Temp Outlook {date_str}" loading="lazy">
          </a>
        </td>
        <td class="map-col">
          <a href="{img_814}" target="_blank" rel="noopener">
            <img src="{img_814}" alt="8-14 Day Temp Outlook {date_str}" loading="lazy">
          </a>
        </td>
        <td class="remarks-col">{remarks}</td>
      </tr>"""
        )

    rows_html = "\n".join(rows)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>US Temp Outlooks - {month_name} {year}</title>
  <style>
    :root {{
      --bg: #f6f8fa;
      --card: #ffffff;
      --border: #d0d7de;
      --accent: #1f4e78;
      --text: #1f2328;
      --muted: #57606a;
    }}
    html {{ scroll-behavior: smooth; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      margin: 0;
      background: var(--bg);
      color: var(--text);
    }}
    header {{
      position: sticky;
      top: 0;
      z-index: 10;
      background: var(--card);
      border-bottom: 1px solid var(--border);
      padding: 12px 20px;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.05);
    }}
    .header-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 10px;
    }}
    h1 {{ margin: 0; font-size: 1.2rem; color: var(--accent); }}
    .back-link {{ font-size: 0.9rem; color: var(--accent); text-decoration: none; }}
    .back-link:hover {{ text-decoration: underline; }}
    .date-nav {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .date-pill {{
      padding: 4px 10px;
      font-size: 0.85rem;
      background: #eef3f8;
      color: var(--accent);
      border-radius: 999px;
      text-decoration: none;
      font-weight: 500;
    }}
    .date-pill:hover {{ background: var(--accent); color: #fff; }}
    main {{ padding: 20px; max-width: 1650px; margin: 0 auto; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--card);
      border: 1px solid var(--border);
    }}
    th {{
      background: var(--accent);
      color: #fff;
      padding: 12px;
      text-align: center;
      font-weight: 600;
    }}
    tr {{ border-bottom: 1px solid var(--border); scroll-margin-top: 110px; }}
    tr:target {{ background: #fffbe6; }}
    td {{ padding: 12px; vertical-align: top; border-right: 1px solid var(--border); }}
    td:last-child {{ border-right: none; }}
    .date-col {{ width: 195px; text-align: left; }}
    .date-label {{
      font-weight: 700;
      font-size: 1rem;
      margin-bottom: 8px;
      text-align: center;
    }}
    .tz-list {{
      font-size: 0.78rem;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      margin-bottom: 12px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}
    .tz-row {{
      display: flex;
      justify-content: space-between;
      gap: 8px;
      padding: 2px 6px;
      background: #f6f8fa;
      border-radius: 4px;
    }}
    .tz-tag {{ font-weight: 600; color: var(--accent); }}
    .top-link {{
      display: block;
      text-align: center;
      font-size: 0.8rem;
      color: var(--accent);
      text-decoration: none;
    }}
    .map-col {{ text-align: center; width: 32%; }}
    .map-col img {{
      max-width: 100%;
      height: auto;
      border: 1px solid #e5e7eb;
      border-radius: 4px;
    }}
    .remarks-col {{
      width: 24%;
      min-width: 220px;
      text-align: left;
      font-size: 0.9rem;
      line-height: 1.5;
      white-space: pre-wrap;
    }}
  </style>
</head>
<body id="top">
  <header>
    <div class="header-top">
      <h1>NOAA US Temperature Outlooks &mdash; {month_name} {year}</h1>
      <a class="back-link" href="../../../index.html">&larr; All Months</a>
    </div>
    <nav class="date-nav" aria-label="Jump to date">
        {nav_links}
    </nav>
  </header>
  <main>
    <table>
      <thead>
        <tr>
          <th>Forecast Date</th>
          <th>6&ndash;10 Day Temp Outlook</th>
          <th>8&ndash;14 Day Temp Outlook</th>
          <th>NG Forecast Remarks</th>
        </tr>
      </thead>
      <tbody>
{rows_html}
      </tbody>
    </table>
  </main>
</body>
</html>
"""


def rebuild_root_index():
    """Generate top-level index.html hub linking EIA Storage and NOAA Weather archives."""
    month_pages = []
    for html_file in sorted(DATA_DIR.glob("*/*/index.html"), reverse=True):
        year = html_file.parent.parent.name
        month = html_file.parent.name
        if year.isdigit() and month.isdigit():
            month_label = f"{calendar.month_name[int(month)]} {year}"
            rel_href = f"data/{year}/{month}/index.html"
            month_pages.append(f'<li><a href="{rel_href}">{month_label}</a></li>')

    items_html = "\n      ".join(month_pages) if month_pages else "<li>No reports yet.</li>"

    storage_card = ""
    if Path("storage/index.html").exists():
        storage_card = """
  <h2>EIA Supply &amp; Storage</h2>
  <ul>
    <li>
      <a class="featured" href="storage/index.html">
        EIA Weekly Natural Gas Storage Dashboard &rarr;
        <span class="desc">Lower 48 working gas, 5-year seasonal band, weekly flows &amp; regional splits</span>
      </a>
    </li>
  </ul>"""

    ROOT_INDEX.write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>US Natural Gas Market Intelligence Hub</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      max-width: 680px;
      margin: 40px auto;
      padding: 0 20px;
      color: #1f2328;
    }}
    h1 {{ color: #1f4e78; border-bottom: 2px solid #1f4e78; padding-bottom: 8px; }}
    h2 {{ color: #1f4e78; font-size: 1.05rem; margin-top: 28px; margin-bottom: 10px; }}
    ul {{ list-style: none; padding: 0; margin: 0; }}
    li {{ margin: 10px 0; }}
    a {{
      display: block;
      padding: 12px 16px;
      background: #f6f8fa;
      border: 1px solid #d0d7de;
      border-radius: 6px;
      color: #1f4e78;
      font-weight: 600;
      text-decoration: none;
    }}
    a:hover {{ background: #eef3f8; }}
    a.featured {{
      background: #eef3f8;
      border-color: #1f4e78;
    }}
    .desc {{
      display: block;
      font-weight: 400;
      font-size: 0.84rem;
      color: #57606a;
      margin-top: 4px;
    }}
  </style>
</head>
<body>
  <h1>US Natural Gas Market Intelligence</h1>
  {storage_card}
  <h2>NOAA US Temperature Outlooks (6&ndash;10 &amp; 8&ndash;14 Day)</h2>
  <ul>
      {items_html}
  </ul>
</body>
</html>
""",
        encoding="utf-8",
    )


def rebuild_all_html():
    """Ensure ng_remarks exists in every metadata.json and regenerate all HTML pages."""
    rebuilt = 0
    for meta_file in sorted(DATA_DIR.glob("*/*/metadata.json")):
        month_dir = meta_file.parent
        year = month_dir.parent.name
        month = month_dir.name
        if not (year.isdigit() and month.isdigit()):
            continue

        raw_meta = meta_file.read_text(encoding="utf-8").strip()
        records = json.loads(raw_meta) if raw_meta else {}

        changed = False
        for rec in records.values():
            if "ng_remarks" not in rec:
                rec["ng_remarks"] = ""
                changed = True

        if changed:
            meta_file.write_text(
                json.dumps(records, indent=2, sort_keys=True), encoding="utf-8"
            )

        month_html = render_month_html(year, month, records)
        (month_dir / "index.html").write_text(month_html, encoding="utf-8")
        rebuilt += 1

    rebuild_root_index()
    print(f"Rebuilt {rebuilt} monthly HTML page(s) and {ROOT_INDEX}.")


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

    month_html = render_month_html(year, month, records)
    (month_dir / "index.html").write_text(month_html, encoding="utf-8")

    rebuild_root_index()
    print(f"Success! Updated {month_dir / 'index.html'} with {date_str} outlooks.")


if __name__ == "__main__":
    if "--rebuild" in sys.argv:
        rebuild_all_html()
    else:
        main()