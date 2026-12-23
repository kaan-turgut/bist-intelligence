import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m

COLORS = {"Real growth": m.GREEN, "Inflation illusion": m.TAN, "Shrinking": m.STEEL}


def _map(rows):
    custom = [
        (r.symbol, m.pct(r.nominal_yoy, signed=True), m.pct(r.real_yoy, signed=True),
         m.pct(r.usd_yoy, signed=True), r.rn_class)
        for r in rows.itertuples()
    ]
    fig = charts.scatter(
        (100 * rows["nominal_yoy"]).clip(-100, 300), (100 * rows["real_yoy"]).clip(-100, 300),
        300, custom,
        "<b>%{customdata[0]}</b><br>Lira YoY: %{customdata[1]}<br>Real YoY: %{customdata[2]}<br>"
        "USD YoY: %{customdata[3]}<br>Class: %{customdata[4]}",
        color=rows["rn_class"].map(COLORS),
    )
    fig.add_shape(type="line", x0=-100, y0=-100, x1=300, y1=300, layer="between",
                  line={"color": "#7C8AA5", "width": 1.5, "dash": "dash"})
    charts.guide(fig, y=0)
    ui.chart("growth_map", "Revenue growth in lira (%) × real (%) · below the diagonal, "
             "inflation does the work", fig, 300,
             legend=[(color, name) for name, color in COLORS.items()])


def render(data):
    with st.sidebar:
        ui.sidebar("Real vs nominal", "Slice the market")
        selected = ui.pick_period(data, "real")
        universe = ui.pick_universe("real")
        sectors = ui.pick_sectors(data, "real")
        tickers = ui.pick_tickers(data, "real")
        ui.text(
            "Real growth removes inflation using one common price base per company, so quarters "
            "are comparable. Inflation illusion = revenue grows in lira but shrinks in real "
            "terms. Revenue only, quarter on year-ago quarter.", "side-note",
        )
    period = m.radar_period(data, data["today"], selected)
    frame = m.radar(data, period, data["today"], universe)
    frame = m.restrict(frame, data, sectors, tickers)
    known = frame[frame["rn_class"].notna()]

    ui.header(
        "Inflation lens / growth in lira vs in reality",
        "In lira everyone grows. Who really does?",
        f"{m.slash(period)} · quarterly revenue, year on year · {universe} · real = "
        "inflation-adjusted TRY on a common base, USD at stored rates",
    )
    share = (known["rn_class"] == "Inflation illusion").mean() if len(known) else None
    ui.cards([
        ("Median growth · lira", m.pct(known["nominal_yoy"].median(), signed=True)),
        ("Median growth · real", m.pct(known["real_yoy"].median(), signed=True)),
        ("Median growth · USD", m.pct(known["usd_yoy"].median(), signed=True)),
        ("Inflation-only growers", m.pct(share)),
    ])
    left, right = st.columns([913, 445], gap="small")
    with left:
        trend = m.growth_trend(data, data["today"], universe, sectors, tickers)
        ui.chart(
            "growth_trend", "Median revenue growth by quarter · lira, real and USD",
            charts.lines(trend["period"], {
                "Lira": trend["nominal_yoy"], "Real": trend["real_yoy"], "USD": trend["usd_yoy"],
            }, 280, "+.0%", "+.1%", colors=[m.TAN, m.GREEN, m.BLUE]), 280,
        )
    with right:
        counts = [int((known["rn_class"] == name).sum()) for name in m.RN_CLASSES]
        ui.chart("rn_classes", "Companies by growth quality",
                 charts.bars(
                     m.RN_CLASSES, {"Companies": counts}, ",", 280,
                     colors=[[COLORS[name] for name in m.RN_CLASSES]]), 280)
    left, right = st.columns([913, 445], gap="small")
    with left:
        _map(known)
    with right:
        scores = m.by_sector(frame, data, sectors).dropna(subset=["real"])
        scores = scores.sort_values("real", ascending=False)
        ui.chart("rn_sectors", "Revenue growth by sector · lira vs real", charts.bars(
            scores["sector"], {"Lira": scores["nominal"], "Real": scores["real"]}, "+.0%", 322,
            colors=[m.TAN, m.GREEN], labels=False), 322)

    ui.section("Company growth check")
    ui.table("growth", known.sort_values(["rn_gap", "symbol"], ascending=[False, True]), {
        "symbol": ui.TEXT("Ticker"),
        "rn_class": ui.pill("Class"),
        "nominal_yoy": ui.percent("Lira YoY", signed=True),
        "real_yoy": ui.percent("Real YoY", signed=True),
        "usd_yoy": ui.percent("USD YoY", signed=True),
        "rn_gap": ui.percent("Inflation gap"),
    }, height=400)
    ui.footer(
        "Real growth needs a consistent inflation base for both quarters; otherwise it is left "
        "blank rather than guessed. USD growth uses stored conversions. Revenue is one lens, not "
        "a verdict on profit."
    )
