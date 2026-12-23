"""Shared page furniture: styling, sidebar, cards, chart cards and tables."""

from html import escape

import pandas as pd
import streamlit as st

from bist.dashboard import charts
from bist.dashboard import metrics as m

# Quarters the Power BI file was saved with. Clearing a selection means "latest available".
SAVED_PERIODS = {
    "radar": "2026Q3", "sectors": "2026Q2", "quality": "2026Q2", "real": "2026Q2",
    "control": "2025Q4",
}

CSS = """
<style>
:root {--ink: #14213D; --muted: #64708A; --line: #E3E8F0; --accent: #0A8063;
  --shadow: 0 1px 2px rgba(20,33,61,.04), 0 4px 14px rgba(20,33,61,.04);}
[data-testid="stApp"], [data-testid="stMain"] {background: #F5F7FA;}
[data-testid="stHeader"] {background: transparent; height: 0; min-height: 0;}
[data-testid="stToolbar"], [data-testid="stDecoration"] {display: none;}
[data-testid="stMainBlockContainer"] {padding: 1rem 2.25rem 2rem; max-width: 1640px;}
[data-testid="stMain"] {font-variant-numeric: tabular-nums;}

/* Sidebar */
[data-testid="stSidebar"] {border-right: 0;}
[data-testid="stSidebarHeader"] {height: 1rem; padding: 0;}
[data-testid="stSidebarUserContent"] {padding: .5rem 1.25rem 1.5rem;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap: .85rem;}
.side-brand {display: flex; align-items: center; gap: 11px; padding-bottom: 16px;
  border-bottom: 1px solid #24324D;}
.side-brand .mark {display: flex; align-items: flex-end; gap: 3px; width: 36px; height: 36px;
  padding: 9px 8px; border-radius: 10px; background: linear-gradient(145deg, #12A583, #0A6E58);}
.side-brand .mark i {flex: 1; border-radius: 1.5px; background: #FFF;}
.side-brand b {display: block; font-size: 15.5px; white-space: nowrap; letter-spacing: .01em; color: #FFF; line-height: 1.2;}
.side-brand span {font-size: 12px; color: #8FA0BF;}
.side-heading {font-size: 12px; font-weight: 600; color: #8FA0BF; margin-top: 4px;}
.side-note {font-size: 12px; line-height: 1.55; color: #8FA0BF; white-space: pre-line;}
.side-stat {display: flex; justify-content: space-between; align-items: baseline; gap: 10px;
  padding-bottom: 9px; border-bottom: 1px solid #24324D; font-variant-numeric: tabular-nums;}
.side-stat .t {font-size: 12px; color: #8FA0BF; line-height: 1.35;}
.side-stat .t span {display: block; font-size: 11px; opacity: .8;}
.side-stat .v {font-size: 16px; font-weight: 600; color: #FFF; white-space: nowrap;}
[data-testid="stSidebar"] label p {font-size: 12.5px; color: #B8C4DA;}
[data-testid="stSidebar"] [data-baseweb="tag"] {background: #2A3C5E; color: #FFF;}

/* Page navigation */
.st-key-nav {background: #FFF; border: 1px solid var(--line); border-radius: 12px; padding: 5px;
  box-shadow: var(--shadow); gap: 2px;}
[class*="st-key-nav_"] a {padding: 6px 11px; border-radius: 8px; gap: 6px; margin: 0;
  background: transparent; transition: background .15s;}
[class*="st-key-nav_"] a:hover {background: #F1F4F8;}
[class*="st-key-nav_"] a p {font-size: 13px; font-weight: 500; color: var(--muted);
  white-space: nowrap;}
[class*="st-key-nav_"] a [data-testid="stIconMaterial"] {font-size: 17px; color: #8C98AE;}
[class*="st-key-nav_on"] a, [class*="st-key-nav_on"] a:hover {background: #E6F4EF;}
[class*="st-key-nav_on"] a p {color: #076650; font-weight: 600;}
[class*="st-key-nav_on"] a [data-testid="stIconMaterial"] {color: var(--accent);}
@media (max-width: 1420px) {[class*="st-key-nav_"] a {padding: 6px 7px; gap: 4px;}}
@media (max-width: 1300px) {[class*="st-key-nav_"] a > :has([data-testid="stIconMaterial"]) {
  display: none;}}

/* Text */
.hero {padding: 10px 0 2px;}
.hero .eyebrow {font-size: 12.5px; font-weight: 600; color: var(--accent);}
.hero h1 {font-size: 32px; font-weight: 700; letter-spacing: -.022em; line-height: 1.2;
  color: var(--ink); padding: 0; margin: 3px 0 6px; text-wrap: balance;}
.hero .context {font-size: 14px; color: var(--muted); line-height: 1.5;}
.section {font-size: 19px; font-weight: 650; letter-spacing: -.012em; color: var(--ink);
  margin-top: 16px;}
.section span {font-size: 13px; font-weight: 400; letter-spacing: 0; color: var(--muted);
  margin-left: 10px;}
.note {font-size: 13px; color: var(--muted); line-height: 1.55;}
.band {display: flex; gap: 9px; align-items: center; font-size: 13px; line-height: 1.45;
  color: #41506B; background: #EAEFF6; border-radius: 8px; padding: 8px 14px;}
.band::before {content: "i"; flex: none; width: 16px; height: 16px; border-radius: 50%;
  background: #6F82A8; color: #FFF; font-size: 11px; font-weight: 700; line-height: 16px;
  text-align: center;}
.footer {font-size: 12px; color: var(--muted); line-height: 1.55; border-top: 1px solid var(--line);
  margin-top: 14px; padding-top: 12px;}

/* Cards */
.card, .panel, .verdict, [class*="st-key-card_"] {background: #FFF; border: 1px solid var(--line);
  border-radius: 12px; box-shadow: var(--shadow);}
.card {padding: 14px 18px; display: flex; flex-direction: column;}
.card .t {font-size: 13px; font-weight: 600; color: #41506B; line-height: 1.35;}
.card .t span, .chart-title span {font-weight: 400; color: var(--muted);}
.card .t span {display: block; font-size: 12px;}
.card .v {flex: 1; display: flex; align-items: flex-end; font-weight: 680; letter-spacing: -.02em;
  line-height: 1.18;}
.meter {height: 5px; border-radius: 3px; background: #EBEFF5; overflow: hidden; margin-top: 7px;}
.meter.none {background: none;}
.meter i {display: block; height: 100%; border-radius: 3px;}
.verdict {display: flex; align-items: center; gap: 14px 30px; flex-wrap: wrap; padding: 16px 20px;
  border-color: color-mix(in srgb, var(--c) 28%, #FFF);
  background: color-mix(in srgb, var(--c) 6%, #FFF);}
.verdict .status {font-size: 17px; font-weight: 700; color: var(--c);}
.verdict .detail {font-size: 13px; color: #41506B; margin-top: 3px; max-width: 62ch;}
.verdict ul {display: flex; flex-wrap: wrap; gap: 8px; list-style: none; margin: 0;
  padding: 0;}
.verdict > div {flex: 1 1 380px;}
.verdict li {font-size: 13px; font-weight: 600; color: var(--ink); background: #FFF; margin: 0;
  border: 1px solid color-mix(in srgb, var(--c) 22%, #FFF); border-radius: 8px; padding: 6px 11px;}
.panel {padding: 18px 22px; display: flex; flex-direction: column;}
.panel h4 {font-size: 16px; font-weight: 650; padding: 0; margin: 0 0 6px; color: var(--ink);}
.panel .rule {flex: 1; display: flex; align-items: center; gap: 12px; font-size: 14px;
  color: #41506B; border-bottom: 1px solid #EEF1F6;}
.panel .rule b {margin-left: auto; font-weight: 650; color: #076650; background: #E6F4EF;
  border-radius: 6px; padding: 3px 9px;}
.panel .how {font-size: 12px; color: var(--muted); line-height: 1.5; margin-top: 12px;}
[class*="st-key-card_"] {padding: 14px 16px 10px; gap: .35rem;}
.chart-title {font-size: 14px; font-weight: 650; color: var(--ink); line-height: 1.4;}
.legend {display: flex; flex-wrap: wrap; gap: 3px 16px; font-size: 12px; color: var(--muted);}
.legend i {display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px;}
</style>
"""


