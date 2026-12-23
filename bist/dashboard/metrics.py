"""The Power BI model's DAX measures as plain pandas functions (no Streamlit here).

`data` is the {table name: DataFrame} mapping from `bist.dashboard.data.load_tables`.
Nulls stay null: a missing input never becomes zero or a verdict.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

GREEN, NAVY, TAN = "#0A8063", "#14213D", "#D98A1F"
AMBER, RED, SLATE = "#B45F06", "#C8374D", "#64708A"
BLUE, STEEL, MIST = "#3B5BDB", "#6F82A8", "#C9D1DF"

ALL = "All companies"
UNIVERSES = [ALL, "BIST 100"]
LENSES = [ALL, "Data gaps", "Research leads", "Specialist sectors"]
STATUSES = [ALL, "Complete", "Missing", "Needs attention", "Partial"]
PRICE_RANGES = {"1M": 30, "3M": 91, "6M": 182, "1Y": 365, "2Y": 730}
EQ_CLASSES = [
    "Cash-backed", "Mixed", "Profit without cash", "Loss, cash positive", "Loss, cash negative",
]
RN_CLASSES = ["Real growth", "Inflation illusion", "Shrinking"]
BIST100_CODES = {"XU100", "BIST100", "BIST100INDEX", "BIST100ENDEKSI", "BIST100ENDEKSİ"}
STATEMENTS = {
    "Balance sheet": {"balance_sheet", "statement_of_financial_position", "financial_position"},
    "Income statement": {"income_statement", "profit_loss", "profit_loss_statement"},
    "Cash flow": {"cash_flow", "cash_flow_statement", "statement_of_cash_flows"},
}


@dataclass(frozen=True)
class Screen:
    """Thresholds from "Build your own screen"; the defaults are the standard rules."""

    margin: float = 0.10
    current: float = 1.5
    liabilities: float = 0.60
    growth: float = 0.0
    signals: int = 3


def _select(index, conditions, choices, default=None):
    """np.select for text: the first true condition wins, null conditions count as false."""
    masks = [pd.Series(c, index=index).fillna(False).to_numpy(bool) for c in conditions]
    values = [
        c.to_numpy(object) if isinstance(c, pd.Series) else np.full(len(index), c, object)
        for c in choices
    ]
    fallback = default.to_numpy(object) if isinstance(default, pd.Series) else default
    return pd.Series(np.select(masks, values, default=fallback), index=index, dtype=object)


# ---------------------------------------------------------------- periods


def period_end(key):
    return pd.Period(key, freq="Q").end_time.normalize()


def period_index(key):
    return int(key[:4]) * 4 + int(key[-1])


def last_closed_quarter(today):
    period = pd.Timestamp(today).to_period("Q") - 1
    return f"{period.year}Q{period.quarter}"


def period_options(today, first_year=2017):
    """Closed calendar quarters, newest first."""
    last = last_closed_quarter(today)
    keys = [f"{y}Q{q}" for y in range(first_year, int(last[:4]) + 1) for q in range(1, 5)]
    return [key for key in reversed(keys) if period_index(key) <= period_index(last)]


def radar_period(data, today, selected=None):
    """The selected quarter, or the newest quarter in the investor snapshot."""
    if selected:
        return selected
    snapshot = data["investor"]
    return snapshot.loc[snapshot["period_end"] <= pd.Timestamp(today), "period_key"].max()


def _at(frame, period, columns):
    return frame.loc[frame["period_key"] == period].set_index("company_id")[columns]


# ---------------------------------------------------------------- scope


def coverage_scope(data, period, universe=ALL):
    """One row per company: statement availability and universe membership in a quarter."""
    out = data["companies"].set_index("company_id").copy()
    rows = data["statements"]
    rows = rows[(rows["period_key"] == period) & (rows["observation_count"] > 0)]
    for name, types in STATEMENTS.items():
        out[name] = out.index.isin(rows.loc[rows["statement_type"].isin(types), "company_id"])
    out["available"] = out[list(STATEMENTS)].sum(axis=1).astype(int)

    if universe == ALL:
        out["in_index"] = True
    else:
        codes = data["indexes"]["index_name"].str.replace(r"[ _-]", "", regex=True).str.upper()
        out["in_index"] = out.index.isin(
            data["indexes"].loc[codes.isin(BIST100_CODES), "company_id"]
        )
    listed = data["listing"].set_index("company_id")["listing_date"].reindex(out.index)
    listed_by_period = listed.isna() | (listed <= period_end(period))
    out["in_scope"] = out["in_index"] & (listed_by_period | (out["available"] > 0))
    return out


def restrict(frame, data, sectors=(), tickers=()):
    """Apply the sector and ticker slicers. An empty selection means no filter."""
    if sectors:
        members = data["sectors"]
        members = members.loc[members["sector_name"].isin(sectors), "company_id"]
        frame = frame[frame.index.isin(members)]
    if tickers:
        frame = frame[frame["symbol"].isin(tickers)]
    return frame


def company_ids(data, sectors=(), tickers=()):
    """Company ids for the sector and ticker slicers, or None when neither is set."""
    if not sectors and not tickers:
        return None
    companies = data["companies"].set_index("company_id")
    return set(restrict(companies, data, sectors, tickers).index)


# ---------------------------------------------------------------- radar


def cash_flag(net_income, operating_cash, conversion):
    known = net_income.notna() & operating_cash.notna()
    return _select(
        net_income.index,
        [
            ~known,
            (net_income <= 0) & (operating_cash > 0),
            net_income <= 0,
            conversion >= 0.8,
            conversion >= 0.5,
        ],
        [None, "Loss, cash positive", "Loss, cash negative", "Cash-backed", "Mixed"],
        default="Profit without cash",
    )


def radar(data, period, today, universe=ALL, screen=None):
    """One row per in-scope company with radar, cash-quality and real-growth measures."""
    screen = screen or Screen()
    out = coverage_scope(data, period, universe)
    out = out[out["in_scope"] & out["symbol"].notna()].copy()

    snapshot = _at(data["investor"], period, [
        "pe_ttm", "price_date", "operating_margin_q", "roe_q", "liabilities_assets",
        "current_ratio", "real_sales_yoy",
    ]).rename(columns={
        "pe_ttm": "pe", "operating_margin_q": "margin", "roe_q": "roe",
        "liabilities_assets": "liabilities", "current_ratio": "liquidity",
        "real_sales_yoy": "growth",
    })
    out["has_period"] = out.index.isin(snapshot.index)
    out = out.join(snapshot)
    out = out.join(_at(data["valuation"], period, ["pe_best", "pe_quality"]))
    out = out.join(_at(data["quality"], period, [
        "cash_conversion", "fcf_margin", "cfo_ttm", "ni_ttm", "fcf_ttm",
    ]))
    out = out.join(_at(data["real_nominal"], period, ["nominal_yoy", "real_yoy", "usd_yoy"]))
    out = out.join(data["quotes"][["ret_3m", "ret_12m"]])

    out["industrial"] = out["financial_type"].eq("SIR").fillna(False).astype(bool)
    closed = period_end(period) <= pd.Timestamp(today)
    out["mapped"] = out["industrial"] & out["margin"].notna() & out["liabilities"].notna() & closed
    inputs = out[["margin", "liabilities", "liquidity", "growth"]].notna().all(axis=1)
    out["ready"] = (
        out["industrial"] & out["has_period"] & inputs & closed
        & out["liabilities"].between(0, 1)
    )

    # Alphabetical, the order the watchlist prints them in.
    clues = {
        "Liquidity": out["liquidity"] >= screen.current,
        "Lower liabilities": out["liabilities"].between(0, screen.liabilities),
        "Real growth": out["growth"] > screen.growth,
        "Strong margin": out["margin"] >= screen.margin,
    }
    hits = pd.DataFrame(clues)
    out["signals"] = hits.sum(axis=1).where(out["ready"]).astype("Int64")
    out["lead"] = (
        out["ready"] & (out["margin"] > 0) & (out["signals"].fillna(-1) >= screen.signals)
    )
    out["state"] = _select(
        out.index,
        [
            ~out["has_period"], out["financial_type"].isna(), ~out["industrial"],
            out["margin"].isna(), out["liabilities"].isna(), out["liquidity"].isna(),
            out["growth"].isna(), ~out["ready"],
        ],
        [
            "No period data", "Company type unknown", "Sector-specific lens",
            "Margin unavailable", "Liabilities unavailable", "Liquidity unavailable",
            "Growth unavailable", "Check inputs",
        ],
        default="Ready",
    )
    names = np.array(list(clues))
    text = pd.Series(
        [" · ".join(names[row]) for row in hits.to_numpy(bool)], index=out.index, dtype=object
    )
    out["note"] = _select(
        out.index,
        [
            (out["state"] == "Ready") & (text == ""), out["state"] == "Ready",
            out["industrial"] & (text != ""),
        ],
        ["No screen signals", text, text + " | " + out["state"]],
        default=out["state"],
    )
    out["color"] = _select(out.index, [out["lead"], out["state"] == "Ready"], [GREEN, STEEL], default=MIST)

    out["pe_shown"] = out["pe"].fillna(out["pe_best"])
    out["pe_basis"] = _select(
        out.index,
        [out["pe"].notna(), out["pe_quality"].isin(["verified", "estimated"])],
        ["TTM · latest price", "Period-end · " + out["pe_quality"].fillna("")],
        default="—",
    )
    market_date = data["investor"]["price_date"].max()
    fresh = (market_date - out["price_date"]).dt.days <= 10
    out["pe_median_input"] = out["pe"].where((out["pe"] > 0) & fresh)

    flags = cash_flag(out["ni_ttm"], out["cfo_ttm"], out["cash_conversion"])
    out["eq_flag"] = flags.where(out["industrial"], None)
    known = out["nominal_yoy"].notna() & out["real_yoy"].notna()
    out["rn_class"] = _select(
        out.index,
        [~known, out["real_yoy"] > 0, out["nominal_yoy"] > 0],
        [None, "Real growth", "Inflation illusion"],
        default="Shrinking",
    )
    out["rn_gap"] = out["nominal_yoy"] - out["real_yoy"]
    return out


def lens_mask(frame, lens):
    if lens == "Research leads":
        return frame["lead"]
    if lens == "Data gaps":
        return (frame["state"] != "Ready") & frame["industrial"]
    if lens == "Specialist sectors":
        return ~frame["industrial"]
    return pd.Series(True, index=frame.index)


def by_sector(frame, data, sectors=()):
    """Sector scorecard. A company counts in every sector it belongs to."""
    members = data["sectors"]
    if sectors:
        members = members[members["sector_name"].isin(sectors)]
    rows = members.merge(frame, left_on="company_id", right_index=True)
    sir = rows["industrial"]
    has_flag = rows["eq_flag"].notna()
    has_class = rows["rn_class"].notna()
    work = pd.DataFrame({
        "sector": rows["sector_name"],
        "companies": rows["has_period"].astype(int),
        "leads": rows["lead"].astype(int),
        "ready": rows["ready"].astype(int),
        "margin": rows["margin"].where(sir),
        "roe": rows["roe"].where(sir),
        "liabilities": rows["liabilities"].where(sir),
        "liquidity": rows["liquidity"].where(sir),
        "growth": rows["growth"].where(sir),
        "pe": rows["pe_median_input"],
        "conversion": rows["cash_conversion"].where(has_flag),
        "flagged": rows["eq_flag"].eq("Profit without cash").astype(int),
        "eq_companies": has_flag.astype(int),
        "nominal": rows["nominal_yoy"].where(has_class),
        "real": rows["real_yoy"].where(has_class),
    })
    counts = ["companies", "leads", "ready", "flagged", "eq_companies"]
    grouped = work.groupby("sector")
    out = grouped[counts].sum().join(
        grouped[[c for c in work.columns if c not in {*counts, "sector"}]].median()
    )
    out["lead_rate"] = out["leads"] / out["ready"].where(out["ready"] > 0)
    out["no_cash_share"] = out["flagged"] / out["eq_companies"].where(out["eq_companies"] > 0)
    return out.reset_index()


def growth_trend(data, today, universe=ALL, sectors=(), tickers=()):
    """Median revenue growth for each closed quarter in the last three years."""
    today = pd.Timestamp(today)
    start = (today - pd.DateOffset(months=36)) + pd.offsets.MonthEnd(0)
    rows = []
    for key in reversed(period_options(today)):
        if period_end(key) < start.normalize():
            continue
        scope = coverage_scope(data, key, universe)
        scope = restrict(scope[scope["in_scope"] & scope["symbol"].notna()], data, sectors, tickers)
        values = _at(data["real_nominal"], key, ["nominal_yoy", "real_yoy", "usd_yoy"])
        values = values[values.index.isin(scope.index)].dropna(subset=["nominal_yoy", "real_yoy"])
        rows.append({"period": key, **values.median().to_dict()})
    return pd.DataFrame(rows).dropna(how="all", subset=["nominal_yoy", "real_yoy", "usd_yoy"])


# ---------------------------------------------------------------- prices


def price_quote(prices, today):
    """Latest close, returns, 52-week range and average traded value per company.

    Two deliberate differences from the Power BI query. It averages close x volume, but İş
    Yatırım's volume (HGDG_HACIM) is already the traded value in lira, so this averages volume
    directly. It also looks back 400 days from today, which blanks every 12-month return once
    prices are a few weeks old; here past closes come from the whole loaded history.
    """
    today = pd.Timestamp(today)
    px = prices[prices["price_date"] >= today - pd.Timedelta(days=400)]
    px = px.sort_values(["price_date", "company_id"])
    by_company = px.groupby("company_id")
    out = by_company.agg(last_date=("price_date", "last"), last_close=("close", "last"))
    year = px[px["price_date"] >= today - pd.Timedelta(days=365)].groupby("company_id")["close"]
    out["high_52w"], out["low_52w"] = year.max(), year.min()
    out["avg_value_20d"] = by_company.tail(20).groupby("company_id")["volume"].mean()
    out["off_high"] = out["last_close"] / out["high_52w"] - 1
    history = prices[["company_id", "price_date", "close"]].sort_values("price_date")
    for name, days in {"ret_1m": 30, "ret_3m": 91, "ret_6m": 182, "ret_12m": 365}.items():
        target = pd.DataFrame({
            "company_id": out.index,
            "price_date": (out["last_date"] - pd.Timedelta(days=days)).to_numpy(),
        }).sort_values("price_date")
        target["price_date"] = target["price_date"].astype(history["price_date"].dtype)
        past = pd.merge_asof(
            target, history, on="price_date", by="company_id", tolerance=pd.Timedelta(days=10)
        ).set_index("company_id")["close"]
        out[name] = out["last_close"] / past.reindex(out.index) - 1
    return out


def price_window(data, company_id, days):
    prices = data["prices"]
    rows = prices[prices["company_id"] == company_id].sort_values("price_date")
    if rows.empty:
        return rows
    return rows[rows["price_date"] >= rows["price_date"].max() - pd.Timedelta(days=days)]


def indexed_prices(data, ids, days):
    """Closing prices rebased to 100 at each company's first day in the range."""
    names = data["companies"].set_index("company_id")["symbol"]
    parts = []
    for company_id in ids:
        rows = price_window(data, company_id, days)
        if not rows.empty:
            parts.append(pd.DataFrame({
                "symbol": names[company_id], "date": rows["price_date"],
                "index": 100 * rows["close"] / rows["close"].iloc[0],
            }))
    return pd.concat(parts) if parts else pd.DataFrame(columns=["symbol", "date", "index"])


