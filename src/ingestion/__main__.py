"""Command line: python -m ingestion bodacc --from 2026-10 --to 2026-12"""

import argparse
from datetime import date, datetime
from pathlib import Path

import httpx

from ingestion.bodacc import ingest_month, months


def month(value: str) -> date:
    return datetime.strptime(value, "%Y-%m").date()  # noqa: DTZ007


def main() -> None:
    parser = argparse.ArgumentParser(prog="ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    bodacc = commands.add_parser("bodacc", help="download insolvency notices by publication month")
    bodacc.add_argument("--from", dest="first", type=month, required=True)
    bodacc.add_argument("--to", dest="last", type=month, required=True)
    bodacc.add_argument("--landing", type=Path, default=Path("data/landing"))
    args = parser.parse_args()

    with httpx.Client(timeout=httpx.Timeout(30, read=180), follow_redirects=True) as client:
        for start, end in months(args.first, args.last):
            result = ingest_month(client, start, end, args.landing)
            state = "written" if result.changed else "unchanged"
            print(f"bodacc {start:%Y-%m}: {result.rows} notices, {state}", flush=True)


if __name__ == "__main__":
    main()
