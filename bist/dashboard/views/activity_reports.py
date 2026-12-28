import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m

# Clicking one of these filters the other visuals by that column. The report's author
# excluded the theme and coverage charts from cross-filtering, so they ignore clicks.
SOURCES = {
    "tone_trend": "period_key", "tone_topic": "category", "event_types": "event_type",
    "tone_sector": "sector_name",
}


def _filters(data, facts):
    ui.sidebar("Activity reports", "Slice the reports")
    periods = sorted(facts["period_key"].dropna().unique(), reverse=True)
    chosen = {
        "period_key": ui.pick_many(
            "Report period", periods, "f_act_period", ["2026Q3", "2026Q2", "2026Q1"])
    }
    sectors = ui.pick_sectors(data, "act")
    chosen["category"] = ui.pick_many("Topic", sorted(facts["category"].unique()), "f_act_topic")
    chosen["sentiment"] = ui.pick_many(
        "Sentiment", sorted(facts["sentiment"].unique()), "f_act_sentiment")
    tickers = ui.pick_tickers(data, "act")
    ui.text(
        "Facts are pulled from company activity reports by a language model. Tone = share of "
        "positive minus negative facts. Q4 reports are annual and carry far more facts than the "
        "quarterly ones, so compare like with like. Duplicates are removed.", "side-note",
    )
    return chosen, m.company_ids(data, sectors, tickers), sectors


def _clicked(data, facts, skip=None):
    """Facts left after the clicks in every selectable chart except `skip`."""
    for key, column in SOURCES.items():
        values = ui.picked(key)
        if key == skip or not values:
            continue
        if column == "sector_name":
            facts = facts[facts["company_id"].isin(m.company_ids(data, sectors=values))]
        else:
            facts = facts[facts[column].isin(values)]
    return facts


def _count(series):
    counts = series.value_counts().rename_axis("name").reset_index(name="count")
    return counts.sort_values(["count", "name"], ascending=[False, True])


def _charts(data, facts):
    left, right = st.columns([689, 669], gap="small")
    with left:
        rows = m.tone_by(_clicked(data, facts, "tone_trend"), "period_key", 200)
        fig = charts.lines(
            rows["period_key"], {"Net tone": rows["tone"]}, 300, "+.0%", "+.1%", labels=True,
            width=3)
        fig.update_xaxes(range=[-0.4, max(len(rows), 1) - 0.6])
        ui.chart("tone_trend", "Net tone by report period · periods with 200+ facts", fig, 300,
                 select=True)
    with right:
        rows = m.tone_by(_clicked(data, facts, "tone_topic"), "category", 30)
        rows = rows.sort_values("tone", ascending=False)
        ui.chart("tone_topic", "Net tone by topic · 30+ facts", charts.bars(
            rows["category"], {"Net tone": rows["tone"]}, "+.0%", 300, signed=True), 300, select=True)
    left, right = st.columns([689, 669], gap="small")
    with left:
        themes = data["themes"]
        rows = _count(themes.loc[themes["fact_id"].isin(facts["fact_id"]), "theme"])
        ui.chart("themes", "What reports talk about · theme mentions", charts.bars(
            rows["name"], {"Mentions": rows["count"]}, ",", 420, limit=26), 420)
    with right:
        rows = _count(_clicked(data, facts, "event_types")["event_type"])
        ui.chart("event_types", "Event types", charts.bars(
            rows["name"], {"Facts": rows["count"]}, ",", 420, limit=26), 420, select=True)


def _coverage(data, ids):
    rows = data["coverage"]
    if ids is not None:
        rows = rows[rows["company_id"].isin(ids)]
    ui.section("How much has been read so far")
    total, extracted = len(rows), int(rows["extracted"].fillna(0).sum())
    ui.cards([
        ("Reports filed since 2025", f"{total:,}"),
        ("Downloaded", f"{rows['downloaded'].fillna(0).sum():,.0f}"),
        ("Facts extracted for", f"{extracted:,}"),
        ("Share processed", m.pct(extracted / total, 0) if total else "n/a"),
    ])
    grouped = rows.groupby("period_key")
    counts = grouped[["downloaded", "extracted"]].sum().assign(filed=grouped.size())
    ui.chart("act_coverage", "Reports by period · filed, downloaded, processed", charts.columns(
        counts.index, {
            "Filed": counts["filed"], "Downloaded": counts["downloaded"],
            "Processed": counts["extracted"],
        }, 280, ",", colors=["#BFE2D7", "#5FB59C", m.GREEN], labels=True), 280)


