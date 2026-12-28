import pandas as pd
import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m

LIMIT = 8  # as many companies as the palette has distinct colors


def _table(profiles):
    rows = pd.DataFrame(profiles)
    rows["cap"] = [m.amount(p["market_cap"]) for p in profiles]
    rows["pe_text"] = [m.pe_text(p) for p in profiles]
    ui.table("compare", rows, {
        "symbol": ui.TEXT("Ticker"),
        "last_close": ui.NUMBER("Close", format="₺%.2f"),
        "ret_3m": ui.percent("3M", signed=True),
        "ret_12m": ui.percent("12M", signed=True),
        "cap": ui.TEXT("Market cap"),
        "operating_margin_q": ui.percent("Op. margin Q"),
        "roe_ttm": ui.percent("ROE TTM"),
        "liabilities_assets": ui.percent("Liab. / assets"),
        "real_sales_yoy": ui.percent("Real sales YoY", signed=True),
        "pe_text": ui.TEXT("P/E"),
        "cash_conversion": ui.percent("Cash conv.", 0),
        "fcf_margin": ui.percent("FCF margin"),
        "cash_flag": ui.pill("Cash verdict", width=150),
    }, height=min(38 + 42 * len(rows), 380), row_height=42)


def render(data):
    with st.sidebar:
        ui.sidebar("Side by side", "Pick 2 to 5 companies")
        tickers = ui.pick_many(
            "Tickers", ui.symbols(data), "f_compare_tickers", ["ASELS", "BIMAS", "THYAO"])
        days = m.PRICE_RANGES[
            ui.pick("Price chart range", m.PRICE_RANGES, "f_compare_range", "1Y")
        ]
        ui.text(
            "Each company uses its own latest loaded quarter. Trend charts show up to twelve "
            "quarters. Price returns are not adjusted for splits or bonus issues.", "side-note",
        )
    tickers = sorted(tickers)
    if not tickers:
        context = "Pick two to five tickers in the sidebar"
    elif len(tickers) > LIMIT:
        context = f"Too many companies selected ({len(tickers)}); choose up to five"
    else:
        context = " · ".join(tickers)
    ui.header(
        "Compare / side by side", "Put them next to each other.",
        f"{context} · price chart indexed to 100 at the start of the selected range",
    )
    if not 0 < len(tickers) <= LIMIT:
        return

    companies = data["companies"].dropna(subset=["symbol"]).set_index("symbol")["company_id"]
    ids = {symbol: companies[symbol] for symbol in tickers}
    prices = m.indexed_prices(data, ids.values(), days)
    ui.chart("indexed", "Price indexed to 100 at the start of the range", charts.lines(None, {
        symbol: (rows["date"], rows["index"]) for symbol, rows in prices.groupby("symbol")
    }, 280, ",.0f", ".1f", dates=True), 280)

    ui.section("Fundamentals side by side")
    _table([m.profile(data, company_id) for company_id in ids.values()])

    ui.section("Twelve quarters, side by side")
    trends = {symbol: m.trend(data, company_id) for symbol, company_id in ids.items()}
    trends = {symbol: rows for symbol, rows in trends.items() if len(rows)}
    panels = [
        ("Operating margin · quarter", "operating_margin_q", ".0%", ".1%"),
        ("Real sales growth · year on year", "real_sales_yoy", "+.0%", "+.1%"),
        ("Liabilities / assets", "liabilities_assets", ".0%", ".1%"),
    ]
    for column, (title, name, ticks, hover) in zip(
        st.columns(3, gap="small"), panels, strict=True
    ):
        # Keep every company in the mapping so its color is the same in all four charts.
        series = {s: (r[name].dropna().index, r[name].dropna()) for s, r in trends.items()}
        with column:
            ui.chart(f"trend_{name}", title, charts.lines(None, series, 230, ticks, hover), 230)
    ui.footer(
        "Pick companies of a similar type: banks and industrials report different statements, so "
        "their ratios are not like for like. Not investment advice."
    )
