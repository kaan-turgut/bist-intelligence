"""Dashboard metrics and pages on a small synthetic data set; no database needed."""

from datetime import date

import pandas as pd
import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

from bist.dashboard import app, charts, queries
from bist.dashboard import metrics as m
from bist.dashboard.data import TABLES, normalize

TODAY = date(2026, 11, 17)
QUARTERS = [f"{year}Q{quarter}" for year in range(2023, 2027) for quarter in range(1, 5)][:15]


def _companies():
    # LEAD passes every rule, WEAK none, BANK is not industrial, LATE lists after the period.
    return pd.DataFrame({
        "company_id": [1, 2, 3, 4], "symbol": ["LEAD", "WEAK", "BANK", "LATE"],
        "kap_member_title": ["Lead A.Ş.", "Weak A.Ş.", "Bank A.Ş.", "Late A.Ş."],
        "financial_type": ["SIR", "SIR", "BNK", None], "instrument_listing_date": None,
    })


def make_data():
    inputs = {
        1: {"operating_margin_q": 0.2, "liabilities_assets": 0.3, "current_ratio": 2.0,
            "real_sales_yoy": 0.1},
        2: {"operating_margin_q": -0.1, "liabilities_assets": 0.9, "current_ratio": 0.5,
            "real_sales_yoy": -0.2},
        3: {"operating_margin_q": None, "liabilities_assets": 0.8, "current_ratio": None,
            "real_sales_yoy": None},
    }
    keys = [(company, key) for company in inputs for key in QUARTERS]
    base = pd.DataFrame(keys, columns=["company_id", "period_key"])
    days = pd.date_range("2024-12-01", "2026-11-13", freq="B")
    data = {
        "companies": _companies(),
        "sectors": pd.DataFrame({
            "company_id": [1, 1, 2, 3], "sector_name": ["TECH", "MAKERS", "MAKERS", "BANKS"]}),
        "indexes": pd.DataFrame({"company_id": [1], "index_name": ["BIST 100"]}),
        "listing": pd.DataFrame({
            "company_id": [1, 2, 3, 4], "listing_date": [None, None, None, "2026-10-15"]}),
        "shares": pd.DataFrame({
            "company_id": [1, 2, 3, 3], "total_shares": [1e9, 5e6, 1e6, 2e6],
            "free_float_ratio": [25.0, 0.4, 30.0, 30.0]}),
        "statements": pd.concat([
            pd.DataFrame({"company_id": c, "period_key": key, "statement_type": kind,
                          "observation_count": 5}, index=[0])
            for c, key in keys
            for kind in (["balance_sheet"] if c == 3 else
                         ["balance_sheet", "income_statement", "cash_flow"])
        ]),
        "investor": base.assign(
            **{name: base["company_id"].map(lambda c, n=name: inputs[c][n]) for name in inputs[1]},
            period_end=[m.period_end(key) for key in base["period_key"]],
            pe_ttm=[8.0 if c == 1 else None for c in base["company_id"]], roe_q=0.02, roe_ttm=0.1,
            price_date="2026-11-13",
        ),
        "valuation": base.assign(pe_best=9.0, pe_quality="estimated"),
        "quality": base.assign(
            ni_ttm=[1e9 if c == 1 else -1e8 for c in base["company_id"]], cfo_ttm=6e8,
            fcf_ttm=1e8, cash_conversion=[0.6 if c == 1 else None for c in base["company_id"]],
            fcf_margin=0.05),
        "real_nominal": base.assign(
            nominal_yoy=0.4, usd_yoy=0.05,
            real_yoy=[0.1 if c == 1 else -0.2 for c in base["company_id"]]),
        "profit": base.assign(
            net_profit_q=[3e8 if c == 1 else -2e7 for c in base["company_id"]],
            net_profit_q_ly=1e8, op_profit_q=2e8,
            net_profit_ttm=[1e9 if c == 1 else -1e8 for c in base["company_id"]],
            op_profit_ttm=8e8, revenue_ttm=5e9, net_margin_ttm=0.2, equity=4e9,
            profitable_quarters=[4 if c == 1 else 0 for c in base["company_id"]],
            quarters_seen=4, price_base="2026-10"),
        "prices": pd.concat([
            pd.DataFrame({
                "company_id": c, "price_date": days, "close": range(100, 100 + len(days)),
                "volume": 5e6, "close_real": 200.0, "real_base_ym": 202610})
            for c in (1, 2)
        ]),
        "facts": pd.DataFrame({
            "fact_id": range(300), "company_id": 1, "symbol": "LEAD", "document_id": 7,
            "period_key": "2026Q3", "fiscal_year": 2026, "fiscal_quarter": 3,
            "category": "strategy", "event_type": "expansion",
            "sentiment": ["positive"] * 200 + ["negative"] * 50 + ["neutral"] * 50,
            "magnitude": 7, "time_relevance": "future_outlook", "novelty": "new",
            "quote_check": "Verified", "info": "Text", "source_quote": "Quote", "page": 1,
            "is_duplicate": [False] * 299 + [True]}),
        "themes": pd.DataFrame({"fact_id": range(299), "theme": "Capex"}),
        "coverage": pd.DataFrame({
            "disclosure_index": [1, 2], "company_id": [1, 2], "period_key": "2026Q3",
            "downloaded": [1, None], "extracted": [1, 0]}),
        "filings": pd.DataFrame({
            "company_id": [1, 2], "period_key": "2025Q4", "filings": 1, "downloaded": [1, 0],
            "extracted": [1, 0]}),
        "act_metrics": pd.DataFrame({
            "company_id": [1], "metric": ["employees"], "period_key": "2026Q3", "value": [500.0]}),
        "health": pd.DataFrame({
            "run_id": [1], "pipeline_name": ["prices"], "status": ["succeeded"],
            "started_at": ["2026-11-16T10:00Z"], "finished_at": ["2026-11-16T10:05Z"],
            "duration_min": [5.0], "error_text": [None], "dq_warnings": [2], "dq_errors": [0]}),
        "active_filings": pd.DataFrame({"company_id": [3], "period_key": ["2026Q3"]}),
        "disclosures": pd.DataFrame({
            "company_id": [1], "published_at": ["2026-11-01T08:00Z"], "subject": ["Report"]}),
    }
    assert data.keys() == TABLES.keys()
    data = {name: normalize(frame.reset_index(drop=True)) for name, frame in data.items()}
    data["quotes"] = m.price_quote(data["prices"], TODAY)
    data["today"] = TODAY
    return data


