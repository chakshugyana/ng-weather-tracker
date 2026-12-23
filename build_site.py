import calendar
import html
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# --- Configuration ---
DATA_DIR = Path("data")
ROOT_INDEX = Path("index.html")
NEWEST_FIRST = True  # Set to False for chronological (day 01 -> 31) order in monthly NOAA tables

TZ_ET = ZoneInfo("America/New_York")
TZ_IST = ZoneInfo("Asia/Kolkata")


def _load_json_safe(path: Path) -> dict:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {}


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
    """Build a static monthly NOAA HTML report with multi-TZ dates, 2 map cells, and NG remarks."""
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
      <a class="back-link" href="../../../index.html">&larr; Back to NG Hub</a>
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


def build_noaa_pages() -> int:
    """Regenerate every data/YYYY/MM/index.html from its metadata.json."""
    rebuilt = 0
    for meta_file in sorted(DATA_DIR.glob("*/*/metadata.json")):
        month_dir = meta_file.parent
        year = month_dir.parent.name
        month = month_dir.name
        if not (year.isdigit() and month.isdigit()):
            continue

        records = _load_json_safe(meta_file)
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

    return rebuilt


def build_storage_page():
    """Regenerate storage/index.html from local data/eia/storage.json without network calls."""
    if not (DATA_DIR / "eia" / "storage.json").exists():
        return
    try:
        import fetch_eia_storage

        fetch_eia_storage.main(rebuild_only=True)
    except ImportError:
        pass

def build_market_page():
    """Regenerate market/index.html from local EIA price & STEO JSON files."""
    try:
        import build_market

        build_market.build_market_page()
    except ImportError:
        pass

def _format_et_ist_times(release_iso: str, time_et: str) -> tuple[str, str]:
    """Convert an ET release date + 'HH:MM' into ('12:00 PM EST', '10:30 PM IST')."""
    rel_date = date.fromisoformat(release_iso)
    hh, mm = (int(part) for part in time_et.split(":"))
    dt_et = datetime(rel_date.year, rel_date.month, rel_date.day, hh, mm, tzinfo=TZ_ET)
    dt_ist = dt_et.astimezone(TZ_IST)

    et_label = f"{dt_et.strftime('%I:%M %p').lstrip('0')} {dt_et.tzname() or 'ET'}"
    ist_str = f"{dt_ist.strftime('%I:%M %p').lstrip('0')} IST"
    if dt_ist.date() != dt_et.date():
        ist_str += f" ({dt_ist.strftime('%b %d')})"
    return et_label, ist_str


def _resolve_release_slot(
    week_ending: date,
    overrides_by_week: dict[str, dict],
    live_next_date: str | None = None,
    live_notice_time: str | None = None,
) -> dict:
    """Determine exact release date, ET time, and holiday reason for a report week-ending Friday."""
    week_iso = week_ending.isoformat()
    if week_iso in overrides_by_week:
        ov = overrides_by_week[week_iso]
        return {
            "release_date": ov["release_date"],
            "time_et": ov["time_et"],
            "holiday": ov.get("holiday", ""),
            "is_shifted": True,
        }

    default_thu = week_ending + timedelta(days=6)
    if live_next_date:
        live_dt = date.fromisoformat(live_next_date)
        if abs((live_dt - default_thu).days) <= 4:
            is_shifted = live_dt != default_thu or (live_notice_time is not None)
            return {
                "release_date": live_next_date,
                "time_et": live_notice_time or "10:30",
                "holiday": "Holiday-adjusted schedule" if is_shifted else "",
                "is_shifted": is_shifted,
            }

    return {
        "release_date": default_thu.isoformat(),
        "time_et": "10:30",
        "holiday": "",
        "is_shifted": False,
    }


def _fmt_flow(val: int | None) -> str:
    return "—" if val is None else f"{val:+,} Bcf"


def _flow_cls(val: int | None) -> str:
    if val is None or val == 0:
        return "neutral"
    return "pos" if val > 0 else "neg"


