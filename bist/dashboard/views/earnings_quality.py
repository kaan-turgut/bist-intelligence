import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m

COLORS = {"Cash-backed": m.GREEN, "Mixed": m.STEEL, "Profit without cash": m.RED}


def _map(rows):
    rows = rows.dropna(subset=["cash_conversion", "fcf_margin"])
    custom = [
        (r.symbol, m.pct(r.cash_conversion, 0), m.pct(r.fcf_margin), r.eq_flag)
        for r in rows.itertuples()
    ]
    fig = charts.scatter(
        (100 * rows["cash_conversion"]).clip(0, 300), (100 * rows["fcf_margin"]).clip(-60, 60),
        300, custom,
        "<b>%{customdata[0]}</b><br>Cash conversion: %{customdata[1]}<br>"
        "FCF margin: %{customdata[2]}<br>Verdict: %{customdata[3]}",
        color=rows["eq_flag"].map(COLORS).fillna(m.STEEL),
    )
    charts.guide(fig, x=100, label="All profit became cash")
    charts.guide(fig, y=0)
    ui.chart("quality_map", "Cash conversion (%) × free-cash-flow margin (%) · right and up is "
             "better", fig, 300,
             legend=[(color, name) for name, color in COLORS.items()])


def render(data):
    with st.sidebar:
        ui.sidebar("Earnings quality", "Slice the market")
        selected = ui.pick_period(data, "quality")
        universe = ui.pick_universe("quality")
        sectors = ui.pick_sectors(data, "quality")
        tickers = ui.pick_tickers(data, "quality")
        ui.text(
            "Cash conversion = trailing four-quarter operating cash flow divided by net income, "
            "both inflation-adjusted. Free cash flow subtracts purchases of fixed assets. "
            "Specialist sectors such as banks are excluded.", "side-note",
        )
    period = m.radar_period(data, data["today"], selected)
    frame = m.radar(data, period, data["today"], universe)
    frame = m.restrict(frame, data, sectors, tickers)
    known = frame[frame["eq_flag"].notna()]

    ui.header(
        "Quality / does profit become cash?", "Profit is an opinion. Cash is a fact.",
        f"{m.slash(period)} · trailing four quarters, inflation-adjusted · {universe} · SIR "
        "companies with cash-flow data",
    )
    share = (known["eq_flag"] == "Profit without cash").mean() if len(known) else None
    ui.cards([
        ("Companies with cash data", f"{len(known):,}"),
        ("Median cash conversion", m.pct(known["cash_conversion"].median(), 0)),
        ("Median FCF margin", m.pct(known["fcf_margin"].median())),
        ("Profit without cash", m.pct(share)),
    ])
    ui.text(
        f"{len(known):,} of {frame['has_period'].sum():,} companies with financials have a full "
        "four-quarter cash-flow and earnings history", "band",
    )
    left, right = st.columns([913, 445], gap="small")
    with left:
        _map(known)
    with right:
        counts = [int((known["eq_flag"] == name).sum()) for name in m.EQ_CLASSES]
        ui.chart("eq_classes", "Companies by verdict",
                 charts.bars(
                     m.EQ_CLASSES, {"Companies": counts}, ",", 322,
                     colors=[[COLORS.get(name, m.MIST) for name in m.EQ_CLASSES]]), 322)

    ui.section("Company cash check")
    left, right = st.columns([913, 445], gap="small")
    with left:
        rows = known.sort_values(["cash_conversion", "symbol"], na_position="first")
        ui.table("quality", rows, {
            "symbol": ui.TEXT("Ticker"),
            "eq_flag": ui.pill("Verdict", width=160),
            "cash_conversion": ui.percent("Cash conversion", 0),
            "fcf_margin": ui.percent("FCF margin"),
            "ni_ttm": ui.NUMBER("Net income TTM", format="localized", step=1),
            "cfo_ttm": ui.NUMBER("Operating cash TTM", format="localized", step=1),
            "fcf_ttm": ui.NUMBER("Free cash flow TTM", format="localized", step=1),
        }, height=520)
    with right:
        scores = m.by_sector(frame, data, sectors).dropna(subset=["conversion"])
        scores = scores.sort_values("conversion")
        ui.chart("eq_sectors", "Median cash conversion by sector", charts.bars(
            scores["sector"], {"Median cash conversion": scores["conversion"]}, ".0%", 494), 494)
    ui.footer(
        "Cash conversion is only defined when trailing net income is positive. Cash-flow line "
        "items are matched by name; a low coverage count usually means unmatched wording, not "
        "poor quality. Not investment advice."
    )