@pytest.fixture(scope="module")
def data():
    return make_data()


@pytest.fixture(scope="module")
def frame(data):
    return m.radar(data, "2026Q3", TODAY).set_index("symbol")


def test_screen_signals_leads_and_notes(data, frame):
    assert list(frame.index) == ["LEAD", "WEAK", "BANK"]
    assert frame.loc["LEAD", "signals"] == 4
    assert frame.loc["LEAD", "note"] == (
        "Liquidity · Lower liabilities · Real growth · Strong margin")
    assert frame.loc["WEAK", "signals"] == 0
    assert frame.loc["WEAK", "note"] == "No screen signals"
    assert pd.isna(frame.loc["BANK", "signals"])
    assert frame.loc["BANK", "note"] == "Sector-specific lens"
    assert frame["lead"].tolist() == [True, False, False]
    strict = m.radar(data, "2026Q3", TODAY, screen=m.Screen(margin=0.3, signals=4))
    assert not strict["lead"].any()


def test_verdicts_use_period_inputs_only(frame):
    assert frame["eq_flag"].tolist() == ["Mixed", "Loss, cash positive", None]
    assert frame["rn_class"].tolist() == ["Real growth", "Inflation illusion"] * 1 + [
        "Inflation illusion"]
    assert frame["pe_shown"].tolist() == [8.0, 9.0, 9.0]
    assert frame["pe_basis"].tolist() == [
        "TTM · latest price", "Period-end · estimated", "Period-end · estimated"]


def test_universe_and_slicers(data):
    assert m.radar(data, "2026Q3", TODAY, "BIST 100")["symbol"].tolist() == ["LEAD"]
    everyone = m.radar(data, "2026Q3", TODAY)
    assert m.restrict(everyone, data, ["MAKERS"])["symbol"].tolist() == ["LEAD", "WEAK"]
    assert m.restrict(everyone, data, ["MAKERS"], ["WEAK"])["symbol"].tolist() == ["WEAK"]


