"""Read the published tables. The same code runs in Snowflake and, for development, on DuckDB."""

import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

ALL = "ALL"
FOLDER = Path(__file__).parent
SESSION = {"show_spinner": False}


def _local_database() -> str | None:
    return os.environ.get("DASHBOARD_DUCKDB")


def query(sql: str, parameters: tuple = ()) -> pd.DataFrame:
    """Run a query with positional parameters and return lower-case columns."""
    if _local_database():
        import duckdb

        with duckdb.connect(_local_database(), read_only=True) as connection:
            frame = connection.execute(sql, list(parameters)).df()
    else:
        from snowflake.snowpark.context import get_active_session

        frame = get_active_session().sql(sql, params=list(parameters)).to_pandas()
    frame.columns = [name.lower() for name in frame.columns]
    for name in frame.columns:
        if name in ("month_end", "period_end"):
            frame[name] = pd.to_datetime(frame[name])
        elif name.endswith(("_pct", "_12m", "companies", "failures")):
            frame[name] = pd.to_numeric(frame[name])
    return frame


@st.cache_data(**SESSION)
def months() -> pd.DataFrame:
    return query(
        "select month_end, is_provisional from REPORTING.FAILURE_RATE "
        "where sector_code = 'ALL' and department_code = 'ALL' order by month_end desc"
    )


@st.cache_data(**SESSION)
def sectors() -> dict[str, str]:
    frame = query("select sector_code, sector_name from REPORTING.SECTORS where has_rate")
    return dict(zip(frame["sector_code"], frame["sector_name"], strict=True))


@st.cache_data(**SESSION)
def departments() -> dict[str, str]:
    frame = query(
        "select department_code, department_name from REPORTING.DEPARTMENTS "
        "where has_rate order by department_code"
    )
    return dict(zip(frame["department_code"], frame["department_name"], strict=True))


@st.cache_data(**SESSION)
def month_slice(month: str) -> pd.DataFrame:
    """Every sector and department for one month."""
    return query(
        "select sector_code, department_code, active_companies, failures_12m, failure_rate_pct, "
        "is_small_count, stock_year, is_stock_carried_forward from REPORTING.FAILURE_RATE "
        "where month_end = cast(? as date)",
        (month,),
    )


@st.cache_data(**SESSION)
def history(sector: str, department: str) -> pd.DataFrame:
    """Our 12-month count and, when Banque de France publishes one, the comparison on its terms.

    counted_failures holds agriculture, as the published figure does; failures_12m does not.
    """
    return query(
        "select ours.month_end, ours.failures_12m, ours.is_provisional, theirs.published_failures, "
        "theirs.counted_failures, theirs.counted_gap_pct "
        "from REPORTING.FAILURE_RATE as ours "
        "left join REPORTING.BDF_RECONCILIATION as theirs "
        "on ours.month_end = theirs.period_end and ours.sector_code = theirs.sector_code "
        "and ours.department_code = theirs.department_code "
        "where ours.sector_code = ? and ours.department_code = ? order by ours.month_end",
        (sector, department),
    )


@st.cache_data(**SESSION)
def cohorts(legal_form: str) -> pd.DataFrame:
    return query(
        "select creation_year, months_since_creation, companies, failed_companies, "
        "failed_share_pct from REPORTING.COHORT_FAILURE where legal_form = ? "
        "order by creation_year, months_since_creation",
        (legal_form,),
    )


@st.cache_data(**SESSION)
def reconciliation() -> pd.DataFrame:
    """Gaps with Banque de France for its last published month."""
    return query(
        "select period_end, department_code, sector_code, published_failures, counted_failures, "
        "counted_gap_pct from REPORTING.BDF_RECONCILIATION "
        "where period_end = (select max(period_end) from REPORTING.BDF_RECONCILIATION)"
    )


@st.cache_data(**SESSION)
def outlines() -> list[dict]:
    content = (FOLDER / "departments.geojson").read_text(encoding="utf-8")
    return json.loads(content)["features"]
