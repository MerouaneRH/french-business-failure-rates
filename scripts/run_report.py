"""Write the report of a dbt run in Markdown: tests, slowest steps, quality measures.

uv run python scripts/run_report.py dbt/target/snowflake/run_results.json

Only the kind of an error is written, never its text: a database can quote the value that caused it.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

from ingestion.warehouse import connect

MEASURES = """
with runs as (
    select run_id, max(run_at) as run_at
    from QUALITY.QUALITY_REPORT
    group by run_id
),
former as (
    select run_id from runs
    where run_id != %(run_id)s
    order by run_at desc
    limit 1
)
select
    measure,
    max(case when run_id = %(run_id)s then measured_value end) as this_run,
    max(case when run_id != %(run_id)s then measured_value end) as previous_run
from QUALITY.QUALITY_REPORT
where run_id = %(run_id)s or run_id in (select run_id from former)
group by measure
order by measure
"""


def number(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def reason(message: str | None) -> str:
    """The count of a failed test, or the code of a database error."""
    found = re.search(r"Got \d+ results?|\b\d{6} \(\w{5}\)", message or "")
    return found[0] if found else "see the log of the run"


def steps_section(results: list[dict]) -> list[str]:
    statuses = Counter(result["status"] for result in results)
    lines = ["## dbt", "", ", ".join(f"{count} {name}" for name, count in statuses.most_common())]
    failed = [r for r in results if r["status"] in ("error", "fail", "warn")]
    if failed:
        lines += ["", "| Failed or warned | Status | Reason |", "|---|---|---|"]
        for result in failed:
            name = result["unique_id"].split(".")[2]
            lines.append(f"| {name} | {result['status']} | {reason(result.get('message'))} |")
    slowest = sorted(results, key=lambda result: -result["execution_time"])[:5]
    lines += ["", "| Slowest steps | Seconds |", "|---|---|"]
    lines += [f"| {r['unique_id'].split('.')[2]} | {r['execution_time']:.0f} |" for r in slowest]
    return lines


def measures_section(rows: list[tuple]) -> list[str]:
    lines = ["", "## Data quality", ""]
    if not any(now is not None for _, now, _ in rows):
        lines += ["**This run did not reach the quality report.** Figures of the previous run:", ""]
    lines += ["| Measure | This run | Previous run |", "|---|---|---|"]
    return lines + [f"| {name} | {number(now)} | {number(before)} |" for name, now, before in rows]


def main() -> None:
    run = json.loads(Path(sys.argv[1]).read_text())
    print("\n".join(steps_section(run["results"])), flush=True)
    with connect("TRANSFORMER_SVC") as connection:
        cursor = connection.cursor()
        cursor.execute(MEASURES, {"run_id": run["metadata"]["invocation_id"]})
        print("\n".join(measures_section(cursor.fetchall())))


if __name__ == "__main__":
    main()
