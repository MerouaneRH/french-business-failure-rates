"""Load the landing files into the RAW layer of Snowflake. Loading twice changes nothing.

One landing file is the unit of replacement: when its content changes, its former rows are deleted
and the new ones are copied in the same transaction. LOADED_FILES remembers the digest of each file.
A file is never renamed or removed: its rows would stay in RAW.
"""

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import duckdb

from ingestion.bodacc import SCHEMA as BODACC_SCHEMA
from ingestion.published import SCHEMA as PUBLISHED_SCHEMA

STAGE = "RAW.LANDING"
UPLOAD_THREADS = 8
MAX_LOST_ROWS, MAX_LOST_SHARE = 100, 0.05
FILE_NAME = re.compile(r"[a-z_]+(/[a-z_]+)*(/[a-z_]+=[0-9-]+)?/(part|notices)\.parquet")
METADATA_COLUMNS = {"_source_file": "varchar", "_loaded_at": "timestamp_ltz"}
TYPE_NAMES = {"integer": "number"}  # the name that Snowflake shows for a declared type
CONTROL_TABLES = (
    "create table if not exists RAW.LOADED_FILES (source_file varchar not null, "
    "sha256 varchar not null, row_count integer not null, loaded_at timestamp_ltz not null)",
    "create table if not exists RAW.LOAD_LOG (source_table varchar not null, "
    "checked_at timestamp_ltz not null, files_checked integer not null, "
    "files_loaded integer not null, rows_loaded integer not null)",
    "create table if not exists RAW.LOAD_LOCK (taken_at timestamp_ltz)",
    "insert into RAW.LOAD_LOCK select current_timestamp() "
    "where not exists (select 1 from RAW.LOAD_LOCK)",
)


@dataclass(frozen=True)
class Source:
    name: str
    table: str
    folder: str
    columns: dict[str, str]


@dataclass(frozen=True)
class LandingFile:
    path: Path
    name: str  # path in the stage, the same as under data/landing
    digest: str
    rows: int


@dataclass(frozen=True)
class LoadResult:
    table: str
    files: int
    rows: int


class RejectedLoadError(RuntimeError):
    """The files do not match the table, or Snowflake did not load every row."""


SOURCES = (
    Source(
        name="insee",
        table="RAW.INSEE_ACTIVE_LEGAL_UNITS",
        folder="insee/active_legal_units",
        columns={
            "stock_year": "integer",
            "department_code": "varchar",
            "activity_code": "varchar",
            "active_legal_units": "integer",
            "confidentiality_status": "varchar",
            "observation_status": "varchar",
        },
    ),
    Source(
        name="published",
        table="RAW.BDF_PUBLISHED_FAILURES",
        folder="bdf/published_failures",
        columns=PUBLISHED_SCHEMA,
    ),
    Source(name="bodacc", table="RAW.BODACC_NOTICES", folder="bodacc", columns=BODACC_SCHEMA),
    Source(
        name="sirene",
        table="RAW.SIRENE_LEGAL_UNITS",
        folder="sirene/legal_units",
        columns={
            "siren": "varchar",
            "diffusion_status": "varchar",
            "created_on": "date",
            "administrative_status": "varchar",
            "legal_category": "integer",
            "headcount_band": "varchar",
            "activity_code": "varchar",
            "activity_nomenclature": "varchar",
            "processed_at": "timestamp_ntz",
            "activity_code_naf25": "varchar",
        },
    ),
    Source(
        name="sirene",
        table="RAW.SIRENE_LEGAL_UNIT_HISTORY",
        folder="sirene/legal_unit_history",
        columns={
            "siren": "varchar",
            "valid_from": "date",
            "valid_to": "date",
            "administrative_status": "varchar",
            "legal_category": "varchar",
            "activity_code": "varchar",
            "activity_nomenclature": "varchar",
        },
    ),
)


def landing_files(source: Source, landing: Path) -> list[LandingFile]:
    """Describe the local files of a source, and refuse a file with other columns than the table."""
    files = []
    with duckdb.connect() as connection:
        for path in sorted((landing / source.folder).rglob("*.parquet")):
            name = path.relative_to(landing).as_posix()
            if not FILE_NAME.fullmatch(name):
                raise RejectedLoadError(f"unexpected landing file: {name}")
            relation = "read_parquet($path, hive_partitioning = false)"
            described = connection.execute(
                f"select * from {relation} limit 0",  # noqa: S608
                {"path": str(path)},
            ).description
            columns = {column[0] for column in described}
            if columns != source.columns.keys():
                difference = ", ".join(sorted(columns ^ source.columns.keys()))
                raise RejectedLoadError(f"{name}: unexpected or missing columns: {difference}")
            rows = connection.execute(
                f"select count(*) from {relation}",  # noqa: S608
                {"path": str(path)},
            ).fetchall()[0][0]
            with path.open("rb") as content:
                digest = hashlib.file_digest(content, "sha256").hexdigest()
            files.append(LandingFile(path, name, digest, rows))
    return files


