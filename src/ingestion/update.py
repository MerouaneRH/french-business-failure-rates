"""Bring RAW up to date from an empty disk, as on a GitHub Actions runner.

Each source is loaded as soon as it is downloaded. BODACC is required; when another source is out of
reach, the run goes on with its former content and says so.
"""

from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx

from ingestion import bodacc, insee, published, sirene
from ingestion.bodacc import IncompleteExportError
from ingestion.insee import InconsistentStockError
from ingestion.load import SOURCES, RejectedLoadError, known_files, load_source
from ingestion.published import UnexpectedSeriesError
from ingestion.warehouse import connect

LOADER = "LOADER_SVC"
MONTHS_READ_AGAIN = 3  # the current month and the two before it: notices can still be added there


# Their messages are ours: file names and counts, never a value of the data.
OWN_ERRORS = (
    IncompleteExportError,
    InconsistentStockError,
    RejectedLoadError,
    UnexpectedSeriesError,
)


def describe(error: Exception) -> str:
    """Describe an error for a log that everyone can read.

    A database can quote the value that caused an error, such as a company number: only its code is
    written.
    """
    name = type(error).__name__
    if isinstance(error, OWN_ERRORS):
        return f"{name}: {error}"
    code = getattr(error, "errno", None)
    return f"{name} {code}" if code else name


def recent_months(today: date) -> tuple[date, date]:
    """First day of the oldest month to read again, and of the current month."""
    position = today.year * 12 + today.month - 1 - (MONTHS_READ_AGAIN - 1)
    return date(position // 12, position % 12 + 1, 1), today.replace(day=1)


def _load(name: str, landing: Path) -> None:
    with connect(LOADER) as connection:
        for source in SOURCES:
            if source.name == name and any((landing / source.folder).rglob("*.parquet")):
                result = load_source(connection, source, landing)
                print(f"{result.table}: {result.files} files, {result.rows} rows", flush=True)


def _update_bodacc(client: httpx.Client, landing: Path, archive: Path, today: date) -> None:
    for start, end in bodacc.months(*recent_months(today)):
        rows = bodacc.ingest_month(client, start, end, landing).rows
        print(f"bodacc {start:%Y-%m}: {rows} notices", flush=True)


def _update_published(client: httpx.Client, landing: Path, archive: Path, today: date) -> None:
    published.ingest_published(client, landing)


def _update_sirene(client: httpx.Client, landing: Path, archive: Path, today: date) -> None:
    with connect(LOADER) as connection:
        known = known_files(connection)
    for kind, resource in sirene.find_resources(client).items():
        file = sirene.landing_file(kind, resource.stock_date, landing)
        if file.relative_to(landing).as_posix() in known:
            print(f"sirene {kind} {resource.stock_date}: already loaded", flush=True)
        else:
            sirene.ingest_stock(client, resource, archive, landing)


def _update_insee(client: httpx.Client, landing: Path, archive: Path, today: date) -> None:
    insee.land_active_stock(insee.fetch_stock(client, archive / "insee.zip"), landing)


STEPS: dict[str, Callable[[httpx.Client, Path, Path, date], None]] = {
    "bodacc": _update_bodacc,
    "published": _update_published,
    "sirene": _update_sirene,
    "insee": _update_insee,
}


def update(client: httpx.Client, landing: Path, archive: Path, today: date) -> list[str]:
    """Return the names of the optional sources that could not be updated."""
    missed = []
    for name, step in STEPS.items():
        try:
            step(client, landing, archive, today)
            _load(name, landing)
        except Exception as error:
            if name == "bodacc":
                raise
            missed.append(name)
            # GitHub shows this line as a warning on the page of the run.
            print(f"::warning title={name} not updated::{describe(error)}", flush=True)
    return missed