def html(markup):
    st.html(markup)


def text(content, css="note"):
    html(f'<div class="{css}">{escape(content)}</div>')


def _split(title):
    """'Name · qualifier' with the qualifier set in a lighter style."""
    name, _, rest = title.partition(" · ")
    return escape(name) + (f" <span>{escape(rest)}</span>" if rest else "")


def section(title, caption=None):
    extra = f"<span>{escape(caption)}</span>" if caption else ""
    html(f'<div class="section">{escape(title)}{extra}</div>')


def navigation():
    with st.container(key="nav", horizontal=True, gap=None):
        for i, (label, page) in enumerate(st.session_state["_pages"]):
            state = "on" if page.url_path == st.session_state["_active"] else "off"
            with st.container(key=f"nav_{state}_{i}", width="content"):
                st.page_link(page, label=label)


def header(eyebrow, title, context):
    navigation()
    html(
        f'<div class="hero"><div class="eyebrow">{escape(eyebrow)}</div>'
        f'<h1>{escape(title)}</h1><div class="context">{escape(context)}</div></div>'
    )


def footer(content):
    text(content, "footer")


# ---------------------------------------------------------------- sidebar


def sidebar(caption, heading):
    html(
        '<div class="side-brand"><div class="mark"><i style="height:45%"></i>'
        '<i style="height:70%"></i><i style="height:100%"></i></div>'
        f"<div><b>BIST Intelligence</b><span>{escape(caption)}</span></div></div>"
    )
    text(heading, "side-heading")