def _build_eia_calendar_section() -> str:
    """Build the EIA Release Calendar (Upcoming + Last 4 Weeks + Look-Ahead) for index.html."""
    storage_data = _load_json_safe(DATA_DIR / "eia" / "storage.json")
    schedule_data = _load_json_safe(DATA_DIR / "eia" / "schedule.json")
    weeks = storage_data.get("weeks", {})

    sorted_weeks = sorted(p for p, rec in weeks.items() if "total" in rec)
    if not sorted_weeks:
        return ""

    overrides = schedule_data.get("holiday_overrides", [])
    overrides_by_week = {ov["week_ending"]: ov for ov in overrides if "week_ending" in ov}
    forecasts = schedule_data.get("forecasts", {})
    live_next_date = schedule_data.get("next_release_date")
    live_notice_time = schedule_data.get("notice_time_et")
    notice_text = schedule_data.get("notice", "")

    flows: dict[str, int | None] = {}
    for idx, p in enumerate(sorted_weeks):
        if idx == 0:
            flows[p] = None
        else:
            flows[p] = weeks[p]["total"] - weeks[sorted_weeks[idx - 1]]["total"]

    latest_week_iso = sorted_weeks[-1]
    latest_week_dt = date.fromisoformat(latest_week_iso)
    next_week_dt = latest_week_dt + timedelta(days=7)
    next_week_iso = next_week_dt.isoformat()

    upcoming_slot = _resolve_release_slot(
        next_week_dt, overrides_by_week, live_next_date, live_notice_time
    )
    up_et, up_ist = _format_et_ist_times(upcoming_slot["release_date"], upcoming_slot["time_et"])
    up_forecast = forecasts.get(next_week_iso)
    up_previous = flows.get(latest_week_iso)
    shift_badge = (
        f'<span class="badge badge-warn">{html.escape(upcoming_slot["holiday"] or "Shifted")}</span>'
        if upcoming_slot["is_shifted"]
        else '<span class="badge badge-next">Upcoming</span>'
    )

    table_rows = [
        f"""      <tr class="upcoming-row">
        <td class="left">
          <div class="rel-date">{upcoming_slot['release_date']} {shift_badge}</div>
          <div class="sub-note">Week ending {next_week_iso}</div>
        </td>
        <td class="left">
          <div class="time-primary">{html.escape(up_ist)}</div>
          <div class="sub-note">{html.escape(up_et)}</div>
        </td>
        <td class="actual-empty" title="Populates automatically after EIA release"></td>
        <td class="strong">{_fmt_flow(up_forecast)}</td>
        <td class="{_flow_cls(up_previous)}">{_fmt_flow(up_previous)}</td>
        <td>—</td>
      </tr>"""
    ]

    last_four = list(reversed(sorted_weeks[-4:]))
    for w_iso in last_four:
        w_dt = date.fromisoformat(w_iso)
        slot = _resolve_release_slot(w_dt, overrides_by_week)
        et_str, ist_str = _format_et_ist_times(slot["release_date"], slot["time_et"])

        idx = sorted_weeks.index(w_iso)
        prev_iso = sorted_weeks[idx - 1] if idx > 0 else None
        actual_val = flows.get(w_iso)
        prev_val = flows.get(prev_iso) if prev_iso else None
        fcst_val = forecasts.get(w_iso)
        total_val = weeks[w_iso].get("total")

        table_rows.append(
            f"""      <tr>
        <td class="left">
          <div class="rel-date">{slot['release_date']}</div>
          <div class="sub-note">Week ending {w_iso}</div>
        </td>
        <td class="left">
          <div class="time-primary">{html.escape(ist_str)}</div>
          <div class="sub-note">{html.escape(et_str)}</div>
        </td>
        <td class="strong {_flow_cls(actual_val)}">{_fmt_flow(actual_val)}</td>
        <td>{_fmt_flow(fcst_val)}</td>
        <td class="{_flow_cls(prev_val)}">{_fmt_flow(prev_val)}</td>
        <td>{total_val:,} Bcf</td>
      </tr>"""
        )

    lookahead_items = []
    for step in range(1, 5):
        fut_week = next_week_dt + timedelta(days=7 * step)
        fut_slot = _resolve_release_slot(fut_week, overrides_by_week)
        f_et, f_ist = _format_et_ist_times(fut_slot["release_date"], fut_slot["time_et"])
        tag = (
            f' <span class="badge badge-warn">{html.escape(fut_slot["holiday"])}</span>'
            if fut_slot["is_shifted"]
            else ""
        )
        lookahead_items.append(
            f"<li><strong>{fut_slot['release_date']}</strong> &middot; {html.escape(f_ist)} "
            f"({html.escape(f_et)}) &mdash; WE {fut_week.isoformat()}{tag}</li>"
        )

    today_iso = datetime.now(TZ_ET).date().isoformat()
    future_holidays = [ov for ov in overrides if ov["release_date"] >= today_iso][:4]
    holiday_pills = ""
    if future_holidays:
        hol_lines = []
        for ov in future_holidays:
            h_et, h_ist = _format_et_ist_times(ov["release_date"], ov["time_et"])
            hol_lines.append(
                f"<li><strong>{ov['release_date']} ({html.escape(ov['release_day'])})</strong> &middot; "
                f"{html.escape(h_ist)} ({html.escape(h_et)}) &mdash; {html.escape(ov['holiday'])}</li>"
            )
        holiday_pills = f"""
      <div class="lookahead-box">
        <div class="lookahead-title">EIA Holiday Schedule Exceptions</div>
        <ul class="mini-list">
          {''.join(hol_lines)}
        </ul>
      </div>"""

    notice_banner = ""
    if notice_text:
        notice_banner = (
            f'<div class="notice-banner"><strong>EIA Notice:</strong> {html.escape(notice_text)}</div>'
        )

    return f"""
  <section class="card">
    <div class="section-head">
      <div>
        <h2>EIA Natural Gas Storage Calendar &amp; Recent Releases</h2>
        <p class="section-sub">Upcoming release (Actual populates post-release) + last 4 completed weeks (Lower 48 net flow, Bcf).</p>
      </div>
      <a class="cta-link" href="storage/index.html">Open Full Storage Dashboard &rarr;</a>
    </div>
    {notice_banner}
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th class="left">Release Date</th>
            <th class="left">Time (IST / ET)</th>
            <th>Actual</th>
            <th>Forecast</th>
            <th>Previous</th>
            <th>Working Gas</th>
          </tr>
        </thead>
        <tbody>
{chr(10).join(table_rows)}
        </tbody>
      </table>
    </div>
    <div class="lookahead-grid">
      <div class="lookahead-box">
        <div class="lookahead-title">Upcoming EIA Look-Ahead</div>
        <ul class="mini-list">
          {''.join(lookahead_items)}
        </ul>
      </div>{holiday_pills}
    </div>
  </section>"""

