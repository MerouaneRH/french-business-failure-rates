"""Land dated SIRENE files without the columns that can name a person.

Every monthly file is kept under its own stock date: the series of files is what shows, later,
what was known on a given day.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import duckdb
import httpx

from ingestion.download import download_verified
from ingestion.http import get
from ingestion.landing import sql_text

DATASET_API = (
    "https://www.data.gouv.fr/api/1/datasets/"
    "base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret/"
)
# Names, addresses and identifiers of persons are left out on purpose.
COLUMNS = {
    "legal_units": {
        "siren": "siren",
        "statutDiffusionUniteLegale": "diffusion_status",
        "dateCreationUniteLegale": "created_on",
        "etatAdministratifUniteLegale": "administrative_status",
        "categorieJuridiqueUniteLegale": "legal_category",
        "trancheEffectifsUniteLegale": "headcount_band",
        "activitePrincipaleUniteLegale": "activity_code",
        "nomenclatureActivitePrincipaleUniteLegale": "activity_nomenclature",
        "dateDernierTraitementUniteLegale": "processed_at",
    },
    "legal_unit_history": {
        "siren": "siren",
        "dateDebut": "valid_from",
        "dateFin": "valid_to",
        "etatAdministratifUniteLegale": "administrative_status",
        "categorieJuridiqueUniteLegale": "legal_category",
        "activitePrincipaleUniteLegale": "activity_code",
        "nomenclatureActivitePrincipaleUniteLegale": "activity_nomenclature",
    },
}
# Present until the file of 2027-01-01, then removed when SIRENE moves to NAF 2025.
OPTIONAL_COLUMNS = {"legal_units": {"activitePrincipaleNAF25UniteLegale": "activity_code_naf25"}}
URL_NAMES = {
    "legal_units": "stock-stockunitelegale-parquet.parquet",
    "legal_unit_history": "stock-stockunitelegalehistorique-parquet.parquet",
}
# Snowflake reads a staged file once per row group: with the default size, loading the history
# meant reading 400 MB 590 times. Large row groups keep that number low.
ROW_GROUP_SIZE = 8_000_000


@dataclass(frozen=True)
class Resource:
    kind: str
    url: str
    size: int
    sha1: str
    stock_date: date


def find_resources(client: httpx.Client) -> dict[str, Resource]:
    """Return the current file of each kind, with its published size and checksum."""
    published: Iterable[dict] = get(client, DATASET_API).json()["resources"]
    found = {}
    for kind, name in URL_NAMES.items():
        for item in published:
            match = re.search(rf"/(\d{{8}})-\d{{6}}/{re.escape(name)}$", item["url"])
            if match:
                stock_date = datetime.strptime(match[1], "%Y%m%d").date()  # noqa: DTZ007
                checksum = item["checksum"]["value"]
                found[kind] = Resource(kind, item["url"], item["filesize"], checksum, stock_date)
    if missing := URL_NAMES.keys() - found.keys():
        raise LookupError(f"SIRENE files not found on data.gouv.fr: {', '.join(sorted(missing))}")
    return found


def landing_file(kind: str, stock_date: date, landing: Path) -> Path:
    return landing / "sirene" / kind / f"stock_date={stock_date.isoformat()}" / "part.parquet"


def land_stock(source: Path, kind: str, stock_date: date, landing: Path) -> tuple[Path, int]:
    """Copy the useful columns of one SIRENE file to its dated landing folder."""
    target = landing_file(kind, stock_date, landing)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    with duckdb.connect() as connection:
        source_table = connection.read_parquet(str(source))
        available = set(source_table.columns)
        if missing := COLUMNS[kind].keys() - available:
            raise LookupError(f"{source.name}: missing columns {', '.join(sorted(missing))}")
        selected = [f'"{old}" as {new}' for old, new in COLUMNS[kind].items()]
        for old, new in OPTIONAL_COLUMNS.get(kind, {}).items():
            selected.append(f'"{old}" as {new}' if old in available else f"null::varchar as {new}")
        try:
            connection.execute(
                f"copy (select {', '.join(selected)} from read_parquet($source)) "  # noqa: S608
                f"to {sql_text(temporary)} "
                f"(format parquet, compression zstd, row_group_size {ROW_GROUP_SIZE})",
                {"source": str(source)},
            )
            rows = connection.execute(
                "select count(*) from read_parquet($path)", {"path": str(temporary)}
            ).fetchone()[0]
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    return target, rows


def ingest_stock(
    client: httpx.Client, resource: Resource, archive: Path, landing: Path
) -> int | None:
    """Download, land and delete one published file. Return None when its date is already landed.

    The published file names people, so it never outlives the load, even a failed one.
    """
    if landing_file(resource.kind, resource.stock_date, landing).exists():
        return None
    file = archive / "sirene" / resource.stock_date.isoformat() / f"{resource.kind}.parquet"
    download_verified(client, resource.url, file, resource.size, resource.sha1)
    try:
        return land_stock(file, resource.kind, resource.stock_date, landing)[1]
    finally:
        file.unlink()