def _default(key, value):
    if key not in st.session_state:
        st.session_state[key] = value


def pick(label, options, key, default=None, clearable=False, **kwargs):
    """Single-select slicer. Clearable ones return None when emptied."""
    options = list(options)
    _default(key, default if default in options else None if clearable else options[0])
    if st.session_state[key] is not None and st.session_state[key] not in options:
        st.session_state[key] = None if clearable else options[0]
    index = None if clearable else 0
    return st.selectbox(label, options, index=index, key=key, placeholder="Latest", **kwargs)


def pick_many(label, options, key, default=()):
    options = list(options)
    _default(key, [value for value in default if value in options])
    st.session_state[key] = [value for value in st.session_state[key] if value in options]
    return st.multiselect(label, options, key=key, placeholder="All", format_func=charts.words)


def pick_period(data, page, label="Financial period"):
    options = m.period_options(data["today"])
    return pick(label, options, f"f_{page}_period", SAVED_PERIODS[page], clearable=True)


def pick_universe(page):
    return pick("Company universe", m.UNIVERSES, f"f_{page}_universe", m.ALL)


def pick_sectors(data, page):
    return pick_many("Sector", sorted(data["sectors"]["sector_name"].unique()), f"f_{page}_sector")


def symbols(data):
    return sorted(data["companies"]["symbol"].dropna())


def pick_tickers(data, page):
    return pick_many("Ticker", symbols(data), f"f_{page}_ticker")


def current_screen():
    """Thresholds set on the Value Radar page; other pages read the same screen."""
    state = st.session_state
    return m.Screen(
        margin=state.get("f_thr_margin", 10) / 100,
        current=state.get("f_thr_current", 15) / 10,
        liabilities=state.get("f_thr_liabilities", 60) / 100,
        growth=state.get("f_thr_growth", 0) / 100,
        signals=state.get("f_thr_signals", 3),
    )


# ---------------------------------------------------------------- cards


def card(title, value, color=m.NAVY, size=30, height=114, share=None, spacer=False):
    """A figure with an optional 0-1 `share` drawn as a meter; `spacer` keeps its room free."""
    extra = '<div class="meter none"></div>' if spacer else ""
    if share is not None and not m.missing(share):
        width = 100 * min(max(share, 0), 1)
        extra = f'<div class="meter"><i style="width:{width:.1f}%;background:{color}"></i></div>'
    html(
        f'<div class="card" style="height:{height}px"><div class="t">{_split(title)}</div>'
        f'<div class="v" style="color:{color};font-size:{size}px">{escape(str(value))}</div>'
        f"{extra}</div>"
    )


def cards(items, **kwargs):
    """A row of equal cards; items are (title, value) or (title, value, overrides)."""
    meters = any(extra and extra[0].get("share") is not None for _, _, *extra in items)
    for column, (title, value, *extra) in zip(st.columns(len(items), gap="small"), items,
                                              strict=True):
        with column:
            card(title, value, **{"spacer": meters, **kwargs, **(extra[0] if extra else {})})


def side_card(title, value):
    html(
        f'<div class="side-stat"><div class="t">{_split(title)}</div>'
        f'<div class="v">{escape(value)}</div></div>'
    )


# ---------------------------------------------------------------- charts and tables