# ---------------------------------------------------------------- company profile


def _only(series):
    """Power BI's SELECTEDVALUE: the value when there is exactly one, else null."""
    values = series.dropna().unique()
    return values[0] if len(values) == 1 else None


def _clean(value):
    return None if value is None or pd.isna(value) else value


def profile(data, company_id):
    """Every single-company figure used by the Company and Compare pages."""
    company = data["companies"].set_index("company_id").loc[company_id]
    out = {"company_id": company_id, "symbol": company["symbol"]}
    out["title"] = company["kap_member_title"]
    out["kind"] = _clean(company["financial_type"])
    out["listed"] = _clean(company["instrument_listing_date"])
    sectors = data["sectors"]
    out["sectors"] = sorted(sectors.loc[sectors["company_id"] == company_id, "sector_name"])

    quote_columns = [
        "last_date", "last_close", "high_52w", "low_52w", "avg_value_20d", "off_high",
        "ret_1m", "ret_3m", "ret_6m", "ret_12m",
    ]
    quotes = data["quotes"]
    for column in quote_columns:
        found = company_id in quotes.index
        out[column] = _clean(quotes.at[company_id, column]) if found else None
    shares = data["shares"][data["shares"]["company_id"] == company_id]
    count, floating = _only(shares["total_shares"]), _only(shares["free_float_ratio"])
    price = out["last_close"]
    out["market_cap"] = count * price if count and price else None
    out["free_float"] = floating / 100 if floating is not None and floating > 1 else floating
    out["range_position"] = None
    if price is not None and out["high_52w"] and out["high_52w"] > out["low_52w"]:
        out["range_position"] = (price - out["low_52w"]) / (out["high_52w"] - out["low_52w"])

    def latest(table, columns, key):
        rows = data[table]
        rows = rows[(rows["company_id"] == company_id) & (rows["period_key"] == key)]
        return {c: _clean(rows[c].iloc[0]) if len(rows) else None for c in columns}

    def newest(table):
        keys = data[table].loc[data[table]["company_id"] == company_id, "period_key"]
        return keys.max() if len(keys) else None

    key = out["period"] = newest("investor")
    out |= latest("investor", [
        "operating_margin_q", "roe_ttm", "liabilities_assets", "current_ratio",
        "real_sales_yoy", "pe_ttm",
    ], key)
    out |= latest("valuation", ["pe_best"], key)
    out |= latest("quality", ["ni_ttm", "cfo_ttm", "cash_conversion", "fcf_margin"], key)
    out["pe"] = out["pe_ttm"] if out["pe_ttm"] is not None else out["pe_best"]
    frame = pd.DataFrame([{c: out[c] for c in ("ni_ttm", "cfo_ttm", "cash_conversion")}])
    out["cash_flag"] = cash_flag(*(frame[c].astype(float) for c in frame)).iloc[0] or "n/a"

    key = out["profit_period"] = newest("profit")
    out |= latest("profit", [
        "net_profit_q", "net_profit_q_ly", "op_profit_q", "net_profit_ttm", "op_profit_ttm",
        "revenue_ttm", "net_margin_ttm", "equity", "profitable_quarters", "quarters_seen",
        "price_base",
    ], key)
    newest_loaded = data["profit"]["period_key"].max()
    out["stale"] = key is not None and period_index(newest_loaded) - period_index(key) >= 4
    return out


