"""A failed test must keep the published tables as they were."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import duckdb
import pytest
from build_local_raw import build_raw
from sample_landing import sample_notices, write_notices, write_register, write_totals

DBT = Path(__file__).parent.parent / "dbt"
PUBLISHED = ("failure_rate", "cohort_failure", "bdf_reconciliation")


def build(project: Path, database: Path, *arguments: str) -> int:
    command = ["dbt", "build", "--profiles-dir", ".", "--vars", json.dumps({"full_data": False})]
    environment = os.environ | {"DBT_DUCKDB_PATH": str(database), "DBT_TARGET": "ci"}
    result = subprocess.run([*command, *arguments], cwd=project, env=environment, check=False)
    return result.returncode


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    folder = tmp_path_factory.mktemp("publication")
    copy, landing, database = folder / "dbt", folder / "landing", folder / "test.duckdb"
    shutil.copytree(DBT, copy, ignore=shutil.ignore_patterns("target", "logs"))
    write_notices(sample_notices(), landing)
    write_register(landing)
    write_totals(landing)
    build_raw(database, landing)
    assert build(copy, database) == 0
    return copy, database


def test_a_company_number_blocks_every_publication(project):
    copy, database = project
    model = copy / "models" / "marts" / "published" / "mart_cohort_failure.sql"
    description = model.with_name("_published.yml")
    start = "select\n    followed.creation_year,"
    assert start in model.read_text()
    model.write_text(
        model.read_text().replace(start, start.replace("\n", "\n    'x' as siren,\n", 1))
    )
    before = "  - name: mart_cohort_failure"
    head, tail = description.read_text().split(before)
    tail = tail.replace("columns:\n", "columns:\n      - {name: siren, data_type: varchar}\n", 1)
    description.write_text(head + before + tail)
    with duckdb.connect(str(database)) as connection:
        for table in PUBLISHED:
            connection.execute(f"create or replace table reporting.{table} as select 'former' as v")

    assert build(copy, database, "--select", "mart_failure_rate+", "mart_cohort_failure+") != 0

    with duckdb.connect(str(database), read_only=True) as connection:
        built = connection.execute("describe marts.mart_cohort_failure").fetchall()
        assert "siren" in [column[0] for column in built]
        for table in PUBLISHED:
            query = f"select * from reporting.{table}"  # noqa: S608
            assert connection.execute(query).fetchall() == [("former",)], table
