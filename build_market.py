import html
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# --- Configuration ---
PRICES_FILE = Path("data/eia/prices.json")
FUNDAMENTALS_FILE = Path("data/eia/fundamentals.json")
OUTPUT_HTML = Path("market/index.html")

TZ_ET = ZoneInfo("America/New_York")
TZ_IST = ZoneInfo("Asia/Kolkata")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    return json.loads(raw) if raw else {}


def _fmt_num(val: float | None, decimals: int = 2, signed: bool = False) -> str:
    if val is None:
        return "—"
    return f"{val:+,.{decimals}f}" if signed else f"{val:,.{decimals}f}"


def _delta_cls(val: float | None) -> str:
    if val is None or val == 0:
        return "neutral"
    return "pos" if val > 0 else "neg"


def _format_sync_times(fetched_utc: str) -> str:
    if not fetched_utc:
        return "—"
    try:
        dt_utc = datetime.strptime(fetched_utc, "%Y-%m-%d %H:%M UTC").replace(
            tzinfo=timezone.utc
        )
        dt_et = dt_utc.astimezone(TZ_ET)
        dt_ist = dt_utc.astimezone(TZ_IST)
        return (
            f"{dt_et.strftime('%Y-%m-%d %H:%M')} {dt_et.tzname() or 'ET'} &middot; "
            f"{dt_ist.strftime('%Y-%m-%d %H:%M')} IST"
        )
    except ValueError:
        return html.escape(fetched_utc)


def _month_label(ym: str) -> str:
    return datetime.strptime(ym, "%Y-%m").strftime("%b '%y")


