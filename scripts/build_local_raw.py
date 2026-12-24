"""Fill the RAW schema of a DuckDB file from landing files, to run dbt without Snowflake.

The columns come from the loader, so a model that works here finds the same tables on Snowflake.

uv run python scripts/build_local_raw.py --landing data/landing --database dbt/target/full.duckdb
"""

import argparse
from pathlib import Path

import duckdb

from ingestion.landing import sql_text
from ingestion.load import METADATA_COLUMNS, SOURCES, landing_files

DUCKDB_TYPES = {"timestamp_ltz": "timestamptz", "timestamp_ntz": "timestamp"}


def build_raw(database: Path, landing: Path) -> None:
    """Load the files that are new or different; reloaded files get a new _loaded_at."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(database)) as connection:
        connection.execute("create schema if not exists raw")
        connection.execute(
            "create table if not exists raw.loaded_files (source_file varchar, sha256 varchar)"
        )
        connection.execute(
            "create table if not exists raw.load_log (source_table varchar, "
            "checked_at timestamptz, files_checked integer, files_loaded integer, "
            "rows_loaded integer)"
        )
        for source in SOURCES:
            columns = source.columns | METADATA_COLUMNS
            declared = ", ".join(f"{n} {DUCKDB_TYPES.get(k, k)}" for n, k in columns.items())
            connection.execute(f"create table if not exists {source.table} ({declared})")
            known = dict(connection.execute("select * from raw.loaded_files").fetchall())
            files = landing_files(source, landing)
            changed = [file for file in files if known.get(file.name) != file.digest]
            for file in changed:
                name = {"name": file.name}
                connection.execute(
                    f"delete from {source.table} where _source_file = $name",  # noqa: S608
                    name,
                )
                connection.execute(
                    f"insert into {source.table} by name "  # noqa: S608
                    f"select *, $name as _source_file, now() as _loaded_at "
                    f"from read_parquet({sql_text(file.path)}, hive_partitioning = false)",
                    name,
                )
                connection.execute("delete from raw.loaded_files where source_file = $name", name)
                connection.execute(
                    "insert into raw.loaded_files values (?, ?)", [file.name, file.digest]
                )
            connection.execute(
                "insert into raw.load_log values (?, now(), ?, ?, ?)",
                [source.table, len(files), len(changed), sum(file.rows for file in changed)],
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--landing", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    build_raw(args.database, args.landing)


if __name__ == "__main__":
    main()
