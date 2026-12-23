import pandas as pd
import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m


def _subtitle(p):
    parts = [p["symbol"], " · ".join(p["sectors"]), p["kind"] and f"type {p['kind']}"]
    parts.append(p["listed"] is not None and f"listed {p['listed']:%Y}")
    return "  ·  ".join(part for part in parts if part)


def _return_on_equity(p):
    if p["equity"] is not None and p["equity"] <= 0:
        return "n/m · negative equity", m.RED
    return m.pct(p["roe_ttm"], signed=True), m.sign_color(p["roe_ttm"])


def _cards(p):
    quarters, seen = p["profitable_quarters"], p["quarters_seen"]
    quarter_color = (
        m.SLATE if seen is None else m.GREEN if quarters == seen else m.RED if quarters == 0
        else m.AMBER
    )
    ui.cards([
        ("Net profit · last 4 quarters", m.money(p["net_profit_ttm"]),
         {"color": m.sign_color(p["net_profit_ttm"])}),
        ("Net margin · last 4 quarters", m.pct(p["net_margin_ttm"], signed=True),
         {"color": m.sign_color(p["net_margin_ttm"])}),
        ("Net profit · latest quarter", m.money(p["net_profit_q"]),
         {"color": m.sign_color(p["net_profit_q"])}),
        ("Quarters in profit", m.quarters_text(p),
         {"color": quarter_color, "share": quarters / seen if seen else None}),
        ("Operating margin · latest Q", m.pct(p["operating_margin_q"]),
         {"color": m.sign_color(p["operating_margin_q"])}),
    ], size=28, height=112)
    cash = {"Cash-backed": m.GREEN, "Loss, cash negative": m.RED, "n/a": m.SLATE}
    roe, roe_color = _return_on_equity(p)
    ui.cards([
        ("Cash verdict", p["cash_flag"],
         {"color": cash.get(p["cash_flag"], m.AMBER), "size": 21}),
        ("ROE · TTM", roe, {"color": roe_color, "size": 26 if len(roe) < 12 else 18}),
        ("Liabilities / assets", m.pct(p["liabilities_assets"]),
         {"share": p["liabilities_assets"]}),
        ("Real sales · YoY", m.pct(p["real_sales_yoy"], signed=True)),
        ("P/E", m.pe_text(p)),
    ], size=24, height=112)

    if p["pe_ttm"] is not None:
        basis = "P/E = latest price / trailing EPS"
    elif p["pe_best"] is not None:
        basis = "P/E = period-end price / EPS (verified or estimated)"
    else:
        basis = "P/E unavailable: EPS missing or negative"
    ui.text(
        f"Fundamentals from {m.slash(p['period'])} · quarterly margins are not annualized · {basis}"
        if p["period"] else "No financial periods loaded for this company",
    )
    base = f"{pd.Period(p['price_base'], 'M'):%b %Y}" if p["price_base"] else "a common price base"
    ui.text(
        f"Profit figures are inflation-adjusted to {base} lira, so quarters are comparable · "
        "net profit includes minority interests",
    )


def _trends(trend):
    left, right = st.columns([913, 445], gap="small")
    with left:
        rows = trend.dropna(how="all", subset=["net_profit_q", "op_profit_q"])
        fig = charts.columns(
            rows.index, {"Net profit": rows["net_profit_q"] / 1e6}, 262, ",.0f",
            signed=True,
            line=("Operating profit", rows["op_profit_q"] / 1e6, m.BLUE),
        )
        ui.chart("profit", "Net profit (bars) and operating profit (line) · TRY million, "
                 "inflation-adjusted", fig, 262)
    with right:
        rows = trend.dropna(how="all", subset=["operating_margin_q", "roe_q"])
        ui.chart("margin_roe", "Operating margin and ROE · quarterly", charts.lines(
            rows.index, {"Operating margin": rows["operating_margin_q"], "ROE": rows["roe_q"]},
            262, ".0%", ".1%", colors=[m.GREEN, m.BLUE]), 262)

    ui.section("Balance sheet and growth", "Up to twelve quarters")
    first, second, third = st.columns(3, gap="small")
    with first:
        values = trend["liabilities_assets"].dropna()
        ui.chart("debt", "Liabilities / assets", charts.lines(
            values.index, {"Liabilities / assets": values}, 190, ".0%", ".1%"), 190)
    with second:
        values = trend["current_ratio"].dropna()
        ui.chart("liquidity", "Current ratio", charts.lines(
            values.index, {"Current ratio": values}, 190, ".1f", ".2f", suffix="x"), 190)
    with third:
        values = trend["real_sales_yoy"].dropna()
        ui.chart("growth", "Real sales growth · year on year", charts.columns(
            values.index, {"Real sales YoY": values}, 190, "+.0%",
            signed=True), 190)


