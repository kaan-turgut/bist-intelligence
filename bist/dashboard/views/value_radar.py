import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m


def _count_up(value):
    return f"{value}%" if value <= 0 else f"+{value}%"


THRESHOLDS = [
    ("margin", "Margin Q ≥", range(31), 10, lambda v: f"{v}%"),
    ("current", "Current ratio ≥", range(5, 31), 15, lambda v: f"{v / 10:.1f}x"),
    ("liabilities", "Liabilities / assets ≤", range(20, 101, 5), 60, lambda v: f"{v}%"),
    ("growth", "Real sales YoY >", range(-10, 31), 0, _count_up),
    ("signals", "Signals needed", range(1, 5), 3, lambda v: f"{v} of 4"),
]


def _filters(data):
    ui.sidebar("Investor workspace", "Find your next question")
    period = ui.pick_period(data, "radar")
    ui.text("Clear selection = latest available financial period across the model.", "side-note")
    universe = ui.pick_universe("radar")
    sectors = ui.pick_sectors(data, "radar")
    lens = ui.pick("Research lens", m.LENSES, "f_radar_lens", m.ALL)
    tickers = ui.pick_tickers(data, "radar")
    ui.text("The research path", "side-heading")
    ui.text(
        "Spot an unusual combination.\nRead the signals and data status.\n"
        "Build a company research case.", "side-note",
    )
    return period, universe, sectors, lens, tickers


def _thresholds():
    with st.container(key="card_screen"):
        columns = st.columns(5, gap="small")
    for column, (name, label, values, default, text) in zip(
        columns, THRESHOLDS, strict=True
    ):
        with column, st.container(key=f"thr_{name}"):
            ui.pick(label, values, f"f_thr_{name}", default, format_func=text)


def _map(shown, screen):
    points = shown[shown["mapped"]]
    custom = [
        (
            r.symbol, r.kap_member_title, m.pct(r.margin), m.pct(r.roe), m.pct(r.liabilities),
            "n/a" if m.missing(r.liquidity) else f"{r.liquidity:.1f}x",
            m.pct(r.growth, signed=True), r.note,
        )
        for r in points.itertuples()
    ]
    hover = (
        "<b>%{customdata[0]}</b> · %{customdata[1]}<br>Operating margin · quarter: "
        "%{customdata[2]}<br>ROE · quarter: %{customdata[3]}<br>Liabilities / assets: "
        "%{customdata[4]}<br>Current ratio: %{customdata[5]}<br>Real sales · quarter YoY: "
        "%{customdata[6]}<br>%{customdata[7]}"
    )
    fig = charts.scatter(
        (100 * points["liabilities"]).clip(0, 150), (100 * points["margin"]).clip(-100, 100),
        290, custom, hover, color=points["color"],
        x_title="Total liabilities / assets (%) · lower is stronger",
        y_title="Operating margin · quarter (%)",
    )
    fig.update_xaxes(range=[0, 1.05 * max(100, *(100 * points["liabilities"]).clip(0, 150))])
    fig.update_yaxes(tickvals=[-100, -50, 0, 50, 100], range=[-106, 106])
    # The corner of the map that passes both rules on these axes.
    fig.add_shape(
        type="rect", x0=0, x1=100 * screen.liabilities, y0=100 * screen.margin, y1=106,
        layer="below", line={"width": 0}, fillcolor="rgba(10,128,99,0.07)",
    )
    fig.add_annotation(
        x=100 * screen.liabilities, y=104, xanchor="right", yanchor="top", showarrow=False,
        text="Passes margin and debt rules", font={"size": 11, "color": m.GREEN},
    )
    ui.chart(
        "radar_map", "Liabilities × operating margin", fig, 290, select=True,
        legend=[(m.GREEN, "Research lead"), (m.STEEL, "All inputs, not a lead"),
                (m.MIST, "Inputs missing"), (None, "Click a point to filter the watchlist")],
    )


