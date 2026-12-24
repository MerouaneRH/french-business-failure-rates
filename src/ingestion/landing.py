"""Write landing files so that running twice changes nothing."""

import hashlib
import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import duckdb


def sql_text(value: object) -> str:
    """Quote a value for the few DuckDB statements that accept no parameter."""
    return "'" + str(value).replace("'", "''") + "'"


@dataclass(frozen=True)
class LandingResult:
    path: Path
    rows: int
    changed: bool


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_current(target: Path, digest_file: Path, digest: str) -> bool:
    """True when the content is the same and the Parquet file on disk is still the one written."""
    if not (target.exists() and digest_file.exists()):
        return False
    return digest_file.read_text().split() == [digest, _file_digest(target)]


def write_landing(rows: Iterable[dict], schema: dict[str, str], target: Path) -> LandingResult:
    """Sort rows by id and replace the Parquet file only when the content is different.

    The file is written next to the target and renamed, so a crash never leaves half a file.
    """
    ordered = sorted(rows, key=lambda row: row["id"])
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=True) for row in ordered]
    digest = hashlib.sha256("\n".join([json.dumps(schema), *lines]).encode()).hexdigest()
    digest_file = target.with_suffix(".sha256")
    if _is_current(target, digest_file, digest):
        return LandingResult(target, len(ordered), changed=False)

    target.parent.mkdir(parents=True, exist_ok=True)
    source = target.with_suffix(".jsonl.tmp")
    temporary = target.with_suffix(".parquet.tmp")
    source.write_text("\n".join(lines) + "\n" if lines else "", encoding="utf-8")
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in schema.items())
    try:
        with duckdb.connect() as connection:
            connection.execute(
                f"copy (select {', '.join(schema)} from read_json({sql_text(source)}, "  # noqa: S608
                f"format = 'newline_delimited', hive_partitioning = false, "
                f"columns = {{{columns}}}) order by id) to {sql_text(temporary)} (format parquet)"
            )
        digest_file.unlink(missing_ok=True)
        os.replace(temporary, target)
        digest_file.write_text(f"{digest}\n{_file_digest(target)}\n")
    finally:
        source.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)
    return LandingResult(target, len(ordered), changed=True)
