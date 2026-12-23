"""Count business failures from the landing files and compare them with Banque de France.

Exploration tool: it makes the figures of docs/plan.md reproducible until the dbt models replace it.
One failure is one episode per company. An episode starts with a redressement or a liquidation, and
ends when the procedure is closed or a plan is adopted. Sauvegarde is not a failure.
"""

import argparse
from pathlib import Path

import duckdb

MODELS = Path(__file__).with_name("failures.sql")

# Banque de France, 2026-10 release: totals over 12 months, and the 2010-2019 mean.
PERIODS = """
select period, first_day, last_day, year_count, published from (values
    ('Nov 2025 - Oct 2026', date '2025-11-01', date '2026-10-31', 1, 71153),
    ('Nov 2024 - Oct 2025', date '2024-11-01', date '2025-10-31', 1, 68083),
    ('yearly mean 2010-2019', date '2010-01-01', date '2019-12-31', 10, 59342)
) as p(period, first_day, last_day, year_count, published)
"""


def build(connection: duckdb.DuckDBPyConnection, landing: Path) -> None:
    pattern = str(landing / "bodacc" / "*" / "notices.parquet")
    connection.execute(
        "create table landing_notice as select * from read_parquet($p, hive_partitioning = false)",
        {"p": pattern},
    )
    connection.execute(MODELS.read_text(encoding="utf-8"))


def reconcile(connection: duckdb.DuckDBPyConnection) -> list[tuple]:
    return connection.execute(
        f"""
        select
            period,
            published,
            round(count(siren) / year_count) as with_siren,
            round(count(*) / year_count) as with_and_without_siren,
            round(100.0 * (count(siren) / year_count - published) / published, 1) as gap_with_siren,
            round(100.0 * (count(*) / year_count - published) / published, 1) as gap_all
        from ({PERIODS}) join failure on judged_on between first_day and last_day
        group by period, published, year_count
        order by min(first_day) desc
        """  # noqa: S608
    ).fetchall()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--landing", type=Path, default=Path("data/landing"))
    with duckdb.connect() as connection:
        build(connection, parser.parse_args().landing)
        print("period | published | with SIREN | all | gap with SIREN % | gap all %")
        for row in reconcile(connection):
            print(*row, sep=" | ")


if __name__ == "__main__":
    main()