def verdict(p):
    """Return (color, headline, detail) for the band at the top of the company page."""
    total, quarter, last_year = p["net_profit_ttm"], p["net_profit_q"], p["net_profit_q_ly"]
    if quarter is None:
        status, head = "none", "No income statement loaded for this company"
    elif total is not None and total > 0:
        steady = p["profitable_quarters"] == p["quarters_seen"]
        status = "profit" if steady else "mixed"
        head = "▲  MAKING MONEY" if steady else "◆  PROFITABLE OVER THE YEAR, WITH LOSS QUARTERS"
    elif total is not None:
        status, head = "loss", "▼  LOSING MONEY"
    elif quarter > 0:
        status, head = "mixed", "◆  PROFIT IN THE LATEST QUARTER"
    else:
        status, head = "loss", "▼  LOSS IN THE LATEST QUARTER"

    period = (p["profit_period"] or "").replace("Q", " Q")
    if status != "none":
        if total is None:
            head += "  ·  full-year figure unavailable"
        else:
            head += (
                f"  ·  last 4 quarters: {'net profit' if total >= 0 else 'net loss'} "
                f"{money(abs(total))}  ·  profit in {quarters_text(p)} quarters"
            )
        head += f"  ·  {period}: {money(quarter)}"
        head += "" if last_year is None else f" (a year ago {money(last_year)})"

    detail = f"Out of date: the latest statements loaded are from {period}. " if p["stale"] else ""
    operating = p["op_profit_q"]
    if operating is not None and quarter is not None:
        if operating > 0 > quarter:
            detail += (
                "The core business made an operating profit, but finance costs, FX or tax "
                "turned it into a net loss."
            )
        elif operating < 0 < quarter:
            detail += (
                "The core business lost money; the net profit came from financial or one-off "
                "income."
            )
    if not detail and status != "none":
        detail = "Operating result and net result point the same way in the latest quarter."
    colors = {"profit": GREEN, "mixed": AMBER, "loss": RED, "none": SLATE}
    return SLATE if p["stale"] else colors[status], head, detail


