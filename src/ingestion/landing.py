"""Write landing files so that running twice changes nothing."""

import hashlib
import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import duckdb


@dataclass(frozen=True)
class LandingResult:
    path: Path
    rows: int
    changed: bool


def write_landing(rows: Iterable[dict], schema: dict[str, str], target: Path) -> LandingResult:
    """Sort rows by id and replace the Parquet file only when the content is different.

    The file is written next to the target and renamed, so a crash never leaves half a file.
    """
    ordered = sorted(rows, key=lambda row: row["id"])
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=True) for row in ordered]
    digest = hashlib.sha256("\n".join([json.dumps(schema), *lines]).encode()).hexdigest()
    digest_file = target.with_suffix(".sha256")
    if target.exists() and digest_file.exists() and digest_file.read_text() == digest:
        return LandingResult(target, len(ordered), changed=False)

    target.parent.mkdir(parents=True, exist_ok=True)
    source = target.with_suffix(".jsonl.tmp")
    temporary = target.with_suffix(".parquet.tmp")
    source.write_text("\n".join(lines) + "\n" if lines else "", encoding="utf-8")
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in schema.items())
    try:
        with duckdb.connect() as connection:
            connection.execute(
                f"copy (select * from read_json('{source}', format = 'newline_delimited', "  # noqa: S608
                f"columns = {{{columns}}}) order by id) to '{temporary}' (format parquet)"
            )
        digest_file.unlink(missing_ok=True)
        os.replace(temporary, target)
        digest_file.write_text(digest)
    finally:
        source.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)
    return LandingResult(target, len(ordered), changed=True)