def test_sector_scorecard_counts_a_company_in_each_of_its_sectors(data):
    scores = m.by_sector(m.radar(data, "2026Q3", TODAY), data).set_index("sector")
    assert scores.loc["MAKERS", ["companies", "leads", "ready"]].tolist() == [2, 1, 2]
    assert scores.loc["MAKERS", "lead_rate"] == 0.5
    assert scores.loc["MAKERS", "margin"] == pytest.approx(0.05)
    assert pd.isna(scores.loc["BANKS", "lead_rate"])


def test_price_quote_uses_lira_volume_and_survives_stale_prices(data):
    quote = data["quotes"].loc[1]
    assert quote["avg_value_20d"] == 5e6
    assert quote["off_high"] == 0
    later = m.price_quote(data["prices"], date(2026, 12, 30))
    assert later.loc[1, "ret_12m"] == quote["ret_12m"]


def test_profile_and_verdict(data):
    lead, weak = m.profile(data, 1), m.profile(data, 2)
    assert m.verdict(lead)[0] == m.GREEN
    assert "MAKING MONEY" in m.verdict(lead)[1]
    assert "LOSING MONEY  ·  last 4 quarters: net loss ₺100 m" in m.verdict(weak)[1]
    assert "operating profit, but finance costs" in m.verdict(weak)[2]
    assert lead["free_float"] == 0.25
    # Several share classes: no single share count, so no market cap.
    assert m.profile(data, 3)["market_cap"] is None
    assert len(m.trend(data, 1)) == 12


def test_control_center_scope_and_status(data):
    rows = m.checklist(data, "2026Q3").set_index("symbol")
    assert rows["status"].tolist() == ["Complete", "Complete", "Partial", "Missing"]
    assert rows["in_scope"].tolist() == [True, True, True, False]
    assert rows["follow_up"].tolist() == [
        "Ready", "Ready", "Check processing", "No active filing"]


def test_formatting():
    assert m.pct(-0.0004, signed=True) == "0.0%"
    assert m.pct(0.351, signed=True) == "+35.1%"
    assert m.pct(None) == "n/a"
    assert m.money(-49.75e9) == "−₺49.8 bn"
    assert m.last_closed_quarter(date(2026, 1, 5)) == "2025Q4"


def test_queries_only_read():
    for name in TABLES:
        assert TABLES[name].lstrip().split()[0] in {"SELECT", "WITH"}
    assert "is_duplicate" in queries.ACTIVITY_FACTS


@pytest.fixture
def open_page(data, monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(app, "date", FixedDate)
    monkeypatch.setattr(app, "load_tables", lambda: dict(data))
    app._load.clear()

    def _open(path, **state):
        # The first page is the default one, so put the page under test first.
        pages = sorted(app.PAGES, key=lambda page: page[2] != path)
        monkeypatch.setattr(app, "PAGES", pages)
        test = AppTest.from_function(lambda: __import__("bist.dashboard.app").dashboard.app.main())
        for key, value in state.items():
            test.session_state[key] = value
        test.run(timeout=30)
        assert not test.exception, [error.value for error in test.exception]
        assert not test.error
        return test

    yield _open
    app._load.clear()


@pytest.mark.parametrize("path", [page[2] for page in app.PAGES])
def test_every_page_renders(open_page, path):
    open_page(path)


@pytest.mark.parametrize(("path", "state"), [
    ("value-radar", {"f_radar_period": "2017Q1"}),
    ("value-radar", {"f_radar_ticker": ["LATE"]}),
    ("sectors", {"f_sectors_period": "2017Q1"}),
    ("earnings-quality", {"f_quality_ticker": ["BANK"]}),
    ("real-vs-nominal", {"f_real_ticker": ["LATE"]}),
    ("company", {"f_company_ticker": "LATE"}),
    ("compare", {"f_compare_tickers": []}),
    ("compare", {"f_compare_tickers": ["LATE"]}),
    ("activity-reports", {"f_act_ticker": ["BANK"]}),
    ("control-center", {"f_control_ticker": ["LATE"]}),
])
def test_pages_survive_empty_selections(open_page, path, state):
    open_page(path, **state)


def test_codes_are_shown_as_words_and_names_are_left_alone():
    assert charts.words("capex_plan") == "Capex plan"
    assert charts.words("ESG") == "ESG"
    assert charts.words("İNŞAAT") == "İNŞAAT"


def test_losses_are_red_in_signed_charts():
    fig = charts.columns(["2026Q1", "2026Q2"], {"Profit": [5.0, -2.0]}, 200, ",", signed=True)
    assert list(fig.data[0].marker.color) == [m.GREEN, m.RED]
