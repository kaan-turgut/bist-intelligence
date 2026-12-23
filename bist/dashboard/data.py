"""Loads every dashboard table from PostgreSQL into pandas, read-only."""

from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import psycopg
from psycopg.types.numeric import FloatLoader

from bist.companies.metadata_store import DATABASE_NAME, metadata_dsn
from bist.dashboard import queries

TABLES = {
    # Slowest first, so the thread pool finishes sooner.
    "quality": queries.QUALITY_SNAPSHOT,
    "investor": queries.INVESTOR_SNAPSHOT,
    "profit": queries.PROFIT_SNAPSHOT,
    "real_nominal": queries.REAL_NOMINAL,
    "statements": queries.STATEMENT_COVERAGE,
    "prices": queries.PRICE_HISTORY,
    "valuation": queries.VALUATION_SNAPSHOT,
    "facts": queries.ACTIVITY_FACTS,
    "themes": queries.ACTIVITY_THEMES,
    "coverage": queries.ACTIVITY_COVERAGE,
    "filings": queries.ACTIVITY_FILING,
    "act_metrics": queries.ACTIVITY_METRICS,
    "listing": queries.COMPANY_LISTING,
    "health": queries.PIPELINE_HEALTH,
    "companies": queries.COMPANIES,
    "sectors": queries.COMPANY_SECTORS,
    "indexes": queries.COMPANY_INDEXES,
    "shares": queries.SHARE_INFO,
    "active_filings": queries.ACTIVE_FILINGS,
    "disclosures": queries.DISCLOSURES,
}
DATE_COLUMNS = {
    "period_end", "price_date", "listing_date", "instrument_listing_date", "started_at",
    "finished_at", "published_at",
}
MAX_CONNECTIONS = 4


def _read(query):
    with psycopg.connect(
        metadata_dsn(), connect_timeout=10, options="-c default_transaction_read_only=on"
    ) as conn:
        if conn.info.dbname != DATABASE_NAME:
            raise RuntimeError(
                f"Connected to database {conn.info.dbname!r}; expected {DATABASE_NAME!r}."
            )
        conn.adapters.register_loader("numeric", FloatLoader)
        cursor = conn.execute(query)
        columns = [column.name for column in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=columns)


def normalize(frame):
    """Give date and numeric columns real dtypes, also when they are partly or fully null."""
    frame = frame.copy()
    for column in frame.columns:
        if column in DATE_COLUMNS:
            values = pd.to_datetime(frame[column], utc=True)
            if column in {"started_at", "finished_at", "published_at"}:
                values = values.dt.tz_convert("Europe/Istanbul")
            frame[column] = values.dt.tz_localize(None)
        elif frame[column].dtype == object:
            present = frame[column].dropna()
            if len(present) and present.map(lambda v: isinstance(v, (int, float))).all():
                frame[column] = pd.to_numeric(frame[column])
    return frame


def load_tables():
    """Return {name: DataFrame}. Callers must treat the frames as read-only."""
    with ThreadPoolExecutor(MAX_CONNECTIONS) as pool:
        frames = pool.map(_read, TABLES.values())
        return {name: normalize(frame) for name, frame in zip(TABLES, frames, strict=True)}