def sign_color(value):
    return SLATE if value is None else GREEN if value > 0 else RED


def trend(data, company_id):
    """Up to twelve quarters ending at the company's newest quarter."""
    snapshot = data["investor"]
    rows = snapshot[snapshot["company_id"] == company_id].set_index("period_key")
    if rows.empty:
        return rows
    last = period_index(rows.index.max())
    profit = data["profit"]
    profit = profit[profit["company_id"] == company_id].set_index("period_key")
    rows = rows.join(profit[["net_profit_q", "op_profit_q"]], how="outer").sort_index()
    return rows[[last - 11 <= period_index(key) <= last for key in rows.index]]


# ---------------------------------------------------------------- activity reports


def net_tone(sentiment):
    return ((sentiment == "positive").sum() - (sentiment == "negative").sum()) / len(sentiment)


def tone_by(facts, column, minimum):
    """Net tone per group, leaving out groups with fewer facts than `minimum`."""
    score = facts["sentiment"].map({"positive": 1, "negative": -1}).fillna(0)
    grouped = score.groupby(facts[column]).agg(["mean", "size"])
    out = grouped[grouped["size"] >= minimum].reset_index()
    out.columns = [column, "tone", "facts"]
    return out


def report_scorecard(facts, companies):
    symbols = facts["company_id"].map(companies.set_index("company_id")["symbol"])
    sentiment = facts["sentiment"]
    classified = facts["novelty"] != "unclassified"
    checked = facts["quote_check"] != "Not checked"
    work = pd.DataFrame({
        "symbol": symbols, "facts": 1,
        "tone": (sentiment == "positive").astype(int) - (sentiment == "negative").astype(int),
        "high": (facts["magnitude"] >= 6).astype(int),
        "risk": (facts["category"] == "risk").astype(int),
        "outlook": (facts["time_relevance"] == "future_outlook").astype(int),
        "classified": classified.astype(int),
        "fresh": facts["novelty"].isin(["new", "first_report"]).astype(int),
        "checked": checked.astype(int),
        "verified": (facts["quote_check"] == "Verified").astype(int),
    })
    total = work.groupby("symbol").sum()
    out = total[["facts", "high", "risk"]].copy()
    out["tone"] = (total["tone"] / total["facts"]).where(total["facts"] >= 10)
    out["outlook"] = total["outlook"] / total["facts"]
    out["fresh"] = total["fresh"] / total["classified"].where(total["classified"] > 0)
    out["verified"] = total["verified"] / total["checked"].where(total["checked"] > 0)
    return out.reset_index().sort_values(["high", "symbol"], ascending=[False, True])