def _numbers(data, ids):
    ui.section("Numbers companies report")
    values = data["act_metrics"]
    if ids is not None:
        values = values[values["company_id"].isin(ids)]
    names = data["companies"].set_index("company_id")["symbol"]
    rows = values.assign(symbol=values["company_id"].map(names)).pivot_table(
        index="symbol", columns="metric", values="value", aggfunc="max")
    rows = rows.reindex(columns=["employees", "utilization", "net_zero_year"]).reset_index()
    rows["utilization"] = rows["utilization"] / 100
    rows = rows.sort_values(["employees", "symbol"], ascending=[False, True], na_position="last")
    left, right = st.columns([913, 445], gap="small")
    with left:
        ui.table("numbers", rows, {
            "symbol": ui.TEXT("Ticker"),
            "employees": ui.NUMBER("Employees", format="localized", step=1),
            "utilization": ui.percent("Capacity utilization", 0),
            "net_zero_year": ui.NUMBER("Net-zero target", format="%d"),
        }, height=360)
    with right:
        ui.text(
            "Latest value each company reported, pulled from report text. Only employees, "
            "capacity utilisation and net-zero target years are shown because other figures mix "
            "units and group-level totals. Not filtered by report period."
        )


def render(data):
    unique = data["facts"][~data["facts"]["is_duplicate"].astype(bool)]
    with st.sidebar:
        chosen, ids, sectors = _filters(data, unique)
    facts = unique
    for column, values in chosen.items():
        facts = facts[facts[column].isin(values)] if values else facts
    if ids is not None:
        facts = facts[facts["company_id"].isin(ids)]
    clicked = _clicked(data, facts)

    context = "No extracted facts for this selection"
    if len(clicked):
        context = (
            f"{len(clicked):,} facts from {clicked['document_id'].nunique():,} reports across "
            f"{clicked['company_id'].nunique():,} companies · tone = (positive − negative) ÷ all "
            "facts · machine-extracted, check the source quote"
        )
    ui.header("Reports / what companies say they are doing", "What the activity reports reveal",
              context)
    ui.cards([
        ("Facts extracted", f"{len(clicked):,}"),
        ("Companies covered", f"{clicked['company_id'].nunique():,}"),
        ("Net tone", m.pct(m.net_tone(clicked["sentiment"]) if len(clicked) else None, 0, True)),
        ("High-impact facts (6+ of 10)", f"{(clicked['magnitude'] >= 6).sum():,}"),
    ])
    coverage = data["coverage"]
    if ids is not None:
        coverage = coverage[coverage["company_id"].isin(ids)]
    done = coverage[coverage["extracted"] == 1]
    ui.text(
        f"{done['company_id'].nunique():,} of {coverage['company_id'].nunique():,} companies with "
        f"2025+ activity reports have extracted facts · {len(done):,} of {len(coverage):,} "
        "disclosures processed so far. Read the tone as a sample, not the whole market.", "band",
    )
    _charts(data, facts)

    ui.section("Strongest disclosures")
    ui.table("strongest", clicked.sort_values(
        ["magnitude", "symbol", "period_key"], ascending=[False, True, True]), {
        "symbol": ui.TEXT("Ticker", width=80),
        "period_key": ui.TEXT("Period", width=80),
        "category": ui.label("Topic", width=110),
        "event_type": ui.label("Event", width=150),
        "sentiment": ui.pill("Sentiment", width=95),
        "magnitude": ui.level("Impact", 10, width=110),
        "novelty": ui.label("Novelty", width=100),
        "quote_check": ui.pill("Quote", width=100),
        "info": ui.TEXT("What the report says", width="large"),
    }, height=520)

    ui.section("Company scorecard")
    left, right = st.columns([913, 445], gap="small")
    with left:
        ui.table("scorecard", m.report_scorecard(clicked, data["companies"]), {
            "symbol": ui.TEXT("Ticker"),
            "facts": ui.NUMBER("Facts", format="%d"),
            "tone": ui.percent("Net tone", 0, signed=True),
            "high": ui.NUMBER("High impact", format="%d"),
            "risk": ui.NUMBER("Risk facts", format="%d"),
            "outlook": ui.percent("Forward-looking", 0),
            "fresh": ui.percent("New information", 0),
            "verified": ui.percent("Quotes verified", 0),
        }, height=480)
    with right:
        members = data["sectors"]
        if sectors:
            members = members[members["sector_name"].isin(sectors)]
        rows = _clicked(data, facts, "tone_sector").merge(members, on="company_id")
        rows = m.tone_by(rows, "sector_name", 100).sort_values("tone", ascending=False)
        ui.chart("tone_sector", "Net tone by sector · 100+ facts", charts.bars(
            rows["sector_name"], {"Net tone": rows["tone"]}, "+.0%", 454, signed=True), 454, select=True)
    _numbers(data, ids)
    _coverage(data, ids)
    ui.footer(
        "Facts are machine-extracted from activity reports and may contain errors; use the source "
        "quote and the filing before relying on them. Not investment advice."
    )
