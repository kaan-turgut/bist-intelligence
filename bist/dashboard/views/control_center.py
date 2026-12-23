import streamlit as st

from bist.dashboard import charts, ui
from bist.dashboard import metrics as m

MISSING = m.RED


def _filters(data):
    ui.sidebar("Market intelligence", "Control filters")
    period = ui.pick_period(data, "control", "Reporting period")
    ui.text("No selection uses the latest completed calendar quarter.", "side-note")
    universe = ui.pick_universe("control")
    status = ui.pick("Checklist status", m.STATUSES, "f_control_status", m.ALL)
    tickers = ui.pick_tickers(data, "control")
    ui.text("The coverage standard", "side-heading")
    ui.text(
        "Complete = all 3 statements\nPartial = 1–2 statements\nMissing = no statements",
        "side-note",
    )
    return period, universe, status, tickers


def _statements(scope):
    total = len(scope)
    counts = scope["status"].value_counts()
    complete, partial, missing = (
        int(counts.get(name, 0)) for name in ("Complete", "Partial", "Missing")
    )

    def share(count):
        return count / total if total else None

    ui.cards([
        ("Companies in scope", f"{total:,}", {"share": 1 if total else None}),
        ("Complete · 3 / 3", f"{complete:,}", {"color": m.GREEN, "share": share(complete)}),
        ("Partial · 1–2 / 3", f"{partial:,}", {"color": m.AMBER, "share": share(partial)}),
        ("Missing · 0 / 3", f"{missing:,}", {"color": MISSING, "share": share(missing)}),
    ], size=32, height=114)
    left, right = st.columns([325, 1034], gap="small")
    with left:
        ui.card("Complete coverage", m.pct(complete / total) if total else "n/a", m.GREEN, 44, 170,
                share=share(complete))
        attention = partial + missing
        if not total:
            note = "No companies in scope — check index membership"
        elif not attention:
            note = "All companies have all three statements"
        else:
            note = f"{attention} companies need attention"
        ui.text(note, "band")
    with right:
        names = ["Balance sheet", "Cash flow", "Income statement"]
        available = [int(scope[name].sum()) for name in names]
        ui.chart("availability", "Statement availability · company counts", charts.stacked_bars(
            names, {"Available": available, "Missing": [total - n for n in available]},
            [m.GREEN, "#F3C6CC"], 174), 174)


def _checklist(scope, outside, status):
    shown = scope[m.status_mask(scope, status)].sort_values(["progress", "symbol"])
    note = f" · {outside} not yet listed" if outside else ""
    ui.section("Company checklist",
               f"{len(shown)} companies shown · {status} · Missing first{note}")
    rows = shown.assign(**{
        name: shown[name].map({True: "Available", False: "Missing"}) for name in m.STATEMENTS
    })
    ui.table("checklist", rows, {
        "symbol": ui.TEXT("Ticker"),
        "kap_member_title": ui.TEXT("Company", width="medium"),
        "status": ui.pill("Status"),
        "Balance sheet": ui.pill("Balance sheet"),
        "Income statement": ui.pill("Income statement"),
        "Cash flow": ui.pill("Cash flow"),
        "activity": ui.TEXT("Activity report"),
        "progress": ui.TEXT("Coverage"),
        "latest": ui.TEXT("Latest data"),
        "follow_up": ui.TEXT("Follow-up"),
    }, height=332, row_height=38)
    ui.text(
        "Every company in scope was already listed in this period" if not outside else
        f"{outside:,} {'company is' if outside == 1 else 'companies are'} left out because they "
        "listed after this period and have no data for it",
    )


def _reports(scope, period):
    filed, downloaded, processed = (
        int(scope[name].sum()) for name in ("filed", "downloaded", "processed")
    )
    ui.section("Activity report completeness")
    ui.text(
        f"{filed:,} of {len(scope):,} companies filed an activity report for {m.slash(period)} · "
        f"{downloaded:,} downloaded · {processed:,} have extracted facts",
    )
    ui.cards([
        ("Report filed", f"{filed:,}"),
        ("Report downloaded", f"{downloaded:,}"),
        ("Facts extracted", f"{processed:,}"),
        ("Share of scope processed", m.pct(processed / len(scope)) if len(scope) else "n/a"),
    ], height=92)


def _health(runs):
    ui.section("Pipeline and data-quality health")
    ui.text(
        "Last 30 days of pipeline runs. Warnings and errors count data-quality checks that "
        "flagged rows, not the rows themselves."
    )
    success = runs.loc[runs["status"] == "succeeded", "finished_at"].max()
    ui.cards([
        ("Last successful run",
         "none in 30 days" if m.missing(success) else f"{success:%d %b %H:%M}", {"size": 26}),
        ("Failed runs", f"{(runs['status'] == 'failed').sum():,}"),
        ("Data-quality errors flagged", f"{int(runs['dq_errors'].sum()):,}"),
        ("Data-quality warnings flagged", f"{int(runs['dq_warnings'].sum()):,}"),
    ], height=92)
    ui.table("health", runs.sort_values("started_at", ascending=False), {
        "started_at": st.column_config.DatetimeColumn("Started", format="DD MMM YYYY HH:mm"),
        "pipeline_name": ui.TEXT("Pipeline"),
        "status": ui.pill("Status"),
        "duration_min": ui.NUMBER("Minutes", format="%.1f"),
        "dq_errors": ui.NUMBER("DQ errors", format="%d"),
        "dq_warnings": ui.NUMBER("DQ warnings", format="%d"),
        "error_text": ui.TEXT("Error", width="large"),
    }, height=200, row_height=34)


def render(data):
    with st.sidebar:
        selected, universe, status, tickers = _filters(data)
    period = selected or m.last_closed_quarter(data["today"])
    companies = m.checklist(data, period, universe, tickers)
    scope = companies[companies["in_scope"]]

    ui.header(
        "Data operations / coverage monitor", "Financial statement control center",
        f"{m.slash(period)}  ·  {universe}  ·  Statement availability",
    )
    _statements(scope)
    _checklist(scope, int((~companies["in_scope"]).sum()), status)
    _reports(scope, period)
    _health(data["health"])
    ui.footer(
        "Availability = active statement observations in the database. Complete means statement "
        "presence; it does not certify every line item."
    )
