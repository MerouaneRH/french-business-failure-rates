"""Check in Snowflake what each role can do, and above all what it cannot do.

The list of grants must be exactly the expected one. A few statements are then really tried.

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

LOADER, TRANSFORMER, REPORTER = "LOADER_SVC", "TRANSFORMER_SVC", "REPORTER_SVC"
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
    (REPORTER, ALLOWED, "select count(*) from REPORTING.FAILURE_RATE"),
    (REPORTER, REFUSED, "select count(*) from MARTS.FCT_FAILURE"),
    (REPORTER, REFUSED, "select count(*) from RAW.BODACC_NOTICES"),
    (REPORTER, REFUSED, "delete from REPORTING.FAILURE_RATE"),
    (REPORTER, REFUSED, "create table REPORTING.ACCESS_PROBE (id integer)"),
    (REPORTER, REFUSED, "use role TRANSFORMER"),
]

SHARED = {("USAGE", "DATABASE", ""), ("USAGE", "WAREHOUSE", "")}
# Each grant is (privilege, kind of object, schema). The second set exists only once tables do.
EXPECTED_GRANTS = {
    "LOADER": (
        SHARED
        | {("USAGE", "SCHEMA", "RAW"), ("CREATE TABLE", "SCHEMA", "RAW")}
        | {("READ", "STAGE", "RAW"), ("WRITE", "STAGE", "RAW")},
        {("OWNERSHIP", "TABLE", "RAW")},
    ),
    "TRANSFORMER": (
        SHARED
        | {("USAGE", "SCHEMA", schema) for schema in ["RAW", *DBT_SCHEMAS]}
        | {("CREATE TABLE", "SCHEMA", schema) for schema in DBT_SCHEMAS}
        | {("CREATE VIEW", "SCHEMA", schema) for schema in DBT_SCHEMAS},
        {("SELECT", "TABLE", "RAW")}
        | {("OWNERSHIP", kind, schema) for kind in ("TABLE", "VIEW") for schema in DBT_SCHEMAS},
    ),
    "REPORTER": (
        SHARED
        | {("USAGE", "SCHEMA", "REPORTING"), ("USAGE", "SCHEMA", "DASHBOARD")}
        | {("CREATE STREAMLIT", "SCHEMA", "DASHBOARD"), ("CREATE STAGE", "SCHEMA", "DASHBOARD")},
        {("SELECT", "TABLE", "REPORTING"), ("SELECT", "VIEW", "REPORTING")}
        | {("OWNERSHIP", "STREAMLIT", "DASHBOARD"), ("OWNERSHIP", "STAGE", "DASHBOARD")},
    ),
}
EXPECTED_FUTURE_GRANTS = {
    "LOADER": set(),
    "TRANSFORMER": {("SELECT", "TABLE", "RAW")},
    "REPORTER": {("SELECT", "TABLE", "REPORTING"), ("SELECT", "VIEW", "REPORTING")},
}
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


def shown(cursor, statement: str) -> list[dict]:
    cursor.execute(statement)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def grants_of(cursor, role: str, future: bool = False) -> set[tuple[str, str, str]]:
    found = set()
    for grant in shown(cursor, f"show {'future ' if future else ''}grants to role {role}"):
        kind = grant["grant_on" if future else "granted_on"]
        parts = grant["name"].split(".")
        schema = parts[1] if len(parts) > 1 else ""
        found.add((grant["privilege"], kind, schema))
    return found


def grant_errors(found: set, required: set, optional: set) -> str:
    missing, extra = required - found, found - required - optional
    return ", ".join(
        [f"missing {g}" for g in sorted(missing)] + [f"extra {g}" for g in sorted(extra)]
    )


def warehouse_settings(cursor) -> dict:
    row = shown(cursor, "show warehouses like 'PIPELINE_WH'")[0]
    return {name: row[name] for name in EXPECTED_WAREHOUSE}


def main() -> int:
    failures = 0

    def report(correct: bool, label: str) -> None:
        nonlocal failures
        failures += not correct
        print(f"{'ok    ' if correct else 'WRONG '} {label}")

    users = {"LOADER": LOADER, "TRANSFORMER": TRANSFORMER, "REPORTER": REPORTER}
    with connect(LOADER) as loader, connect(TRANSFORMER) as builder, connect(REPORTER) as reporter:
        cursors = {
            LOADER: loader.cursor(),
            TRANSFORMER: builder.cursor(),
            REPORTER: reporter.cursor(),
        }
        settings = warehouse_settings(cursors[LOADER])
        report(settings == EXPECTED_WAREHOUSE, f"warehouse: {settings}")
        for role, user in users.items():
            roles = {grant["role"] for grant in shown(cursors[user], f"show grants to user {user}")}
            report(roles == {role}, f"roles of {user}: {roles}")
        for role, (required, optional) in EXPECTED_GRANTS.items():
            # A user sees only the grants on objects that it can see itself.
            cursor = cursors[users[role]]
            errors = grant_errors(grants_of(cursor, role), required, optional)
            report(not errors, f"grants of {role}: {errors or 'exact'}")
            errors = grant_errors(
                grants_of(cursor, role, True), EXPECTED_FUTURE_GRANTS[role], set()
            )
            report(not errors, f"future grants of {role}: {errors or 'exact'}")
        exposed = shown(
            cursors[TRANSFORMER],
            "select table_name from information_schema.columns "
            "where table_schema = 'REPORTING' and column_name ilike '%siren%'",
        )
        report(not exposed, f"SIREN columns in REPORTING: {len(exposed)}")
        try:
            for user, expected, statement in CHECKS:
                result = is_allowed(cursors[user], statement)
                label = "allowed" if expected else "refused"
                report(result == expected, f"{user:16}{label}: {statement}")
        finally:
            cursors[LOADER].execute("drop table if exists RAW.ACCESS_PROBE")
    print("Access is correct" if not failures else f"{failures} wrong result(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