def _build_market_snapshot_section() -> str:
    """Build a compact Henry Hub Spot + STEO Supply/Demand snapshot card for index.html."""
    prices = _load_json_safe(DATA_DIR / "eia" / "prices.json").get("days", {})
    months = _load_json_safe(DATA_DIR / "eia" / "fundamentals.json").get("months", {})
    if not prices and not months:
        return ""

    spot_dates = sorted(d for d, r in prices.items() if r.get("spot") is not None)
    spot_val = f"${prices[spot_dates[-1]]['spot']:.2f}" if spot_dates else "—"
    spot_dt = spot_dates[-1] if spot_dates else "—"

    now_ym = datetime.now(TZ_ET).strftime("%Y-%m")
    actual_m = [m for m in sorted(months.keys()) if m <= now_ym]
    ref_ym = actual_m[-1] if actual_m else (max(months.keys()) if months else None)
    ref = months.get(ref_ym, {}) if ref_ym else {}

    prod = f"{ref['dry_prod']:.1f} Bcf/d" if "dry_prod" in ref else "—"
    dem = (
        f"{ref['consumption_total'] + ref['exports_total']:.1f} Bcf/d"
        if ("consumption_total" in ref and "exports_total" in ref)
        else "—"
    )
    lng = f"{ref['exports_lng']:.1f} Bcf/d" if "exports_lng" in ref else "—"

    return f"""
  <section class="card">
    <div class="section-head">
      <div>
        <h2>Henry Hub Price &amp; US Supply/Demand Fundamentals</h2>
        <p class="section-sub">EIA daily spot ({spot_dt}) &amp; STEO monthly balance ({ref_ym or '—'}).</p>
      </div>
      <a class="cta-link" href="market/index.html">Open Prices &amp; Fundamentals &rarr;</a>
    </div>
    <div class="lookahead-grid" style="margin-top:0; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));">
      <div class="lookahead-box">
        <div class="lookahead-title">Henry Hub Spot</div>
        <div style="font-size:1.35rem; font-weight:700;">{spot_val} <span style="font-size:0.8rem; font-weight:400; color:var(--muted);">/MMBtu</span></div>
      </div>
      <div class="lookahead-box">
        <div class="lookahead-title">Dry Production</div>
        <div style="font-size:1.35rem; font-weight:700;">{prod}</div>
      </div>
      <div class="lookahead-box">
        <div class="lookahead-title">Demand + Exports</div>
        <div style="font-size:1.35rem; font-weight:700;">{dem}</div>
      </div>
      <div class="lookahead-box">
        <div class="lookahead-title">LNG Exports</div>
        <div style="font-size:1.35rem; font-weight:700;">{lng}</div>
      </div>
    </div>
  </section>"""

