import calendar
import argparse
import html
import json
import os

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

# --- Configuration ---
WNGSR_URL = "https://ir.eia.gov/ngs/wngsr.json"

# Fallback name mapping in case EIA adjusts a series_id prefix in wngsr.json
WNGSR_NAME_MAP = {
    "total lower 48 states": "total",
    "lower 48 states": "total",
    "east region": "east",
    "midwest region": "midwest",
    "mountain region": "mountain",
    "pacific region": "pacific",
    "south central region": "south_central",
    "salt region": "salt",
    "salt": "salt",
    "nonsalt region": "nonsalt",
    "nonsalt": "nonsalt",
    "non-salt region": "nonsalt",
}

EIA_ENDPOINT = "https://api.eia.gov/v2/natural-gas/stor/wkly/data/"
DATA_FILE = Path("data/eia/storage.json")
OUTPUT_HTML = Path("storage/index.html")
HISTORY_YEARS = 6  # Fetch 6+ years to calculate full 5-year bands for current & prior year

TZ_ET = ZoneInfo("America/New_York")
TZ_IST = ZoneInfo("Asia/Kolkata")

# Official EIA Weekly Working Gas in Underground Storage series (Bcf)
SERIES_MAP = {
    "NW2_EPG0_SWO_R48_BCF": "total",
    "NW2_EPG0_SWO_R31_BCF": "east",
    "NW2_EPG0_SWO_R32_BCF": "midwest",
    "NW2_EPG0_SWO_R34_BCF": "mountain",
    "NW2_EPG0_SWO_R35_BCF": "pacific",
    "NW2_EPG0_SWO_R33_BCF": "south_central",
    "NW2_EPG0_SSO_R33_BCF": "salt",
    "NW2_EPG0_SNO_R33_BCF": "nonsalt",
}

REGION_LABELS = [
    ("east", "East"),
    ("midwest", "Midwest"),
    ("mountain", "Mountain"),
    ("pacific", "Pacific"),
    ("south_central", "South Central"),
    ("salt", "  ↳ Salt"),
    ("nonsalt", "  ↳ Nonsalt"),
    ("total", "Lower 48 Total"),
]