def chart(key, title, fig, height, legend=(), select=False):
    """A titled white card; figures taller than `height` scroll inside it."""
    if select:
        charts.make_clickable(fig)
    with st.container(key=f"card_{key}"):
        text_title = f'<div class="chart-title">{_split(title)}</div>'
        items = "".join(
            f'<span><i style="background:{color}"></i>{escape(label)}</span>'
            if color else f"<span>{escape(label)}</span>" for color, label in legend
        )
        html(text_title + (f'<div class="legend">{items}</div>' if items else ""))
        tall = fig.layout.height > height
        with st.container(height=height if tall else "content", border=False):
            st.plotly_chart(
                fig, key=f"x_{key}", theme=None, config=charts.CONFIG, height=int(fig.layout.height),
                on_select="rerun" if select else "ignore", selection_mode="points",
            )


def picked(key):
    """Keys of the marks clicked in a selectable chart (first customdata item, or x)."""
    state = st.session_state.get(f"x_{key}")
    points = state["selection"]["points"] if state else []
    return [p["customdata"][0] if p.get("customdata") else p["x"] for p in points]


NUMBER = st.column_config.NumberColumn
TEXT = st.column_config.TextColumn


def percent(label, digits=1, signed=False, width=None):
    """For fractions; `table` multiplies these columns by 100 first."""
    column = NUMBER(label, format=f"%{'+' if signed else ''}.{digits}f%%", width=width)
    column["scale"] = (100, digits)
    column["signed"] = signed
    return column


def level(label, top, format="%d", width=None):
    """A 0-to-`top` number drawn as a small bar."""
    return st.column_config.ProgressColumn(
        label, min_value=0, max_value=top, format=format, width=width, color=m.GREEN)


GOOD, FAIR, BAD, PLAIN = "#CDEBE1", "#FBE6C5", "#F8D3D8", "#E6EAF1"
PILLS = {
    "Cash-backed": GOOD, "Mixed": FAIR, "Profit without cash": BAD, "Loss, cash positive": FAIR,
    "Loss, cash negative": BAD, "Real growth": GOOD, "Inflation illusion": FAIR,
    "Shrinking": BAD, "positive": GOOD, "negative": BAD, "neutral": PLAIN, "mixed": FAIR,
    "Complete": GOOD, "Partial": FAIR, "Missing": BAD, "Available": GOOD, "Verified": GOOD,
    "Unverified": FAIR, "succeeded": GOOD, "failed": BAD, "running": FAIR,
}


def pill(label, width=None):
    """A status word on a tinted background (see PILLS)."""
    column = st.column_config.MultiselectColumn(
        label, options=list(PILLS), color=list(PILLS.values()), width=width)
    column["pill"] = True
    return column


def label(name, width=None):
    """A database code such as capex_plan, shown as words."""
    column = TEXT(name, width=width)
    column["words"] = True
    return column


def _sign_css(values):
    return [
        "" if pd.isna(v) or v == 0 else f"color: {m.GREEN if v > 0 else m.RED}" for v in values
    ]


def times(label, digits=1, width=None):
    return NUMBER(label, format=f"%.{digits}fx", width=width)


def table(key, frame, columns, height, row_height=36):
    """Show `columns` ({column: column_config}) of a frame. Headers sort, like Power BI."""
    frame = frame[list(columns)].reset_index(drop=True)
    config, signed, pills = {}, [], []
    for name, column in columns.items():
        column = dict(column)
        scale = column.pop("scale", None)
        if scale:
            # Rounding here also turns -0.0 into 0.0, so no cell reads "-0.0%".
            frame[name] = (frame[name].astype(float) * scale[0]).round(scale[1]) + 0.0
        if column.pop("signed", False):
            signed.append(name)
        if column.pop("words", False):
            frame[name] = frame[name].map(charts.words, na_action="ignore")
        if column.pop("pill", False):
            pills.append(name)
        config[name] = column
    for name in frame.columns:
        if pd.api.types.is_object_dtype(frame[name]) or pd.api.types.is_string_dtype(frame[name]):
            frame[name] = frame[name].fillna("")
    for name in pills:
        frame[name] = [[value] if value else [] for value in frame[name]]
    if signed:
        frame = frame.style.apply(_sign_css, subset=signed)
    with st.container(key=f"card_{key}"):
        st.dataframe(
            frame, key=f"x_{key}", height=height, hide_index=True, column_config=config,
            row_height=row_height, placeholder="",
        )