# ---------------------------------------------------------------- control center


def checklist(data, period, universe=ALL, tickers=()):
    """Statement and activity report availability for every company in the universe."""
    out = restrict(coverage_scope(data, period, universe), data, tickers=tickers)
    out = out[out["in_index"]].copy()
    out["status"] = out["available"].map({3: "Complete", 0: "Missing"}).fillna("Partial")
    out["progress"] = out["available"].astype(str) + " / 3"
    rows = data["statements"]
    known = rows["statement_type"].isin(set().union(*STATEMENTS.values()))
    rows = rows[known & (rows["observation_count"] > 0)]
    out["latest"] = rows.groupby("company_id")["period_key"].max().reindex(out.index)
    active = data["active_filings"]
    has_filing = out.index.isin(active.loc[active["period_key"] == period, "company_id"])
    out["follow_up"] = _select(
        out.index,
        [out["available"] == 3, has_filing], ["Ready", "Check processing"], "No active filing"
    )
    filings = _at(data["filings"], period, ["filings", "downloaded", "extracted"])
    filings = filings.reindex(out.index).fillna(0) > 0
    out[["filed", "downloaded", "processed"]] = filings.to_numpy()
    out["activity"] = _select(
        out.index,
        [out["processed"], out["downloaded"], out["filed"]],
        ["Processed", "Downloaded", "Filed, not downloaded"], "No report filed",
    )
    return out