HEADERS = {
    "User-Agent": "NG-Weather-Tracker/1.0 (personal commodity research script)"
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


def fetch_eia_series(api_key: str, start_date: str) -> dict[str, dict[str, int]]:
    """Query EIA API v2 via X-Params header with pagination and return {period: {region: bcf}}."""
    by_period: dict[str, dict[str, int]] = {}
    offset = 0
    page_size = 5000

    while True:
        x_params = {
            "frequency": "weekly",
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
            EIA_ENDPOINT,
            params={"api_key": api_key},
            headers=req_headers,
            timeout=30,
        )
        if not resp.ok:
            raise RuntimeError(
                f"EIA API returned HTTP {resp.status_code}: {resp.text[:500]}"
            )

        payload = resp.json()
        if "error" in payload:
            raise RuntimeError(f"EIA API error: {payload['error']}")

        response_block = payload.get("response", {})
        rows = response_block.get("data", [])
        total_rows = int(response_block.get("total", len(rows)))

        for row in rows:
            period = row.get("period")
            series_id = row.get("series")
            raw_val = row.get("value")
            if not period or series_id not in SERIES_MAP or raw_val in (None, ""):
                continue
            region_key = SERIES_MAP[series_id]
            by_period.setdefault(period, {})[region_key] = int(round(float(raw_val)))

        offset += len(rows)
        if not rows or offset >= total_rows:
            break

    return by_period

def _normalize_period(raw_date: str) -> str:
    """Convert YYYYMMDD or YYYY-MM-DD strings into strict ISO YYYY-MM-DD."""
    s = str(raw_date).strip()
    if len(s) == 8 and s.isdigit():
        s = f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    date.fromisoformat(s)  # Validate date format
    return s


def _resolve_wngsr_region(series_obj: dict) -> str | None:
    """Map a wngsr.json series entry to our internal region key."""
    raw_id = (series_obj.get("series_id") or "").upper()
    for token in raw_id.split("."):
        if token in SERIES_MAP:
            return SERIES_MAP[token]

    raw_name = (series_obj.get("name") or "").strip().lower()
    return WNGSR_NAME_MAP.get(raw_name)


def fetch_wngsr_latest() -> dict[str, dict[str, int]]:
    """Fetch the latest headline report (current + prior week) from ir.eia.gov/ngs/wngsr.json."""
    resp = requests.get(WNGSR_URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()

    # utf-8-sig strips any leading UTF-8 BOM before JSON parsing
    payload = json.loads(resp.content.decode("utf-8-sig"))
    by_period: dict[str, dict[str, int]] = {}

    for series_obj in payload.get("series", []):
        region_key = _resolve_wngsr_region(series_obj)
        if not region_key:
            continue

        # Only read the first two observations (current week + prior week revision).
        # Index 2 in wngsr.json is EIA's interpolated exact year-ago date (often a Thursday),
        # which we skip so it never creates duplicate non-Friday rows in storage.json.
        for pair in (series_obj.get("data") or [])[:2]:
            if not isinstance(pair, list) or len(pair) < 2 or pair[1] in (None, ""):
                continue
            period = _normalize_period(pair[0])
            by_period.setdefault(period, {})[region_key] = int(round(float(pair[1])))

    return by_period


def merge_weeks(
    weeks: dict[str, dict], incoming: dict[str, dict[str, int]]
) -> tuple[int, int]:
    """Merge incoming period->region data into weeks while preserving ng_remarks."""
    new_weeks = 0
    revised_weeks = 0

    for period, values in incoming.items():
        existing = weeks.get(period)
        if existing is None:
            weeks[period] = {**values, "ng_remarks": ""}
            new_weeks += 1
        else:
            merged = {**existing, **values}
            merged.setdefault("ng_remarks", "")
            if merged != existing:
                weeks[period] = merged
                revised_weeks += 1

    return new_weeks, revised_weeks

def load_existing_data() -> dict:
    """Load existing data/eia/storage.json safely."""
    if not DATA_FILE.exists():
        return {"fetched_utc": "", "weeks": {}}
    raw = DATA_FILE.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {"fetched_utc": "", "weeks": {}}


def find_same_week_date(
    target: date, target_year: int, available_dates: dict[int, list[date]]
) -> date | None:
    """Find the closest report Friday in target_year matching target's month/day (within +-4 days)."""
    candidates = available_dates.get(target_year, [])
    if not candidates:
        return None
    max_day = calendar.monthrange(target_year, target.month)[1]
    anchor = date(target_year, target.month, min(target.day, max_day))
    closest = min(candidates, key=lambda d: abs((d - anchor).days))
    return closest if abs((closest - anchor).days) <= 4 else None


def compute_analytics(weeks: dict[str, dict]) -> dict:
    """Compute weekly net changes, YoY comparisons, 5-year bands, and chart series."""
    sorted_periods = sorted(p for p, rec in weeks.items() if "total" in rec)
    if not sorted_periods:
        raise SystemExit("No EIA storage records found to render.")

    dates_by_year: dict[int, list[date]] = {}
    parsed_dates: dict[str, date] = {}
    for p in sorted_periods:
        d = date.fromisoformat(p)
        parsed_dates[p] = d
        dates_by_year.setdefault(d.year, []).append(d)

    # Enrich each week with weekly net change, YoY, and 5-year stats for Lower 48
    enriched: dict[str, dict] = {}
    for idx, p in enumerate(sorted_periods):
        rec = weeks[p]
        d = parsed_dates[p]
        prev_rec = weeks[sorted_periods[idx - 1]] if idx > 0 else None

        net_change = (
            rec["total"] - prev_rec["total"]
            if prev_rec and "total" in prev_rec
            else None
        )

        # Year-ago match
        ya_date = find_same_week_date(d, d.year - 1, dates_by_year)
        ya_total = weeks[ya_date.isoformat()]["total"] if ya_date else None
        vs_ya = rec["total"] - ya_total if ya_total is not None else None
        vs_ya_pct = (vs_ya / ya_total * 100) if (vs_ya is not None and ya_total) else None

        # 5-year historical window (previous 5 calendar years)
        five_yr_totals = []
        five_yr_flows = []
        for yr in range(d.year - 5, d.year):
            m_date = find_same_week_date(d, yr, dates_by_year)
            if not m_date:
                continue
            m_str = m_date.isoformat()
            if "total" in weeks[m_str]:
                five_yr_totals.append(weeks[m_str]["total"])
            # Prior week flow for that historical year
            m_prev_str = (m_date - timedelta(days=7)).isoformat()
            if m_prev_str in weeks and "total" in weeks[m_prev_str] and "total" in weeks[m_str]:
                five_yr_flows.append(weeks[m_str]["total"] - weeks[m_prev_str]["total"])

        avg_5yr = round(sum(five_yr_totals) / len(five_yr_totals)) if five_yr_totals else None
        min_5yr = min(five_yr_totals) if five_yr_totals else None
        max_5yr = max(five_yr_totals) if five_yr_totals else None
        vs_5yr = rec["total"] - avg_5yr if avg_5yr is not None else None
        vs_5yr_pct = (vs_5yr / avg_5yr * 100) if (vs_5yr is not None and avg_5yr) else None
        avg_5yr_flow = round(sum(five_yr_flows) / len(five_yr_flows)) if five_yr_flows else None

        enriched[p] = {
            **rec,
            "period": p,
            "net_change": net_change,
            "ya_total": ya_total,
            "vs_ya": vs_ya,
            "vs_ya_pct": vs_ya_pct,
            "avg_5yr": avg_5yr,
            "min_5yr": min_5yr,
            "max_5yr": max_5yr,
            "vs_5yr": vs_5yr,
            "vs_5yr_pct": vs_5yr_pct,
            "avg_5yr_flow": avg_5yr_flow,
        }

    latest_period = sorted_periods[-1]
    latest_date = parsed_dates[latest_period]
    current_year = latest_date.year
    prior_year = current_year - 1

    # Regional breakdown table for the latest week
    latest_rec = weeks[latest_period]
    prev_latest_rec = weeks[sorted_periods[-2]] if len(sorted_periods) >= 2 else {}
    ya_latest_date = find_same_week_date(latest_date, prior_year, dates_by_year)
    ya_latest_rec = weeks[ya_latest_date.isoformat()] if ya_latest_date else {}

    regional_rows = []
    for key, label in REGION_LABELS:
        curr_val = latest_rec.get(key)
        prev_val = prev_latest_rec.get(key)
        chg = (curr_val - prev_val) if (curr_val is not None and prev_val is not None) else None
        ya_val = ya_latest_rec.get(key)

        hist_vals = []
        for yr in range(current_year - 5, current_year):
            m_date = find_same_week_date(latest_date, yr, dates_by_year)
            if m_date and key in weeks[m_date.isoformat()]:
                hist_vals.append(weeks[m_date.isoformat()][key])
        avg5 = round(sum(hist_vals) / len(hist_vals)) if hist_vals else None
        diff5 = (curr_val - avg5) if (curr_val is not None and avg5 is not None) else None
        pct5 = (diff5 / avg5 * 100) if (diff5 is not None and avg5) else None

        regional_rows.append(
            {
                "key": key,
                "label": label,
                "current": curr_val,
                "prior": prev_val,
                "change": chg,
                "year_ago": ya_val,
                "avg_5yr": avg5,
                "diff_5yr": diff5,
                "pct_5yr": pct5,
            }
        )

    # Seasonal 52-week chart using current_year Fridays (extends through Dec for full band)
    first_jan = date(current_year, 1, 1)
    days_to_fri = (4 - first_jan.weekday()) % 7  # Friday == 4
    first_friday = first_jan + timedelta(days=days_to_fri)
    year_fridays = []
    d_cursor = first_friday
    while d_cursor.year == current_year:
        year_fridays.append(d_cursor)
        d_cursor += timedelta(days=7)

    seasonal_chart = {
        "current_year": current_year,
        "prior_year": prior_year,
        "band_label": f"{current_year - 5}–{prior_year}",
        "labels": [],
        "current": [],
        "prior": [],
        "avg_5yr": [],
        "min_5yr": [],
        "max_5yr": [],
    }
    for fri in year_fridays:
        f_str = fri.isoformat()
        seasonal_chart["labels"].append(fri.strftime("%b %d"))
        seasonal_chart["current"].append(
            weeks[f_str]["total"] if f_str in weeks and "total" in weeks[f_str] else None
        )
        p_match = find_same_week_date(fri, prior_year, dates_by_year)
        seasonal_chart["prior"].append(
            weeks[p_match.isoformat()]["total"] if p_match else None
        )
        band_vals = []
        for yr in range(current_year - 5, current_year):
            m_date = find_same_week_date(fri, yr, dates_by_year)
            if m_date and "total" in weeks[m_date.isoformat()]:
                band_vals.append(weeks[m_date.isoformat()]["total"])
        seasonal_chart["avg_5yr"].append(
            round(sum(band_vals) / len(band_vals)) if band_vals else None
        )
        seasonal_chart["min_5yr"].append(min(band_vals) if band_vals else None)
        seasonal_chart["max_5yr"].append(max(band_vals) if band_vals else None)

    # Weekly flows chart (last 52 weeks, chronological)
    last_52 = sorted_periods[-52:]
    flow_chart = {
        "labels": [parsed_dates[p].strftime("%b %d '%y") for p in last_52],
        "flows": [enriched[p]["net_change"] for p in last_52],
        "avg_5yr_flows": [enriched[p]["avg_5yr_flow"] for p in last_52],
    }

    return {
        "latest": enriched[latest_period],
        "prior_period": sorted_periods[-2] if len(sorted_periods) >= 2 else "",
        "regional_rows": regional_rows,
        "recent_weeks": [enriched[p] for p in reversed(last_52)],
        "seasonal_chart": seasonal_chart,
        "flow_chart": flow_chart,
    }


def fmt_int(val: int | None, signed: bool = False) -> str:
    if val is None:
        return "—"
    return f"{val:+,}" if signed else f"{val:,}"


def fmt_pct(val: float | None) -> str:
    if val is None:
        return "—"
    return f"{val:+.1f}%"


def delta_class(val: int | float | None) -> str:
    if val is None or val == 0:
        return "neutral"
    return "pos" if val > 0 else "neg"


def format_sync_times(fetched_utc: str) -> str:
    if not fetched_utc:
        return "—"
    try:
        dt_utc = datetime.strptime(fetched_utc, "%Y-%m-%d %H:%M UTC").replace(
            tzinfo=timezone.utc
        )
        dt_et = dt_utc.astimezone(TZ_ET)
        dt_ist = dt_utc.astimezone(TZ_IST)
        et_name = dt_et.tzname() or "ET"
        return (
            f"{dt_et.strftime('%Y-%m-%d %H:%M')} {et_name} &middot; "
            f"{dt_ist.strftime('%Y-%m-%d %H:%M')} IST &middot; "
            f"{dt_utc.strftime('%H:%M')} UTC"
        )
    except ValueError:
        return html.escape(fetched_utc)


def render_storage_html(analytics: dict, fetched_utc: str) -> str:
    """Build the static interactive EIA Natural Gas Storage Dashboard."""
    latest = analytics["latest"]
    prior_period = analytics["prior_period"]
    seasonal = analytics["seasonal_chart"]
    flow = analytics["flow_chart"]

    # Regional table rows
    reg_html_rows = []
    for r in analytics["regional_rows"]:
        row_cls = "total-row" if r["key"] == "total" else ("sub-row" if r["key"] in ("salt", "nonsalt") else "")
        reg_html_rows.append(
            f"""        <tr class="{row_cls}">
          <td class="left">{html.escape(r['label'])}</td>
          <td>{fmt_int(r['current'])}</td>
          <td>{fmt_int(r['prior'])}</td>
          <td class="{delta_class(r['change'])}">{fmt_int(r['change'], signed=True)}</td>
          <td>{fmt_int(r['year_ago'])}</td>
          <td>{fmt_int(r['avg_5yr'])}</td>
          <td class="{delta_class(r['diff_5yr'])}">{fmt_int(r['diff_5yr'], signed=True)} ({fmt_pct(r['pct_5yr'])})</td>
        </tr>"""
        )

    # Historical 52-week table rows
    hist_html_rows = []
    for w in analytics["recent_weeks"]:
        remarks = html.escape(w.get("ng_remarks", ""))
        hist_html_rows.append(
            f"""        <tr id="{w['period']}">
          <td class="left strong">{w['period']}</td>
          <td class="strong">{fmt_int(w['total'])}</td>
          <td class="{delta_class(w['net_change'])} strong">{fmt_int(w['net_change'], signed=True)}</td>
          <td>{fmt_int(w['avg_5yr_flow'], signed=True)}</td>
          <td class="{delta_class(w['vs_ya'])}">{fmt_int(w['vs_ya'], signed=True)} ({fmt_pct(w['vs_ya_pct'])})</td>
          <td class="{delta_class(w['vs_5yr'])}">{fmt_int(w['vs_5yr'], signed=True)} ({fmt_pct(w['vs_5yr_pct'])})</td>
          <td>{fmt_int(w.get('east'))}</td>
          <td>{fmt_int(w.get('midwest'))}</td>
          <td>{fmt_int(w.get('south_central'))}</td>
          <td class="remarks-col">{remarks}</td>
        </tr>"""
        )

    seasonal_json = json.dumps(seasonal)
    flow_json = json.dumps(flow)
    sync_display = format_sync_times(fetched_utc)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>EIA US Natural Gas Storage Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4/dist/chart.umd.min.js"></script>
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
    header {{
      background: var(--card);
      border-bottom: 1px solid var(--border);
      padding: 16px 24px;
      position: sticky;
      top: 0;
      z-index: 10;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.05);
    }}
    .header-inner {{
      max-width: 1440px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
    }}
    h1 {{ margin: 0; font-size: 1.25rem; color: var(--accent); }}
    .sub-meta {{ font-size: 0.8rem; color: var(--muted); margin-top: 4px; }}
    .nav-link {{
      font-size: 0.9rem;
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
      padding: 6px 12px;
      background: #eef3f8;
      border-radius: 6px;
    }}
    .nav-link:hover {{ background: var(--accent); color: #fff; }}
    main {{
      max-width: 1440px;
      margin: 0 auto;
      padding: 20px 24px 48px;
      display: flex;
      flex-direction: column;
      gap: 24px;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 16px;
    }}
    .kpi-card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 16px 18px;
    }}
    .kpi-label {{
      font-size: 0.8rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      font-weight: 600;
    }}
    .kpi-value {{
      font-size: 1.75rem;
      font-weight: 700;
      margin: 6px 0 4px;
      font-variant-numeric: tabular-nums;
    }}
    .kpi-sub {{ font-size: 0.84rem; color: var(--muted); }}
    .charts-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(460px, 1fr));
      gap: 20px;
    }}
    .panel {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 18px 20px;
    }}
    .panel h2 {{
      margin: 0 0 4px;
      font-size: 1.05rem;
      color: var(--accent);
    }}
    .panel-note {{
      font-size: 0.82rem;
      color: var(--muted);
      margin: 0 0 14px;
    }}
    .chart-wrap {{
      position: relative;
      height: 330px;
      width: 100%;
    }}
    .table-wrap {{ overflow-x: auto; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.88rem;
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
      padding: 9px 12px;
      text-align: right;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }}
    tr:hover td {{ background: #f8fafc; }}
    tr.total-row td {{
      font-weight: 700;
      background: #eef3f8;
      border-top: 2px solid var(--accent);
    }}
    tr.sub-row td {{ color: var(--muted); font-size: 0.84rem; }}
    .strong {{ font-weight: 600; }}
    .pos {{ color: var(--pos); }}
    .neg {{ color: var(--neg); }}
    .neutral {{ color: var(--muted); }}
    .remarks-col {{
      text-align: left;
      white-space: pre-wrap;
      min-width: 220px;
      line-height: 1.45;
    }}
    @media (max-width: 600px) {{
      .charts-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <div>
        <h1>EIA Weekly Natural Gas Storage (Lower 48)</h1>
        <div class="sub-meta">
          Report Week Ending <strong>{latest['period']}</strong> &middot; Last Synced: {sync_display}
        </div>
      </div>
      <a class="nav-link" href="../index.html">&larr; Back to NG Hub</a>
    </div>
  </header>

  <main>
    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Working Gas in Storage</div>
        <div class="kpi-value">{fmt_int(latest['total'])} Bcf</div>
        <div class="kpi-sub">Week ending {latest['period']} (EIA-912)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Weekly Net Change</div>
        <div class="kpi-value {delta_class(latest['net_change'])}">{fmt_int(latest['net_change'], signed=True)} Bcf</div>
        <div class="kpi-sub">5-Yr avg flow same week: {fmt_int(latest['avg_5yr_flow'], signed=True)} Bcf</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">vs. Year Ago</div>
        <div class="kpi-value {delta_class(latest['vs_ya'])}">{fmt_int(latest['vs_ya'], signed=True)} Bcf</div>
        <div class="kpi-sub">{fmt_pct(latest['vs_ya_pct'])} (Prior year: {fmt_int(latest['ya_total'])} Bcf)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">vs. 5-Year Average</div>
        <div class="kpi-value {delta_class(latest['vs_5yr'])}">{fmt_int(latest['vs_5yr'], signed=True)} Bcf</div>
        <div class="kpi-sub">{fmt_pct(latest['vs_5yr_pct'])} (5-Yr avg: {fmt_int(latest['avg_5yr'])} Bcf)</div>
      </div>
    </section>

    <section class="charts-grid">
      <div class="panel">
        <h2>5-Year Seasonal Storage Band (Bcf)</h2>
        <p class="panel-note">
          {seasonal['current_year']} working gas vs. {seasonal['prior_year']} and the {seasonal['band_label']} min–max range &amp; average.
        </p>
        <div class="chart-wrap">
          <canvas id="seasonalChart"></canvas>
        </div>
      </div>

      <div class="panel">
        <h2>Weekly Net Injections &amp; Withdrawals (Last 52 Weeks)</h2>
        <p class="panel-note">
          Green = Injection (build) &middot; Red = Withdrawal (draw) &middot; Dashed line = 5-year average weekly flow.
        </p>
        <div class="chart-wrap">
          <canvas id="flowChart"></canvas>
        </div>
      </div>
    </section>

    <section class="panel">
      <h2>Regional Breakdown &mdash; Week Ending {latest['period']} (Bcf)</h2>
      <p class="panel-note">
        Comparing {latest['period']} against prior week ({prior_period}), year-ago, and 5-year average.
        South Central Salt caverns cycle fastest during extreme weather swings.
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="left">EIA Region</th>
              <th>{latest['period']}</th>
              <th>{prior_period}</th>
              <th>Net Change</th>
              <th>Year Ago</th>
              <th>5-Yr Avg</th>
              <th>vs. 5-Yr Avg</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(reg_html_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <h2>52-Week Storage History (Lower 48, Bcf)</h2>
      <p class="panel-note">
        Source: U.S. Energy Information Administration (EIA API v2). Surplus (+) tends to weigh on NG prices; deficit (&minus;) signals tighter supply.
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="left">Week Ending</th>
              <th>Total (Bcf)</th>
              <th>Weekly Flow</th>
              <th>5-Yr Avg Flow</th>
              <th>vs. Year Ago</th>
              <th>vs. 5-Yr Avg</th>
              <th>East</th>
              <th>Midwest</th>
              <th>South Central</th>
              <th class="left">NG Storage Remarks</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(hist_html_rows)}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <script>
    const seasonalData = {seasonal_json};
    const flowData = {flow_json};

    new Chart(document.getElementById("seasonalChart"), {{
      type: "line",
      data: {{
        labels: seasonalData.labels,
        datasets: [
          {{
            label: "5-Yr Min",
            data: seasonalData.min_5yr,
            borderColor: "transparent",
            pointRadius: 0,
            fill: false,
            tension: 0.25
          }},
          {{
            label: "5-Yr Range (" + seasonalData.band_label + ")",
            data: seasonalData.max_5yr,
            borderColor: "rgba(148, 163, 184, 0.45)",
            borderWidth: 1,
            backgroundColor: "rgba(148, 163, 184, 0.24)",
            pointRadius: 0,
            fill: "-1",
            tension: 0.25
          }},
          {{
            label: "5-Yr Average",
            data: seasonalData.avg_5yr,
            borderColor: "#475569",
            borderWidth: 2,
            borderDash: [5, 5],
            pointRadius: 0,
            fill: false,
            tension: 0.25
          }},
          {{
            label: String(seasonalData.prior_year),
            data: seasonalData.prior,
            borderColor: "#93c5fd",
            borderWidth: 2,
            pointRadius: 0,
            fill: false,
            tension: 0.25
          }},
          {{
            label: String(seasonalData.current_year),
            data: seasonalData.current,
            borderColor: "#1f4e78",
            backgroundColor: "#1f4e78",
            borderWidth: 3,
            pointRadius: 2,
            pointHoverRadius: 5,
            fill: false,
            tension: 0.25
          }}
        ]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        plugins: {{
          legend: {{
            labels: {{
              filter: (item) => item.text !== "5-Yr Min"
            }}
          }}
        }},
        scales: {{
          y: {{
            title: {{ display: true, text: "Working Gas (Bcf)" }},
            grid: {{ color: "#e5e7eb" }}
          }},
          x: {{
            ticks: {{ maxTicksLimit: 12 }},
            grid: {{ display: false }}
          }}
        }}
      }}
    }});

    new Chart(document.getElementById("flowChart"), {{
      type: "bar",
      data: {{
        labels: flowData.labels,
        datasets: [
          {{
            type: "bar",
            label: "Actual Weekly Flow (Bcf)",
            data: flowData.flows,
            backgroundColor: flowData.flows.map((v) =>
              v === null ? "#cbd5e1" : v >= 0 ? "rgba(26, 127, 55, 0.72)" : "rgba(207, 34, 46, 0.72)"
            ),
            borderRadius: 2
          }},
          {{
            type: "line",
            label: "5-Yr Avg Flow (Bcf)",
            data: flowData.avg_5yr_flows,
            borderColor: "#1f4e78",
            borderWidth: 2,
            borderDash: [4, 4],
            pointRadius: 0,
            tension: 0.25
          }}
        ]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        scales: {{
          y: {{
            title: {{ display: true, text: "Net Change (Bcf)" }},
            grid: {{ color: "#e5e7eb" }}
          }},
          x: {{
            ticks: {{ maxTicksLimit: 12 }},
            grid: {{ display: false }}
          }}
        }}
      }}
    }});
  </script>
</body>
</html>
"""


def main(rebuild_only: bool = False, fast_only: bool = False):
    store = load_existing_data()
    weeks = store.setdefault("weeks", {})

    if not rebuild_only:
        if fast_only and not weeks:
            raise SystemExit(
                "No existing history in data/eia/storage.json. "
                "Run without --fast once first to seed the 6-year history."
            )

        combined: dict[str, dict[str, int]] = {}
        sources_used: list[str] = []

        if not fast_only:
            api_key = load_api_key()
            start_year = datetime.now(timezone.utc).year - HISTORY_YEARS
            start_date = f"{start_year}-01-01"
            print(f"Fetching EIA API v2 history since {start_date}...")
            combined = fetch_eia_series(api_key, start_date)
            sources_used.append("EIA API v2")

        print("Fetching latest headline release from ir.eia.gov/ngs/wngsr.json...")
        try:
            wngsr_latest = fetch_wngsr_latest()
            for period, values in wngsr_latest.items():
                combined.setdefault(period, {}).update(values)
            sources_used.append("wngsr.json")
        except (requests.RequestException, ValueError) as exc:
            if fast_only:
                raise
            print(f"Warning: wngsr.json fetch failed ({exc}); using API v2 data only.")

        new_weeks, revised_weeks = merge_weeks(weeks, combined)
        if new_weeks == 0 and revised_weeks == 0 and OUTPUT_HTML.exists():
            print("No new or revised EIA storage data. Skipping.")
            return

        store["fetched_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        store["last_source"] = " + ".join(sources_used)
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        DATA_FILE.write_text(json.dumps(store, indent=2, sort_keys=True), encoding="utf-8")
        print(
            f"Saved {len(weeks)} weekly records "
            f"({new_weeks} new, {revised_weeks} revised via {store['last_source']}) to {DATA_FILE}."
        )

    analytics = compute_analytics(weeks)
    OUTPUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_HTML.write_text(
        render_storage_html(analytics, store.get("fetched_utc", "")),
        encoding="utf-8",
    )
    print(f"Generated {OUTPUT_HTML} (latest week ending {analytics['latest']['period']}).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch EIA Natural Gas Storage data and build dashboard.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--fast",
        action="store_true",
        help="Query only ir.eia.gov/ngs/wngsr.json for instant release-time updates (no API key needed).",
    )
    mode.add_argument(
        "--rebuild",
        action="store_true",
        help="Regenerate storage/index.html from local data/eia/storage.json without network calls.",
    )
    args = parser.parse_args()
    main(rebuild_only=args.rebuild, fast_only=args.fast)