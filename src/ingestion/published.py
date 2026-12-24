"""Download the failures published by Banque de France, as a control of our own count.

INSEE distributes them as monthly series: 12-month totals by judgment date, for France by sector
and for each department over all sectors.
"""

import calendar
import xml.etree.ElementTree as ElementTree
from datetime import date
from pathlib import Path

import httpx

from ingestion.http import get
from ingestion.landing import LandingResult, write_landing

SERIES_URL = "https://bdm.insee.fr/series/sdmx/data/DEFAILLANCES-ENTREPRISES"
SCHEMA = {
    "id": "varchar",
    "department_code": "varchar",
    "sector_code": "varchar",
    "period_end": "date",
    "failures_12m": "integer",
}
TWELVE_MONTHS = "Cumul brut glissant sur 12 mois"
SECTORS = {"ENS": "ALL", "PQS": "PS"} | {
    code: code for code in ("AZ", "BE", "FZ", "G", "H", "I", "JZ", "KZ", "LZ", "MN")
}
FIRST_YEAR = "2009"  # the first full 12 months of BODACC
MINIMUM_SERIES = 12 + 100  # France by sector, then the departments


class UnexpectedSeriesError(RuntimeError):
    """The published file does not hold the expected series."""


def _month_end(period: str) -> str:
    year, month = map(int, period.split("-"))
    return date(year, month, calendar.monthrange(year, month)[1]).isoformat()


def parse_series(content: bytes) -> list[dict]:
    rows, series_count = [], 0
    # The file comes from INSEE over HTTPS, and expat no longer expands large entities.
    for series in ElementTree.fromstring(content).iter():  # noqa: S314
        if not series.tag.endswith("Series"):
            continue
        area, title = series.get("REF_AREA", ""), series.get("TITLE_FR", "")
        is_department = area.startswith("D") and area != "DOM"
        sector = SECTORS.get(series.get("ACTIVITE_CREAT_ENT", ""))
        if (
            series.get("FREQ") != "M"
            or series.get("SERIE_ARRETEE") != "FALSE"
            or TWELVE_MONTHS not in title
            or not (area == "FE" or is_department)
            or sector is None
        ):
            continue
        series_count += 1
        department = area[1:] if is_department else "ALL"
        for observation in series:
            period, value = observation.get("TIME_PERIOD", ""), observation.get("OBS_VALUE", "")
            if period >= FIRST_YEAR and value.isdigit():
                rows.append(
                    {
                        "id": f"{department}:{sector}:{period}",
                        "department_code": department,
                        "sector_code": sector,
                        "period_end": _month_end(period),
                        "failures_12m": int(value),
                    }
                )
    if series_count < MINIMUM_SERIES:
        raise UnexpectedSeriesError(f"{series_count} series found, {MINIMUM_SERIES} expected")
    return rows


def ingest_published(client: httpx.Client, landing: Path) -> LandingResult:
    rows = parse_series(get(client, SERIES_URL).content)
    return write_landing(rows, SCHEMA, landing / "bdf" / "published_failures" / "part.parquet")
