"""An incremental run must give the same tables as a full rebuild, on fictitious companies."""

import json
import os
import subprocess
from datetime import date
from pathlib import Path

import duckdb
import pytest
from build_local_raw import build_raw
from sample_landing import (
    CLOSURE,
    LIQUIDATION,
    REDRESSEMENT,
    fictitious_siren,
    notice,
    sample_notices,
    write_notices,
    write_register,
    write_totals,
)

from ingestion.bodacc import landing_file

DBT = Path(__file__).parent.parent / "dbt"
TABLES = {
    "intermediate.int_failures": "* exclude (last_batch_number)",
    "marts.fct_failure": "*",
    "quality.rejected_notices": "*",
    "reporting.mart_failure_rate": "*",
}
A, B, C, D, E, F, G, H, M, J, K, L = (fictitious_siren(n) for n in range(90000, 90012))
COMPANIES = (A, B, C, D, E, F, G, H, M, J, K, L)
STOCK_2027 = date(2027, 2, 1)
FEBRUARY, MARCH, JUNE = date(2025, 2, 5), date(2025, 3, 10), date(2025, 6, 10)


def dbt(database: Path, *arguments: str) -> None:
    command = ["dbt", "build", "--resource-type", "model", "--resource-type", "seed"]
    command += ["--resource-type", "snapshot"]
    command += ["--profiles-dir", ".", "--target-path", str(database.parent / "target")]
    command += ["--vars", json.dumps({"full_data": False}), *arguments]
    environment = os.environ | {"DBT_DUCKDB_PATH": str(database), "DBT_TARGET": "ci"}
    result = subprocess.run(command, cwd=DBT, env=environment, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-3000:]


def content(database: Path) -> dict[str, list]:
    with duckdb.connect(str(database), read_only=True) as connection:
        found = {}
        for table, columns in TABLES.items():
            where = "where failure_number > 0" if table.endswith("int_failures") else ""
            query = f"select {columns} from {table} {where} order by all"  # noqa: S608
            found[table] = connection.execute(query).fetchall()
        return found


def failures(database: Path, siren: str) -> list[date]:
    with duckdb.connect(str(database), read_only=True) as connection:
        query = "select judged_on from marts.fct_failure where siren = ? order by judged_on"
        return [row[0] for row in connection.execute(query, [siren]).fetchall()]


@pytest.fixture(scope="module")
def databases(tmp_path_factory):
    """First load, then a second one that changes the past in every way seen in BODACC."""
    folder = tmp_path_factory.mktemp("incremental")
    landing, database = folder / "landing", folder / "test.duckdb"
    first = [
        # the file of February will not be loaded again
        notice(900001, A, LIQUIDATION, FEBRUARY),
        notice(900002, B, LIQUIDATION, FEBRUARY),
        notice(900003, C, LIQUIDATION, MARCH),
        notice(900004, D, REDRESSEMENT, MARCH),
        notice(900005, D, LIQUIDATION, JUNE),
        notice(900010, F, LIQUIDATION, MARCH),
        notice(900011, G, LIQUIDATION, MARCH, notice_type="rectificatif")
        | {"previous_notice_id": "A900010", "published_on": "2025-07-20"},
        # corrected once in the first load: company M replaces H, and L replaces K
        notice(900020, H, LIQUIDATION, FEBRUARY),
        notice(900021, M, LIQUIDATION, FEBRUARY, notice_type="rectificatif")
        | {"previous_notice_id": "A900020", "published_on": "2025-07-20"},
        notice(900022, K, LIQUIDATION, FEBRUARY),
        notice(900023, L, LIQUIDATION, FEBRUARY, notice_type="rectificatif")
        | {"previous_notice_id": "A900022", "published_on": "2025-07-20"},
    ]
    rows = sample_notices()
    write_notices(rows + first, landing)
    write_register(landing)
    write_totals(landing)
    build_raw(database, landing)
    dbt(database)
    before = {siren: failures(database, siren) for siren in COMPANIES}

    link = {"published_on": "2025-08-20"}
    # The notices of companies C and F left the file of March.
    second = [row for row in first if row["id"] not in ("A900003", "A900010")]
    second += [
        notice(900006, A, LIQUIDATION, FEBRUARY, notice_type="annulation", **link)
        | {"previous_notice_id": "A900001"},
        notice(900007, E, LIQUIDATION, FEBRUARY, notice_type="rectificatif", **link)
        | {"previous_notice_id": "A900002"},
        # corrected again: company J replaces M, which no new notice names
        notice(900024, J, LIQUIDATION, FEBRUARY, notice_type="rectificatif", **link)
        | {"previous_notice_id": "A900020"},
        # cancelled: company L loses its failure, and the cancellation names K
        notice(900025, K, LIQUIDATION, FEBRUARY, notice_type="annulation", **link)
        | {"previous_notice_id": "A900022"},
        # a closure published late splits the single failure of company D
        notice(900008, D, CLOSURE, date(2025, 5, 2), **link),
    ]
    write_notices(rows + second, landing)
    write_register(landing, STOCK_2027)
    build_raw(database, landing)
    dbt(database)
    return database, before, landing