def _market(data, p, days):
    if p["last_date"] is None:
        note = "No recent price in the loaded window"
    else:
        note = f"Close on {p['last_date']:%d %b %Y}"
        age = (pd.Timestamp(data["today"]) - p["last_date"]).days
        note += f" · STALE ({age} days old)" if age > 10 else ""
        prices = data["prices"]
        base = prices.loc[prices["company_id"] == p["company_id"], "real_base_ym"].max()
        note += (
            "  ·  no inflation-adjusted prices loaded" if pd.isna(base) else
            "  ·  inflation-adjusted line: CPI-deflated to "
            f"{pd.Timestamp(int(base) // 100, int(base) % 100, 1):%b %Y} lira"
        )
    ui.section("Share price", note)
    left, right = st.columns([913, 445], gap="small")
    with left:
        rows = m.price_window(data, p["company_id"], days)
        ui.chart("price", "Close (TRY) · nominal vs inflation-adjusted", charts.lines(
            rows["price_date"], {
                "Nominal close": rows["close"], "Inflation-adjusted (CPI)": rows["close_real"],
            }, 210, ",.0f", ",.2f", colors=[m.GREEN, m.BLUE], dates=True, prefix="₺"), 210)
    with right:
        close = "n/a" if p["last_close"] is None else f"₺{p['last_close']:,.2f}"
        size = {"size": 20, "height": 125}
        ui.cards([("Last close", close), ("Market cap (est.)", m.amount(p["market_cap"]))], **size)
        ui.cards([
            ("Return · 12 months", m.pct(p["ret_12m"], signed=True)),
            ("Vs 52-week high", m.pct(p["off_high"], signed=True)),
        ], **size)


def _reports(data, company_id):
    facts = data["facts"][data["facts"]["company_id"] == company_id]
    ui.section(
        "What the company reported",
        f"{len(facts):,} extracted facts · strongest events first · from LLM extraction of "
        "activity reports, verify against the source quote" if len(facts) else
        "No extracted activity-report facts for this company",
    )
    left, right = st.columns([911, 448], gap="small")
    with left:
        rows = facts.sort_values(
            ["magnitude", "fiscal_year", "fiscal_quarter"], ascending=False
        )
        ui.table("facts", rows, {
            "fiscal_year": ui.NUMBER("Year", format="%d", width=62),
            "fiscal_quarter": ui.NUMBER("Q", format="%d", width=44),
            "category": ui.label("Category", width=115),
            "event_type": ui.label("Event", width=140),
            "sentiment": ui.pill("Sentiment", width=95),
            "magnitude": ui.level("Impact", 10, width=110),
            "info": ui.TEXT("Summary", width="large"),
        }, height=260, row_height=34)
    with right:
        filed = data["disclosures"]
        filed = filed[filed["company_id"] == company_id].sort_values(
            "published_at", ascending=False)
        ui.table("disclosures", filed, {
            "published_at": st.column_config.DatetimeColumn(
                "Published", format="DD MMM YYYY HH:mm", width=140),
            "subject": ui.TEXT("KAP disclosure subject"),
        }, height=260, row_height=34)


def render(data):
    options = ui.symbols(data)
    with st.sidebar:
        ui.sidebar("Company deep dive", "Pick a company")
        symbol = ui.pick("Ticker", options, "f_company_ticker", "ASELS")
        days = m.PRICE_RANGES[
            ui.pick("Share price chart range", m.PRICE_RANGES, "f_company_range", "1Y")
        ]
        companies = data["companies"]
        company_id = companies.loc[companies["symbol"] == symbol, "company_id"].iloc[0]
        p = m.profile(data, company_id)
        ui.text(
            "Profit comes first: the band at the top says whether the company makes or loses "
            "money. Figures use the company's latest loaded quarter, inflation-adjusted so "
            "quarters compare. Share price data sits lower down.", "side-note",
        )
        ui.side_card("Revenue · last 4 quarters", m.money(p["revenue_ttm"]))
        ui.side_card("Operating profit · last 4 Q", m.money(p["op_profit_ttm"]))
        ui.side_card("Cash conversion · TTM", m.pct(p["cash_conversion"], 0))
        ui.side_card("Free float", m.pct(p["free_float"]))
        ui.side_card("Avg daily value · 20d", m.amount(p["avg_value_20d"], 1))
        ui.side_card("Position in 52-week range", m.pct(p["range_position"], 0))

    ui.header("Company / deep dive", p["title"], _subtitle(p))
    color, headline, detail = m.verdict(p)
    status, *figures = headline.split("  ·  ")
    figures = "".join(f"<li>{figure}</li>" for figure in figures)
    ui.html(
        f'<div class="verdict" style="--c:{color}"><div><div class="status">{status}</div>'
        f'<div class="detail">{detail}</div></div><ul>{figures}</ul></div>'
    )
    _cards(p)
    trend = m.trend(data, company_id)
    if trend.empty:
        st.info("No quarterly financials are loaded for this company.")
    else:
        _trends(trend)
    _market(data, p, days)
    _reports(data, company_id)
    ui.footer(
        "Profit figures are matched from the income statement by line name; check the filing for "
        "one-off items. Facts are machine-extracted from activity reports. Not investment advice."
    )
