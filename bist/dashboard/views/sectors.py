import numpy as np
import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m


def _best(scores, column):
    rows = scores.dropna(subset=[column])
    if rows.empty:
        return "n/a"
    return rows.sort_values([column, "sector"], ascending=False)["sector"].iloc[0]


def _map(scores):
    rows = scores.dropna(subset=["liabilities", "margin"])
    largest = max(rows["companies"].max(), 1) if len(rows) else 1
    custom = [
        (r.sector, m.pct(r.liabilities), m.pct(r.margin), r.companies) for r in rows.itertuples()
    ]
    fig = charts.scatter(
        rows["liabilities"], rows["margin"], 300, custom,
        "<b>%{customdata[0]}</b><br>Median liabilities / assets: %{customdata[1]}<br>"
        "Median operating margin Q: %{customdata[2]}<br>Companies: %{customdata[3]}",
        size=8 + 36 * np.sqrt(rows["companies"] / largest),
    )
    fig.update_xaxes(tickformat=".0%")
    fig.update_yaxes(tickformat=".0%")
    charts.guide(fig, y=0)
    ui.chart("sector_map", "Sector map · liabilities × operating margin · bubble = companies",
             fig, 300, select=True)


def render(data):
    with st.sidebar:
        ui.sidebar("Sector comparison", "Slice the market")
        selected = ui.pick_period(data, "sectors")
        universe = ui.pick_universe("sectors")
        ui.text(
            "Medians use only SIR (industrial) companies with complete inputs, so a few large "
            "names cannot distort a sector. Specialist sectors such as banks are excluded from "
            "the scoring.", "side-note",
        )
    period = m.radar_period(data, data["today"], selected)
    frame = m.radar(data, period, data["today"], universe, ui.current_screen())
    scores = m.by_sector(frame, data)
    scores = scores[scores["companies"] > 0]

    ui.header(
        "Sectors / where quality clusters", "Which sectors earn their keep?",
        f"{m.slash(period)} financials · {universe} · medians over SIR companies with complete "
        "inputs · quarterly metrics",
    )
    # Clicking a bubble or bar filters the other visuals, as in Power BI.
    by_map, by_bar = ui.picked("sector_map"), ui.picked("sector_margins")

    def only(rows, *selections):
        for names in selections:
            rows = rows[rows["sector"].isin(names)] if names else rows
        return rows

    chosen = only(scores, by_map, by_bar)
    companies = frame["has_period"]
    if by_map or by_bar:
        members = data["sectors"]
        members = members.loc[members["sector_name"].isin(chosen["sector"]), "company_id"]
        companies = companies[companies.index.isin(members)]
    ui.cards([
        ("Sectors with data", f"{len(chosen):,}"),
        ("Companies with financials", f"{companies.sum():,}"),
        ("Highest median margin", _best(chosen, "margin"), {"size": 16}),
        ("Highest lead rate", _best(chosen, "lead_rate"), {"size": 16}),
    ])
    left, right = st.columns([913, 445], gap="small")
    with left:
        _map(only(scores, by_bar))
    with right:
        rows = only(scores, by_map).dropna(subset=["margin"])
        rows = rows.sort_values("margin", ascending=False)
        ui.chart("sector_margins", "Median operating margin · quarter", charts.bars(
            rows["sector"], {"Median operating margin": rows["margin"]}, ".1%", 300, signed=True), 300,
            select=True)

    ui.section("Sector scorecard")
    rows = chosen.sort_values(["lead_rate", "sector"], ascending=[False, True], na_position="last")
    ui.table("sector_scores", rows, {
        "sector": ui.TEXT("Sector", width="medium"),
        "companies": ui.NUMBER("Companies", format="%d"),
        "leads": ui.NUMBER("Leads", format="%d"),
        "lead_rate": ui.percent("Lead rate"),
        "margin": ui.percent("Op. margin Q"),
        "roe": ui.percent("ROE Q"),
        "liabilities": ui.percent("Liab. / assets"),
        "liquidity": ui.times("Current ratio", 2),
        "growth": ui.percent("Real sales YoY", signed=True),
        "pe": ui.times("Median P/E"),
        "conversion": ui.percent("Cash conv.", 0),
        "no_cash_share": ui.percent("No-cash share"),
    }, height=420)
    ui.footer(
        "Sector medians describe the typical company, not the sector index. Lead = positive "
        "margin plus the number of fundamental signals set in your Value Radar screen (three of "
        "four by default)."
    )