def test_each_change_of_the_past_reaches_the_failures(databases):
    database, before, _ = databases

    expected = {A: [FEBRUARY], B: [FEBRUARY], C: [MARCH], D: [MARCH], E: [], F: [], G: [MARCH]}
    assert before == expected | {H: [], M: [FEBRUARY], J: [], K: [], L: [FEBRUARY]}
    assert failures(database, A) == []  # cancelled
    assert failures(database, B) == []  # the correction names another company
    assert failures(database, E) == [FEBRUARY]
    assert failures(database, C) == []  # withdrawn
    assert failures(database, G) == []  # its correction remains, but the original was withdrawn
    assert (failures(database, M), failures(database, J)) == ([], [FEBRUARY])
    assert (failures(database, K), failures(database, L)) == ([], [])
    assert failures(database, D) == [MARCH, JUNE]


def test_incremental_run_equals_full_rebuild(databases):
    database, _, _ = databases
    incremental = content(database)

    dbt(database)
    assert content(database) == incremental, "a run without new data changed the tables"

    dbt(database, "--full-refresh")
    rebuilt = content(database)

    for table in TABLES:
        assert incremental[table] == rebuilt[table], table
        assert rebuilt[table], f"{table} is empty"


def test_the_changed_month_was_really_loaded_again(databases):
    _, _, landing = databases
    with duckdb.connect() as connection:
        path = str(landing_file(date(2025, 3, 1), landing))
        ids = connection.execute("select id from read_parquet(?)", [path]).fetchall()
    assert ("A900003",) not in ids
    assert ("A900004",) in ids


def test_the_new_nomenclature_keeps_the_sectors_and_starts_a_new_version(databases):
    database, _, _ = databases
    with duckdb.connect(str(database), read_only=True) as connection:

        def rows(query):
            return connection.execute(query).fetchall()

        sources = rows(
            "select distinct sector_source from marts.fct_failure where sector_code != 'OTHER'"
        )
        assert ("judgment_date",) in sources
        without_sector = rows(
            "select count(*) from marts.fct_failure join marts.dim_company using (siren) "
            "where fct_failure.sector_code = 'OTHER'"
        )
        assert without_sector == [(0,)]
        versions = rows(
            "select activity_nomenclature, dbt_valid_from::date, dbt_valid_to::date, "
            "count(*) = (select count(distinct siren) from snapshots.snap_companies) "
            "from snapshots.snap_companies group by all order by 2"
        )
    assert versions == [
        ("NAFRev2", date(2026, 12, 1), STOCK_2027, True),
        ("NAF2025", STOCK_2027, None, True),
    ]
