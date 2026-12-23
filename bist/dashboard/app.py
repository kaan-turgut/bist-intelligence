"""Page setup, data loading and navigation."""

from datetime import date
from functools import partial

import psycopg
import streamlit as st

from bist.dashboard import metrics, ui
from bist.dashboard.data import load_tables
from bist.dashboard.views import (
    activity_reports,
    company,
    compare,
    control_center,
    earnings_quality,
    real_nominal,
    sectors,
    value_radar,
)

PAGES = [
    ("Value Radar", "Value Radar", "value-radar", value_radar, "radar"),
    ("Company", "Company Profile", "company", company, "domain"),
    ("Sectors", "Sector Compare", "sectors", sectors, "category"),
    ("Earnings Quality", "Earnings Quality", "earnings-quality", earnings_quality, "payments"),
    ("Real vs Nominal", "Real vs Nominal", "real-vs-nominal", real_nominal, "trending_up"),
    ("Compare", "Compare", "compare", compare, "compare_arrows"),
    ("Activity Reports", "Activity Reports", "activity-reports", activity_reports, "description"),
    ("Control Center", "Control Center", "control-center", control_center, "fact_check"),
]


@st.cache_resource(ttl="1h", max_entries=1, show_spinner="Loading data from PostgreSQL…")
def _load(today):
    """Shared by every session, so pages must never modify these frames."""
    data = load_tables()
    data["quotes"] = metrics.price_quote(data["prices"], today)
    data["today"] = today
    return data


def _render(view):
    try:
        data = _load(date.today())
    except (psycopg.Error, RuntimeError) as exc:
        st.error(
            "Could not load the `bist_finance` database. Check that PostgreSQL is running and "
            f"that `BIST_FINANCE_DSN` is set. ({type(exc).__name__})"
        )
        st.stop()
    view.render(data)
    with st.sidebar:
        if st.button("Refresh data", width="stretch", icon=":material/refresh:"):
            _load.clear()
            st.rerun()


def main():
    st.set_page_config(
        page_title="BIST Dashboard", page_icon="📈", layout="wide",
        initial_sidebar_state="expanded",
    )
    st.html(ui.CSS)
    # Streamlit drops the state of widgets that are not on the current page. Writing filter
    # values back keeps every page's slicers as they were, like in Power BI.
    for key in list(st.session_state):
        if str(key).startswith("f_"):
            st.session_state[key] = st.session_state[key]

    pages = [
        st.Page(partial(_render, view), title=title, url_path=path, default=i == 0,
                icon=f":material/{icon}:")
        for i, (_, title, path, view, icon) in enumerate(PAGES)
    ]
    current = st.navigation(pages, position="hidden")
    st.session_state["_pages"] = [
        (label, page) for (label, *_), page in zip(PAGES, pages, strict=True)
    ]
    st.session_state["_active"] = current.url_path
    current.run()