def _prepare_table(cursor, source: Source) -> None:
    """Create the table, or refuse a table whose columns are not the expected ones.

    COPY ignores a column that the table does not have: the load would look complete without it.
    """
    for statement in CONTROL_TABLES:
        cursor.execute(statement)
    expected = source.columns | METADATA_COLUMNS
    columns = ", ".join(f"{name} {kind}" for name, kind in expected.items())
    cursor.execute(f"create table if not exists {source.table} ({columns})")
    cursor.execute(f"describe table {source.table}")
    found = {row[0].lower(): row[1].partition("(")[0].lower() for row in cursor.fetchall()}
    wanted = {name: TYPE_NAMES.get(kind, kind) for name, kind in expected.items()}
    if found != wanted:
        difference = ", ".join(
            sorted(f"{name} {kind}" for name, kind in found.items() ^ wanted.items())
        )
        raise RejectedLoadError(f"{source.table} must be migrated first: {difference}")


def _check_former_rows(cursor, source: Source) -> None:
    """Refuse a table that was emptied, dropped or changed outside this program."""
    cursor.execute(f"select count(*) from {source.table}")  # noqa: S608
    held = cursor.fetchall()[0][0]
    cursor.execute(
        "select coalesce(sum(row_count), 0) from RAW.LOADED_FILES "
        "where startswith(source_file, %s)",
        [f"{source.folder}/"],
    )
    recorded = cursor.fetchall()[0][0]
    if held != recorded:
        raise RejectedLoadError(
            f"{source.table} holds {held} rows but LOADED_FILES records {recorded}: "
            "empty the table, delete its lines from LOADED_FILES, then load again"
        )


def _check_lost_rows(files: list[LandingFile], known: dict[str, tuple[str, int]]) -> None:
    """Refuse a file that lost many rows: the source probably answered with a part of its data."""
    for file in files:
        former = known.get(file.name, ("", 0))[1]
        lost = former - file.rows
        if lost > MAX_LOST_ROWS and lost > MAX_LOST_SHARE * former:
            raise RejectedLoadError(
                f"{file.name}: {file.rows} rows instead of {former}. If this is right, delete the "
                "rows of this file and its line in LOADED_FILES, then load again"
            )


def _upload(connection, file: LandingFile) -> None:
    folder = file.name.rpartition("/")[0]
    path = file.path.resolve().as_posix().replace("'", "\\'")
    connection.cursor().execute(
        f"put 'file://{path}' '@{STAGE}/{folder}' auto_compress = false overwrite = true"
    )


def _replace_rows(cursor, source: Source, files: list[LandingFile]) -> None:
    """Delete the former rows of these files and copy the new ones."""
    names = [file.name for file in files]
    marks = ", ".join(["%s"] * len(names))
    cursor.execute(f"delete from {source.table} where _source_file in ({marks})", names)  # noqa: S608
    cursor.execute(
        f"copy into {source.table} from @{STAGE} files = ({marks}) "
        "file_format = (type = parquet use_vectorized_scanner = true use_logical_type = true) "
        "match_by_column_name = case_insensitive "
        "include_metadata = (_source_file = metadata$filename, "
        "_loaded_at = metadata$start_scan_time) "
        "force = true on_error = abort_statement",
        names,
    )
    cursor.execute(
        f"select _source_file, count(*) from {source.table} "  # noqa: S608
        f"where _source_file in ({marks}) group by _source_file",
        names,
    )
    loaded = dict(cursor.fetchall())
    for file in files:
        if loaded.get(file.name, 0) != file.rows:
            found = loaded.get(file.name, 0)
            raise RejectedLoadError(f"{file.name}: {found} rows loaded, {file.rows} expected")
    cursor.execute(f"delete from RAW.LOADED_FILES where source_file in ({marks})", names)  # noqa: S608
    values = ", ".join(["(%s, %s, %s, current_timestamp())"] * len(files))
    cursor.execute(
        f"insert into RAW.LOADED_FILES values {values}",  # noqa: S608
        [value for file in files for value in (file.name, file.digest, file.rows)],
    )


def known_files(connection) -> set[str]:
    """Names of the landing files already in RAW."""
    cursor = connection.cursor()
    for statement in CONTROL_TABLES:
        cursor.execute(statement)
    cursor.execute("select source_file from RAW.LOADED_FILES")
    return {row[0] for row in cursor.fetchall()}


def load_source(connection, source: Source, landing: Path) -> LoadResult:
    files = landing_files(source, landing)
    if not files:
        raise RejectedLoadError(f"no landing file for {source.table} in {landing / source.folder}")
    cursor = connection.cursor()
    _prepare_table(cursor, source)
    cursor.execute("begin")
    try:
        # A second load waits here until the first one ends, then sees the files it loaded.
        cursor.execute("update RAW.LOAD_LOCK set taken_at = current_timestamp()")
        _check_former_rows(cursor, source)
        cursor.execute("select source_file, sha256, row_count from RAW.LOADED_FILES")
        known = {name: (digest, rows) for name, digest, rows in cursor.fetchall()}
        changed = [file for file in files if known.get(file.name, ("", 0))[0] != file.digest]
        if changed:
            _check_lost_rows(changed, known)
            with ThreadPoolExecutor(UPLOAD_THREADS) as pool:
                list(pool.map(lambda file: _upload(connection, file), changed))
            _replace_rows(cursor, source, changed)
        result = LoadResult(source.table, len(changed), sum(file.rows for file in changed))
        cursor.execute(
            "insert into RAW.LOAD_LOG values (%s, current_timestamp(), %s, %s, %s)",
            [source.table, len(files), result.files, result.rows],
        )
    except BaseException:
        cursor.execute("rollback")
        raise
    cursor.execute("commit")
    return result