def _watchlist(shown):
    chosen = ui.picked("radar_map")
    if chosen:
        shown = shown[shown["symbol"].isin(chosen)]
    ui.section("The research watchlist", f"{len(shown)} companies · signals first")
    rows = shown.sort_values(
        ["signals", "growth", "symbol"], ascending=[False, False, True], na_position="last"
    )
    ui.table("watchlist", rows, {
        "symbol": ui.TEXT("Ticker"),
        "signals": ui.level("Signals", 4, "%d / 4"),
        "margin": ui.percent("Op. margin Q"),
        "roe": ui.percent("ROE Q"),
        "liabilities": ui.percent("Liab. / assets"),
        "liquidity": ui.times("Current ratio"),
        "growth": ui.percent("Real sales YoY", signed=True),
        "pe_shown": ui.times("P/E"),
        "pe_basis": ui.TEXT("P/E basis"),
        "ret_3m": ui.percent("3M return", signed=True),
        "ret_12m": ui.percent("12M return", signed=True),
        "eq_flag": ui.pill("Cash verdict", width=150),
        "note": ui.TEXT("Why look closer?", width="medium"),
    }, height=380)


def render(data):
    with st.sidebar:
        selected, universe, sectors, lens, tickers = _filters(data)
    period = m.radar_period(data, data["today"], selected)
    screen = ui.current_screen()
    frame = m.radar(data, period, data["today"], universe, screen)
    frame = m.restrict(frame, data, sectors, tickers)
    shown = frame[m.lens_mask(frame, lens)]

    ui.header(
        "Value investing / idea discovery", "Good businesses worth a closer look.",
        f"{m.slash(period)} financials · {universe}",
    )
    ready = int(frame["ready"].sum())
    ui.cards([
        ("Companies in view", f"{len(frame):,}"),
        ("Companies with financials", f"{frame['has_period'].sum():,}",
         {"share": frame["has_period"].mean() if len(frame) else None}),
        ("Median op. margin · SIR · Q",
         m.pct(frame.loc[frame["industrial"], "margin"].median(), empty="N/A")),
        ("Fundamental research leads", f"{frame['lead'].sum():,}" if ready else "N/A",
         {"color": m.GREEN, "share": frame["lead"].sum() / ready if ready else None}),
    ])
    age = (data["today"] - m.period_end(period).date()).days
    ui.text(
        f"{frame['mapped'].sum()} companies mapped · {ready} have all 4 screening inputs · "
        f"quarterly metrics, not annualized{' · historical period' if age > 180 else ''}", "band",
    )

    left, right = st.columns([913, 445], gap="small")
    with left:
        _map(shown, screen)
    with right:
        rules = "".join(f'<div class="rule">{name}<b>{limit}</b></div>' for name, limit in [
            ("Operating margin, quarter", f"≥ {screen.margin:.0%}"),
            ("Current ratio", f"≥ {screen.current:.1f}x"),
            ("Liabilities / assets", f"≤ {screen.liabilities:.0%}"),
            ("Real sales, year on year", f"&gt; {screen.growth:.0%}"),
        ])
        ui.html(
            '<div class="panel" style="height:360px"><h4>What earns a signal?</h4>'
            f'{rules}<div class="how">Lead = '
            f"positive operating margin + {screen.signals} of 4 signals. SIR companies with all "
            "inputs. Research clues; no cheapness claim.</div></div>"
        )

    ui.section("Build your own screen", (
        "Standard screen · change any setting to build your own" if screen == m.Screen() else
        "Custom screen · leads follow your thresholds, not the standard rules"
    ))
    _thresholds()
    _watchlist(shown)

    ui.section("Where the signals cluster")
    ui.text(
        "Companies with complete inputs, by signal count, and the sectors that hold them. "
        "Charts respond to the sidebar filters and your screen."
    )
    scores = m.by_sector(frame, data, sectors)
    first, second, third = st.columns(3, gap="small")
    with first:
        counts = [int((frame["signals"] == n).sum()) for n in range(5)]
        ui.chart("funnel", "Companies by number of signals met", charts.columns(
            [f"{n} of 4" for n in range(5)], {"Companies": counts}, 280, ",", labels=True), 280)
    with second:
        rows = scores[scores["companies"] > 0].sort_values(
            ["leads", "sector"], ascending=[False, True])
        ui.chart("leads", "Research leads by sector",
                 charts.bars(rows["sector"], {"Leads": rows["leads"]}, ",", 280), 280)
    with third:
        rows = scores.dropna(subset=["margin"]).sort_values("margin", ascending=False)
        ui.chart("margins", "Median operating margin by sector", charts.bars(
            rows["sector"], {"Median operating margin Q": rows["margin"]}, ".1%", 280,
            colors=[m.BLUE], signed=True), 280)
    ui.footer(
        "Strong fundamentals are a starting point, not a verdict. Use these leads to investigate "
        "earnings durability, cash generation, balance-sheet detail and capital allocation."
    )
