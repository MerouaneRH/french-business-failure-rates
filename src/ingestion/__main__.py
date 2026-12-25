"""Command line.

python -m ingestion bodacc --from 2026-10 --to 2026-12
python -m ingestion sirene
python -m ingestion insee
python -m ingestion published
python -m ingestion load insee published bodacc sirene
python -m ingestion update
"""

import argparse
from datetime import date, datetime
from pathlib import Path

import httpx

from ingestion.bodacc import ingest_month, landing_file, months
from ingestion.insee import fetch_stock, land_active_stock
from ingestion.load import SOURCES, load_source
from ingestion.published import ingest_published
from ingestion.sirene import find_resources, ingest_stock
from ingestion.update import describe, update
from ingestion.warehouse import connect


def month(value: str) -> date:
    return datetime.strptime(value, "%Y-%m").date()  # noqa: DTZ007


def load(names: list[str], landing: Path) -> None:
    with connect("LOADER_SVC") as connection:
        for source in SOURCES:
            if source.name in names:
                result = load_source(connection, source, landing)
                state = f"{result.files} files, {result.rows} rows" if result.files else "unchanged"
                print(f"{result.table}: {state}", flush=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    bodacc = commands.add_parser("bodacc", help="download insolvency notices by publication month")
    bodacc.add_argument("--from", dest="first", type=month, required=True)
    bodacc.add_argument("--to", dest="last", type=month, required=True)
    bodacc.add_argument("--only-missing", action="store_true", help="skip months already landed")
    commands.add_parser("sirene", help="download the current company register and its history")
    commands.add_parser("insee", help="download the stock of active legal units")
    commands.add_parser("published", help="download the failures published by Banque de France")
    loading = commands.add_parser("load", help="load the landing files into Snowflake")
    loading.add_argument("sources", nargs="+", choices=sorted({source.name for source in SOURCES}))
    commands.add_parser("update", help="download what is new and load it, for the scheduled run")
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    landing, archive = args.data / "landing", args.data / "archive"

    if args.command == "load":
        load(args.sources, landing)
        return
    with httpx.Client(timeout=httpx.Timeout(30, read=180), follow_redirects=True) as client:
        if args.command == "update":
            try:
                update(client, landing, archive, date.today())
            except Exception as error:
                raise SystemExit(f"bodacc not updated: {describe(error)}") from None
        elif args.command == "bodacc":
            for start, end in months(args.first, args.last):
                if args.only_missing and landing_file(start, landing).exists():
                    continue
                result = ingest_month(client, start, end, landing)
                state = "written" if result.changed else "unchanged"
                print(f"bodacc {start:%Y-%m}: {result.rows} notices, {state}", flush=True)
        elif args.command == "sirene":
            for kind, resource in find_resources(client).items():
                rows = ingest_stock(client, resource, archive, landing)
                state = "already landed" if rows is None else f"{rows} rows"
                print(f"sirene {kind} {resource.stock_date}: {state}", flush=True)
        elif args.command == "published":
            result = ingest_published(client, landing)
            state = "written" if result.changed else "unchanged"
            print(f"published failures: {result.rows} rows, {state}")
        else:
            _, rows = land_active_stock(fetch_stock(client, archive / "insee.zip"), landing)
            print(f"insee active legal units: {rows} rows")


if __name__ == "__main__":
    main()