def build_root_index():
    """Generate top-level index.html hub linking EIA Calendar/Storage and NOAA monthly archives."""
    month_pages = []
    latest_noaa_date = None
    for html_file in sorted(DATA_DIR.glob("*/*/index.html"), reverse=True):
        year = html_file.parent.parent.name
        month = html_file.parent.name
        if year.isdigit() and month.isdigit():
            month_label = f"{calendar.month_name[int(month)]} {year}"
            rel_href = f"data/{year}/{month}/index.html"
            month_pages.append(
                f'<li><a class="month-link" href="{rel_href}">{month_label} &rarr;</a></li>'
            )
            if latest_noaa_date is None:
                meta = _load_json_safe(html_file.parent / "metadata.json")
                if meta:
                    latest_noaa_date = max(meta.keys())

    items_html = "\n      ".join(month_pages) if month_pages else "<li>No reports yet.</li>"

    now_et = datetime.now(TZ_ET)
    win_start_et = now_et.replace(hour=15, minute=0, second=0, microsecond=0)
    win_end_et = now_et.replace(hour=16, minute=0, second=0, microsecond=0)
    et_abbr = win_start_et.tzname() or "ET"
    win_start_ist = win_start_et.astimezone(TZ_IST).strftime("%I:%M %p").lstrip("0")
    win_end_ist = win_end_et.astimezone(TZ_IST).strftime("%I:%M %p").lstrip("0")
    noaa_window = (
        f"Daily 3:00&ndash;4:00 PM {et_abbr} ({win_start_ist}&ndash;{win_end_ist} IST next day)"
        + (
            f" &middot; Latest archived: <strong>{latest_noaa_date}</strong>"
            if latest_noaa_date
            else ""
        )
    )
    market_snapshot_html = _build_market_snapshot_section()
    eia_calendar_html = _build_eia_calendar_section()

    ROOT_INDEX.write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>US Natural Gas Market Intelligence Hub</title>
  <style>
    :root {{
      --bg: #f6f8fa;
      --card: #ffffff;
      --border: #d0d7de;
      --accent: #1f4e78;
      --text: #1f2328;
      --muted: #57606a;
      --pos: #1a7f37;
      --neg: #cf222e;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      margin: 0;
      background: var(--bg);
      color: var(--text);
    }}
    .container {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 28px 20px 48px;
      display: flex;
      flex-direction: column;
      gap: 22px;
    }}
    h1 {{
      margin: 0;
      color: var(--accent);
      font-size: 1.5rem;
      border-bottom: 2px solid var(--accent);
      padding-bottom: 10px;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 20px;
    }}
    .section-head {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 14px;
    }}
    h2 {{ margin: 0 0 4px; font-size: 1.12rem; color: var(--accent); }}
    .section-sub {{ margin: 0; font-size: 0.85rem; color: var(--muted); }}
    .cta-link {{
      padding: 8px 14px;
      background: var(--accent);
      color: #fff;
      text-decoration: none;
      border-radius: 6px;
      font-size: 0.86rem;
      font-weight: 600;
      white-space: nowrap;
    }}
    .cta-link:hover {{ background: #163a59; }}
    .notice-banner {{
      background: #fff8c5;
      border: 1px solid #d4a72c;
      border-radius: 6px;
      padding: 10px 14px;
      font-size: 0.86rem;
      margin-bottom: 14px;
      line-height: 1.45;
    }}
    .table-wrap {{ overflow-x: auto; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.9rem;
      font-variant-numeric: tabular-nums;
    }}
    th {{
      background: var(--accent);
      color: #fff;
      padding: 10px 12px;
      text-align: right;
      font-weight: 600;
      white-space: nowrap;
    }}
    th.left, td.left {{ text-align: left; }}
    td {{
      padding: 10px 12px;
      text-align: right;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
      vertical-align: middle;
    }}
    tr.upcoming-row td {{
      background: #eef5fc;
      border-bottom: 2px solid #93c5fd;
    }}
    .rel-date {{ font-weight: 600; }}
    .time-primary {{ font-weight: 600; }}
    .sub-note {{ font-size: 0.78rem; color: var(--muted); margin-top: 2px; }}
    .actual-empty {{
      background: #ffffff;
      border-left: 1px dashed #cbd5e1;
      border-right: 1px dashed #cbd5e1;
      min-width: 90px;
    }}
    .badge {{
      display: inline-block;
      font-size: 0.72rem;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 999px;
      margin-left: 6px;
      vertical-align: middle;
    }}
    .badge-next {{ background: #dbeafe; color: #1e40af; }}
    .badge-warn {{ background: #fef3c7; color: #92400e; }}
    .strong {{ font-weight: 700; }}
    .pos {{ color: var(--pos); }}
    .neg {{ color: var(--neg); }}
    .neutral {{ color: var(--muted); }}
    .lookahead-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 14px;
      margin-top: 16px;
    }}
    .lookahead-box {{
      background: #f8fafc;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 12px 14px;
    }}
    .lookahead-title {{
      font-size: 0.82rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--accent);
      font-weight: 700;
      margin-bottom: 8px;
    }}
    .mini-list {{
      list-style: none;
      padding: 0;
      margin: 0;
      font-size: 0.84rem;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}
    .month-grid {{
      list-style: none;
      padding: 0;
      margin: 12px 0 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
      gap: 10px;
    }}
    .month-link {{
      display: block;
      padding: 12px 16px;
      background: #f6f8fa;
      border: 1px solid var(--border);
      border-radius: 6px;
      color: var(--accent);
      font-weight: 600;
      text-decoration: none;
    }}
    .month-link:hover {{ background: #eef3f8; border-color: var(--accent); }}
  </style>
</head>
<body>
  <div class="container">
    <h1>US Natural Gas Market Intelligence</h1>
    {market_snapshot_html}
    {eia_calendar_html}
    <section class="card">
      <h2>NOAA US Temperature Outlooks (6&ndash;10 &amp; 8&ndash;14 Day)</h2>
      <p class="section-sub">{noaa_window}</p>
      <ul class="month-grid">
          {items_html}
      </ul>
    </section>
  </div>
</body>
</html>
""",
        encoding="utf-8",
    )


def build_all():
    """Rebuild all monthly NOAA pages, EIA storage, market fundamentals, and the root hub."""
    noaa_count = build_noaa_pages()
    build_storage_page()
    build_market_page()
    build_root_index()
    print(
        f"Built {noaa_count} NOAA monthly page(s), storage dashboard, market dashboard, and {ROOT_INDEX}."
    )

if __name__ == "__main__":
    build_all()