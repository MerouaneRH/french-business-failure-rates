"""Command line.

python -m ingestion bodacc --from 2026-10 --to 2026-12
python -m ingestion sirene
python -m ingestion insee
"""

import argparse
from datetime import date, datetime
from pathlib import Path

import httpx

from ingestion.bodacc import ingest_month, landing_file, months
from ingestion.download import download_verified
from ingestion.insee import fetch_stock, land_active_stock
from ingestion.sirene import find_resources, land_stock


def month(value: str) -> date:
    return datetime.strptime(value, "%Y-%m").date()  # noqa: DTZ007


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ingestion")
    commands = parser.add_subparsers(dest="command", required=True)
    bodacc = commands.add_parser("bodacc", help="download insolvency notices by publication month")
    bodacc.add_argument("--from", dest="first", type=month, required=True)
    bodacc.add_argument("--to", dest="last", type=month, required=True)
    bodacc.add_argument("--only-missing", action="store_true", help="skip months already landed")
    commands.add_parser("sirene", help="download the current company register and its history")
    commands.add_parser("insee", help="download the stock of active legal units")
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    landing, archive = args.data / "landing", args.data / "archive"

    with httpx.Client(timeout=httpx.Timeout(30, read=180), follow_redirects=True) as client:
        if args.command == "bodacc":
            for start, end in months(args.first, args.last):
                if args.only_missing and landing_file(start, landing).exists():
                    continue
                result = ingest_month(client, start, end, landing)
                state = "written" if result.changed else "unchanged"
                print(f"bodacc {start:%Y-%m}: {result.rows} notices, {state}", flush=True)
        elif args.command == "sirene":
            for kind, resource in find_resources(client).items():
                file = archive / "sirene" / resource.stock_date.isoformat() / f"{kind}.parquet"
                download_verified(client, resource.url, file, resource.size, resource.sha1)
                _, rows = land_stock(file, kind, resource.stock_date, landing)
                print(f"sirene {kind} {resource.stock_date}: {rows} rows", flush=True)
        else:
            _, rows = land_active_stock(fetch_stock(client, archive / "insee.zip"), landing)
            print(f"insee active legal units: {rows} rows")


if __name__ == "__main__":
    main()
