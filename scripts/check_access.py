"""Check in Snowflake what each role can do, and above all what it cannot do.

Usage: SNOWFLAKE_ACCOUNT=... uv run python scripts/check_access.py
Creates small probe tables and drops them.
"""

import sys

from snowflake.connector.errors import ProgrammingError

from ingestion.warehouse import connect

DBT_SCHEMAS = [
    "REFERENCE",
    "STAGING",
    "SNAPSHOTS",
    "INTERMEDIATE",
    "MARTS",
    "QUALITY",
    "REPORTING",
]
REFUSALS = ("not authorized", "insufficient privileges", "is not assigned to the executing user")

LOADER, TRANSFORMER = "LOADER_SVC", "TRANSFORMER_SVC"
ALLOWED, REFUSED = True, False

CHECKS = [
    (LOADER, ALLOWED, "create or replace table RAW.ACCESS_PROBE (id integer)"),
    (LOADER, ALLOWED, "insert into RAW.ACCESS_PROBE values (1)"),
    (LOADER, ALLOWED, "list @RAW.LANDING"),
    (LOADER, REFUSED, "create table STAGING.ACCESS_PROBE (id integer)"),
    (LOADER, REFUSED, "create table REPORTING.ACCESS_PROBE (id integer)"),
    (LOADER, REFUSED, "create schema ACCESS_PROBE"),
    (LOADER, REFUSED, "grant select on table RAW.ACCESS_PROBE to role REPORTER"),
    (LOADER, REFUSED, "use role ACCOUNTADMIN"),
    (LOADER, REFUSED, "use role TRANSFORMER"),
    (TRANSFORMER, ALLOWED, "select id from RAW.ACCESS_PROBE"),
    (TRANSFORMER, REFUSED, "insert into RAW.ACCESS_PROBE values (2)"),
    (TRANSFORMER, REFUSED, "delete from RAW.ACCESS_PROBE"),
    (TRANSFORMER, REFUSED, "drop table RAW.ACCESS_PROBE"),
    (TRANSFORMER, REFUSED, "create table RAW.ACCESS_PROBE_2 (id integer)"),
    (TRANSFORMER, REFUSED, "list @RAW.LANDING"),
    (TRANSFORMER, REFUSED, "create schema ACCESS_PROBE"),
    (TRANSFORMER, REFUSED, "use role ACCOUNTADMIN"),
    (TRANSFORMER, REFUSED, "use role LOADER"),
]

EXPECTED_WAREHOUSE = {
    "type": "STANDARD",
    "size": "X-Small",
    "auto_suspend": 60,
    "enable_query_acceleration": "false",
}


def is_allowed(cursor, statement: str) -> bool:
    try:
        cursor.execute(statement)
    except ProgrammingError as error:
        if any(text in str(error).lower() for text in REFUSALS):
            return False
        raise
    return True


def roles_reading(cursor, table: str) -> set[str]:
    """Roles that can select from a table, apart from its owner."""
    cursor.execute(f"show grants on table {table}")
    names = [column[0] for column in cursor.description]
    grants = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    return {grant["grantee_name"] for grant in grants if grant["privilege"] == "SELECT"}


def warehouse_settings(cursor) -> dict:
    cursor.execute("show warehouses like 'PIPELINE_WH'")
    names = [column[0] for column in cursor.description]
    row = dict(zip(names, cursor.fetchone(), strict=True))
    return {name: row[name] for name in EXPECTED_WAREHOUSE}


def main() -> int:
    failures = 0

    def report(correct: bool, label: str) -> None:
        nonlocal failures
        failures += not correct
        print(f"{'ok    ' if correct else 'WRONG '} {label}")

    with connect(LOADER) as loader, connect(TRANSFORMER) as transformer:
        cursors = {LOADER: loader.cursor(), TRANSFORMER: transformer.cursor()}
        settings = warehouse_settings(cursors[LOADER])
        report(settings == EXPECTED_WAREHOUSE, f"warehouse: {settings}")
        try:
            for user, expected, statement in CHECKS:
                result = is_allowed(cursors[user], statement)
                label = "allowed" if expected else "refused"
                report(result == expected, f"{user:16}{label}: {statement}")
            for schema in DBT_SCHEMAS:
                table = f"{schema}.ACCESS_PROBE"
                cursor = cursors[TRANSFORMER]
                cursor.execute(f"create or replace table {table} (id integer)")
                expected_readers = {"REPORTER"} if schema == "REPORTING" else set()
                readers = roles_reading(cursor, table)
                report(readers == expected_readers, f"readers of {schema}: {readers or 'none'}")
        finally:
            for schema in DBT_SCHEMAS:
                cursors[TRANSFORMER].execute(f"drop table if exists {schema}.ACCESS_PROBE")
            cursors[LOADER].execute("drop table if exists RAW.ACCESS_PROBE")
    print("Access is correct" if not failures else f"{failures} wrong result(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