def status_mask(frame, choice):
    if choice == "Needs attention":
        return frame["status"] != "Complete"
    if choice in (None, ALL):
        return pd.Series(True, index=frame.index)
    return frame["status"] == choice


# ---------------------------------------------------------------- text


def missing(value):
    return value is None or pd.isna(value)


def pct(value, digits=1, signed=False, empty="n/a"):
    if missing(value):
        return empty
    text = f"{abs(value) * 100:,.{digits}f}%"
    if float(text[:-1].replace(",", "")) == 0:
        return text
    return ("-" if value < 0 else "+" if signed else "") + text


def money(value):
    """₺ amount in billions or millions, as the report's cards print it."""
    if missing(value):
        return "n/a"
    size = abs(value)
    text = f"{size / 1e9:,.1f} bn" if size >= 1e9 else f"{size / 1e6:,.0f} m"
    return ("−" if value < 0 else "") + "₺" + text


def amount(value, million_digits=0):
    """Lira amount with a trailing sign, used for market cap and traded value."""
    if missing(value):
        return "n/a"
    if value >= 1e9:
        return f"{value / 1e9:,.1f} bn ₺"
    return f"{value / 1e6:,.{million_digits}f} m ₺"


def quarters_text(p):
    if p["quarters_seen"] is None:
        return "n/a"
    return f"{p['profitable_quarters']:.0f} of {p['quarters_seen']:.0f}"


def pe_text(p):
    if p["pe"] is not None:
        return f"{p['pe']:.1f}x"
    total = p["net_profit_ttm"]
    return "Loss-making" if total is not None and total <= 0 else "n/a"


def slash(period):
    return period.replace("Q", " / Q")