def build_market_page():
    """Generate market/index.html from data/eia/prices.json and data/eia/fundamentals.json."""
    prices_store = _load_json(PRICES_FILE)
    fund_store = _load_json(FUNDAMENTALS_FILE)

    days = prices_store.get("days", {})
    months = fund_store.get("months", {})
    if not days and not months:
        return

    # --- 1. Price analytics (Daily Henry Hub Spot) ---
    spot_dates = sorted(d for d, rec in days.items() if rec.get("spot") is not None)
    latest_spot_date = spot_dates[-1] if spot_dates else "—"
    latest_spot = days[latest_spot_date]["spot"] if spot_dates else None

    recent_30 = [days[d]["spot"] for d in spot_dates[-30:]]
    sma_30 = round(sum(recent_30) / len(recent_30), 2) if recent_30 else None
    vs_sma30 = round(latest_spot - sma_30, 2) if (latest_spot is not None and sma_30 is not None) else None

    prior_5d = days[spot_dates[-6]]["spot"] if len(spot_dates) >= 6 else None
    chg_5d = round(latest_spot - prior_5d, 2) if (latest_spot is not None and prior_5d is not None) else None

    # Last ~500 trading days (~2 years) for daily spot chart + 30d SMA
    chart_spot_dates = spot_dates[-500:]
    spot_chart_labels = []
    spot_chart_vals = []
    spot_chart_sma = []
    for idx, d in enumerate(chart_spot_dates):
        spot_chart_labels.append(d)
        spot_chart_vals.append(days[d]["spot"])
        global_idx = len(spot_dates) - len(chart_spot_dates) + idx
        win = [days[x]["spot"] for x in spot_dates[max(0, global_idx - 29) : global_idx + 1]]
        spot_chart_sma.append(round(sum(win) / len(win), 3))

    # --- 2. Fundamentals analytics (EIA STEO Monthly) ---
    sorted_months = sorted(months.keys())
    now_ym = datetime.now(TZ_ET).strftime("%Y-%m")
    # Latest completed/current reference month for KPI cards
    actual_months = [m for m in sorted_months if m <= now_ym]
    ref_ym = actual_months[-1] if actual_months else (sorted_months[-1] if sorted_months else None)
    ref = months.get(ref_ym, {}) if ref_ym else {}

    # YoY comparison for ref_ym
    yoy_ym = f"{int(ref_ym[:4]) - 1}{ref_ym[4:]}" if ref_ym else None
    yoy = months.get(yoy_ym, {}) if yoy_ym else {}

    dry_prod = ref.get("dry_prod")
    dry_prod_yoy = round(dry_prod - yoy["dry_prod"], 2) if (dry_prod is not None and "dry_prod" in yoy) else None

    cons_total = ref.get("consumption_total")
    exp_total = ref.get("exports_total")
    imp_total = ref.get("imports_total")
    total_demand = round(cons_total + exp_total, 2) if (cons_total is not None and exp_total is not None) else None
    total_supply = round(dry_prod + imp_total, 2) if (dry_prod is not None and imp_total is not None) else None
    implied_bal = round(total_supply - total_demand, 2) if (total_supply is not None and total_demand is not None) else None

    lng_exp = ref.get("exports_lng")
    lng_yoy = round(lng_exp - yoy["exports_lng"], 2) if (lng_exp is not None and "exports_lng" in yoy) else None

    # Next year average LNG forecast
    next_yr = str(int(now_ym[:4]) + 1)
    next_yr_lng_vals = [
        months[m]["exports_lng"] for m in sorted_months if m.startswith(next_yr) and "exports_lng" in months[m]
    ]
    next_yr_lng_avg = round(sum(next_yr_lng_vals) / len(next_yr_lng_vals), 2) if next_yr_lng_vals else None

    # STEO monthly series for charts (from 24 months ago through end of forecast)
    if ref_ym and ref_ym in sorted_months:
        ref_idx = sorted_months.index(ref_ym)
        chart_months = sorted_months[max(0, ref_idx - 23) :]
    else:
        chart_months = sorted_months[-36:]

    forecast_start_idx = next(
        (i for i, m in enumerate(chart_months) if m > now_ym), len(chart_months)
    )

    balance_chart = {
        "labels": [_month_label(m) for m in chart_months],
        "forecast_start_idx": forecast_start_idx,
        "total_supply": [
            round(months[m].get("dry_prod", 0) + months[m].get("imports_total", 0), 2)
            if "dry_prod" in months[m]
            else None
            for m in chart_months
        ],
        "dry_prod": [months[m].get("dry_prod") for m in chart_months],
        "total_demand": [
            round(months[m].get("consumption_total", 0) + months[m].get("exports_total", 0), 2)
            if "consumption_total" in months[m]
            else None
            for m in chart_months
        ],
        "hh_steo_price": [months[m].get("hh_steo_price") for m in chart_months],
        # Sector & LNG demand breakdown
        "cons_power": [months[m].get("cons_power") for m in chart_months],
        "cons_industrial": [months[m].get("cons_industrial") for m in chart_months],
        "cons_residential": [months[m].get("cons_residential") for m in chart_months],
        "cons_commercial": [months[m].get("cons_commercial") for m in chart_months],
        "exports_lng": [months[m].get("exports_lng") for m in chart_months],
        # Producing basins
        "basin_appalachia": [months[m].get("basin_appalachia") for m in chart_months],
        "basin_permian": [months[m].get("basin_permian") for m in chart_months],
        "basin_haynesville": [months[m].get("basin_haynesville") for m in chart_months],
        "basin_eagle_ford": [months[m].get("basin_eagle_ford") for m in chart_months],
        "basin_bakken": [months[m].get("basin_bakken") for m in chart_months],
    }

    spot_chart = {
        "labels": spot_chart_labels,
        "spot": spot_chart_vals,
        "sma30": spot_chart_sma,
    }

    # Monthly table: last 12 months + next 6 forecast months (newest forecast -> older)
    if ref_ym and ref_ym in sorted_months:
        r_idx = sorted_months.index(ref_ym)
        table_months = list(reversed(sorted_months[max(0, r_idx - 11) : r_idx + 7]))
    else:
        table_months = list(reversed(sorted_months[-18:]))

    table_rows = []
    for m in table_months:
        rec = months[m]
        is_fcst = m > now_ym
        row_cls = "fcst-row" if is_fcst else ""
        badge = '<span class="badge-fcst">STEO Fcst</span>' if is_fcst else ""
        dp = rec.get("dry_prod")
        imp = rec.get("imports_total")
        cons = rec.get("consumption_total")
        exp = rec.get("exports_total")
        sup = round(dp + imp, 2) if (dp is not None and imp is not None) else None
        dem = round(cons + exp, 2) if (cons is not None and exp is not None) else None
        bal = round(sup - dem, 2) if (sup is not None and dem is not None) else None
        remarks = html.escape(rec.get("ng_remarks", ""))

        table_rows.append(
            f"""        <tr class="{row_cls}">
          <td class="left strong">{m} {badge}</td>
          <td>${_fmt_num(rec.get('hh_steo_price'))}</td>
          <td>{_fmt_num(dp)}</td>
          <td>{_fmt_num(cons)}</td>
          <td>{_fmt_num(rec.get('cons_power'))}</td>
          <td>{_fmt_num(rec.get('exports_lng'))}</td>
          <td>{_fmt_num(exp)}</td>
          <td class="{_delta_cls(bal)} strong">{_fmt_num(bal, signed=True)}</td>
          <td class="remarks-col">{remarks}</td>
        </tr>"""
        )

    sync_label = _format_sync_times(
        max(prices_store.get("fetched_utc", ""), fund_store.get("fetched_utc", ""))
    )

    OUTPUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_HTML.write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>US Natural Gas Prices &amp; Supply/Demand Fundamentals</title>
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
    .nav-links {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .nav-link {{
      font-size: 0.88rem;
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
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      font-weight: 600;
    }}
    .kpi-value {{
      font-size: 1.7rem;
      font-weight: 700;
      margin: 6px 0 4px;
      font-variant-numeric: tabular-nums;
    }}
    .kpi-sub {{ font-size: 0.83rem; color: var(--muted); }}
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
    .panel h2 {{ margin: 0 0 4px; font-size: 1.05rem; color: var(--accent); }}
    .panel-note {{ font-size: 0.82rem; color: var(--muted); margin: 0 0 14px; }}
    .chart-wrap {{ position: relative; height: 320px; width: 100%; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.87rem;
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
    tr.fcst-row td {{ background: #f8fafc; }}
    .badge-fcst {{
      display: inline-block;
      font-size: 0.7rem;
      font-weight: 600;
      padding: 1px 6px;
      border-radius: 999px;
      background: #dbeafe;
      color: #1e40af;
      margin-left: 6px;
    }}
    .strong {{ font-weight: 600; }}
    .pos {{ color: var(--pos); }}
    .neg {{ color: var(--neg); }}
    .neutral {{ color: var(--muted); }}
    .remarks-col {{
      text-align: left;
      white-space: pre-wrap;
      min-width: 210px;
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
        <h1>US Natural Gas Prices &amp; Supply/Demand Fundamentals</h1>
        <div class="sub-meta">
          Spot as of <strong>{latest_spot_date}</strong> &middot; STEO Reference Month: <strong>{ref_ym or '—'}</strong> &middot; Synced: {sync_label}
        </div>
      </div>
      <div class="nav-links">
        <a class="nav-link" href="../storage/index.html">EIA Storage</a>
        <a class="nav-link" href="../index.html">&larr; Back to NG Hub</a>
      </div>
    </div>
  </header>

  <main>
    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Henry Hub Spot Price</div>
        <div class="kpi-value">${_fmt_num(latest_spot)} /MMBtu</div>
        <div class="kpi-sub">
          5-day: <span class="{_delta_cls(chg_5d)}">{_fmt_num(chg_5d, signed=True)}</span> &middot;
          30d Avg: ${_fmt_num(sma_30)} (<span class="{_delta_cls(vs_sma30)}">{_fmt_num(vs_sma30, signed=True)}</span>)
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">US Dry Gas Production ({ref_ym or '—'})</div>
        <div class="kpi-value">{_fmt_num(dry_prod)} Bcf/d</div>
        <div class="kpi-sub">
          YoY: <span class="{_delta_cls(dry_prod_yoy)}">{_fmt_num(dry_prod_yoy, signed=True)} Bcf/d</span>
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Total Demand + Exports ({ref_ym or '—'})</div>
        <div class="kpi-value">{_fmt_num(total_demand)} Bcf/d</div>
        <div class="kpi-sub">
          Domestic: {_fmt_num(cons_total)} &middot; Implied Balance: <span class="{_delta_cls(implied_bal)}">{_fmt_num(implied_bal, signed=True)}</span>
        </div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">US LNG Gross Exports ({ref_ym or '—'})</div>
        <div class="kpi-value">{_fmt_num(lng_exp)} Bcf/d</div>
        <div class="kpi-sub">
          YoY: <span class="{_delta_cls(lng_yoy)}">{_fmt_num(lng_yoy, signed=True)}</span> &middot; {next_yr} Fcst Avg: {_fmt_num(next_yr_lng_avg)} Bcf/d
        </div>
      </div>
    </section>

    <section class="charts-grid">
      <div class="panel">
        <h2>Henry Hub Daily Spot Price (Last 2 Years)</h2>
        <p class="panel-note">EIA daily Henry Hub spot (RNGWHHD, $/MMBtu) with 30-day moving average.</p>
        <div class="chart-wrap"><canvas id="spotChart"></canvas></div>
      </div>

      <div class="panel">
        <h2>US Supply vs. Total Demand Balance (Bcf/d)</h2>
        <p class="panel-note">Solid = EIA history/estimate &middot; Dashed = EIA STEO forecast. Gap drives storage injections/withdrawals.</p>
        <div class="chart-wrap"><canvas id="balanceChart"></canvas></div>
      </div>
    </section>

    <section class="charts-grid">
      <div class="panel">
        <h2>Demand Drivers: Sectors &amp; LNG Exports (Bcf/d)</h2>
        <p class="panel-note">Power burn dominates summer; Residential/Commercial swings drive winter; LNG is steady structural baseload demand.</p>
        <div class="chart-wrap"><canvas id="demandChart"></canvas></div>
      </div>

      <div class="panel">
        <h2>Top Producing Basins &amp; STEO Price Outlook</h2>
        <p class="panel-note">Marketed production across top 5 U.S. shale basins (Bcf/d). Dashed = STEO forecast.</p>
        <div class="chart-wrap"><canvas id="basinChart"></canvas></div>
      </div>
    </section>

    <section class="panel">
      <h2>Monthly US Supply &amp; Demand Balance (Bcf/d, EIA STEO)</h2>
      <p class="panel-note">
        Implied Balance = (Dry Production + Gross Imports) &minus; (Domestic Consumption + Gross Exports). Negative balance requires storage draws.
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="left">Month</th>
              <th>HH Price</th>
              <th>Dry Prod</th>
              <th>Domestic Cons</th>
              <th>Power Burn</th>
              <th>LNG Exports</th>
              <th>Total Exports</th>
              <th>Implied Bal</th>
              <th class="left">NG Market Remarks</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(table_rows)}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <script>
    const spotData = {json.dumps(spot_chart)};
    const balData = {json.dumps(balance_chart)};
    const fcstDash = (ctx) => ctx.p1DataIndex >= balData.forecast_start_idx ? [5, 5] : undefined;

    new Chart(document.getElementById("spotChart"), {{
      type: "line",
      data: {{
        labels: spotData.labels,
        datasets: [
          {{
            label: "Henry Hub Spot ($/MMBtu)",
            data: spotData.spot,
            borderColor: "#1f4e78",
            borderWidth: 2,
            pointRadius: 0,
            tension: 0.15
          }},
          {{
            label: "30-Day Moving Avg",
            data: spotData.sma30,
            borderColor: "#d97706",
            borderWidth: 2,
            borderDash: [4, 4],
            pointRadius: 0,
            tension: 0.2
          }}
        ]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        scales: {{
          y: {{ title: {{ display: true, text: "$/MMBtu" }}, grid: {{ color: "#e5e7eb" }} }},
          x: {{ ticks: {{ maxTicksLimit: 10 }}, grid: {{ display: false }} }}
        }}
      }}
    }});

    new Chart(document.getElementById("balanceChart"), {{
      type: "line",
      data: {{
        labels: balData.labels,
        datasets: [
          {{
            label: "Total Supply (Dry Prod + Imports)",
            data: balData.total_supply,
            borderColor: "#1a7f37",
            borderWidth: 2.5,
            pointRadius: 1,
            segment: {{ borderDash: fcstDash }},
            tension: 0.2
          }},
          {{
            label: "Total Demand (Domestic + Exports)",
            data: balData.total_demand,
            borderColor: "#cf222e",
            borderWidth: 2.5,
            pointRadius: 1,
            segment: {{ borderDash: fcstDash }},
            tension: 0.2
          }},
          {{
            label: "Dry Gas Production Only",
            data: balData.dry_prod,
            borderColor: "#64748b",
            borderWidth: 1.5,
            pointRadius: 0,
            segment: {{ borderDash: fcstDash }},
            tension: 0.2
          }}
        ]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        scales: {{
          y: {{ title: {{ display: true, text: "Bcf/d" }}, grid: {{ color: "#e5e7eb" }} }},
          x: {{ ticks: {{ maxTicksLimit: 12 }}, grid: {{ display: false }} }}
        }}
      }}
    }});

    new Chart(document.getElementById("demandChart"), {{
      type: "bar",
      data: {{
        labels: balData.labels,
        datasets: [
          {{ label: "Electric Power", data: balData.cons_power, backgroundColor: "#2563eb" }},
          {{ label: "Industrial", data: balData.cons_industrial, backgroundColor: "#64748b" }},
          {{ label: "Residential", data: balData.cons_residential, backgroundColor: "#f59e0b" }},
          {{ label: "Commercial", data: balData.cons_commercial, backgroundColor: "#10b981" }},
          {{ label: "LNG Exports", data: balData.exports_lng, backgroundColor: "#7c3aed" }}
        ]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        scales: {{
          x: {{ stacked: true, ticks: {{ maxTicksLimit: 12 }}, grid: {{ display: false }} }},
          y: {{ stacked: true, title: {{ display: true, text: "Bcf/d" }}, grid: {{ color: "#e5e7eb" }} }}
        }}
      }}
    }});

    new Chart(document.getElementById("basinChart"), {{
      type: "line",
      data: {{
        labels: balData.labels,
        datasets: [
          {{ label: "Appalachia", data: balData.basin_appalachia, borderColor: "#1f4e78", borderWidth: 2, pointRadius: 0, segment: {{ borderDash: fcstDash }} }},
          {{ label: "Permian", data: balData.basin_permian, borderColor: "#dc2626", borderWidth: 2, pointRadius: 0, segment: {{ borderDash: fcstDash }} }},
          {{ label: "Haynesville", data: balData.basin_haynesville, borderColor: "#d97706", borderWidth: 2, pointRadius: 0, segment: {{ borderDash: fcstDash }} }},
          {{ label: "Eagle Ford", data: balData.basin_eagle_ford, borderColor: "#059669", borderWidth: 2, pointRadius: 0, segment: {{ borderDash: fcstDash }} }},
          {{ label: "Bakken", data: balData.basin_bakken, borderColor: "#7c3aed", borderWidth: 1.5, pointRadius: 0, segment: {{ borderDash: fcstDash }} }}
        ]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        scales: {{
          y: {{ title: {{ display: true, text: "Bcf/d" }}, grid: {{ color: "#e5e7eb" }} }},
          x: {{ ticks: {{ maxTicksLimit: 12 }}, grid: {{ display: false }} }}
        }}
      }}
    }});
  </script>
</body>
</html>
""",
        encoding="utf-8",
    )
    print(f"Generated {OUTPUT_HTML} (Spot: {latest_spot_date}, STEO ref: {ref_ym}).")


if __name__ == "__main__":
    build_market_page()