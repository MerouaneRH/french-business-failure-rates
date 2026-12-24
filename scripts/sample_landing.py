"""Write landing files of FICTITIOUS companies, so that the CI can run dbt without real data.

Every SIREN starts with 999 and every figure is invented: the results mean nothing.

uv run python scripts/sample_landing.py --landing dbt/target/sample_landing
"""

import argparse
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import duckdb

from ingestion.bodacc import SCHEMA, landing_file
from ingestion.landing import sql_text, write_landing
from ingestion.load import SOURCES
from ingestion.siren import is_valid_siren

STOCK_DATE = date(2026, 12, 1)
NAF_2025_START = date(2027, 1, 5)
COMPANY_COUNT = 320
DEPARTMENTS = ["75", "25", "974", "2A"]
ACTIVITIES = ["4120A", "4711B", "4941A", "5610A", "6201Z", "6419Z", "6820A", "7022Z", "8559A"]
ACTIVITIES += ["1071C", "0111Z"]

OPENING, OTHER = "Jugement d'ouverture", "Extrait de jugement"
LIQUIDATION = (OPENING, "Jugement d'ouverture de liquidation judiciaire")
REDRESSEMENT = (OPENING, "Jugement d'ouverture d'une procédure de redressement judiciaire")
SAUVEGARDE = (OPENING, "Jugement d'ouverture d'une procédure de sauvegarde")
PLAN = (OTHER, "Jugement de plan de redressement")
CLOSURE = ("Jugement de clôture", "Jugement de clôture pour insuffisance d'actif")
RESOLUTION = (
    "Jugement prononçant",
    "Jugement prononçant la résolution du plan de redressement et la liquidation judiciaire",
)
CLAIMS = ("Avis de dépôt", "Liste des créances nées après le jugement d'ouverture")
CATCH_ALL = (OTHER, "Autre jugement et ordonnance")
SCENARIOS = [
    [LIQUIDATION],
    [REDRESSEMENT, LIQUIDATION],
    [REDRESSEMENT, PLAN, RESOLUTION],
    [REDRESSEMENT, CLOSURE, LIQUIDATION],
    [SAUVEGARDE],
    [CATCH_ALL],
    [LIQUIDATION, CLAIMS, CLOSURE],
    [CLAIMS],
]


def fictitious_siren(number: int) -> str:
    start = f"999{number:05d}"
    return next(f"{start}{digit}" for digit in range(10) if is_valid_siren(f"{start}{digit}"))


def notice(number: int, siren: str | None, label: tuple[str, str], judged: date, **changes) -> dict:
    row = dict.fromkeys(SCHEMA) | {
        "id": f"A{number:06d}",
        "notice_type": "annonce",
        "published_on": (judged + timedelta(days=12)).isoformat(),
        "department_code": "75",
        "company_department_code": "75",
        "siren": siren,
        "siren_issue": None if siren else "missing_siren",
        "judgment_family": label[0],
        "judgment_nature": label[1],
        "judgment_date": judged.isoformat(),
        "judgment_text_type": "opening_liquidation" if label == CATCH_ALL else None,
    }
    return row | changes


def sample_notices() -> list[dict]:
    rows = []
    for company in range(COMPANY_COUNT):
        first = date(2013, 1, 10) + timedelta(days=15 * company)
        department = DEPARTMENTS[company % len(DEPARTMENTS)]
        for step, label in enumerate(SCENARIOS[company % len(SCENARIOS)]):
            judged = first + timedelta(days=150 * step)
            if judged > date(2026, 11, 30):
                continue
            siren = fictitious_siren(company) if company % 20 != 19 else None
            changes = {"company_department_code": department}
            if department == "25":  # judged by the court of a neighbouring department
                changes["department_code"] = "90"
            rows.append(notice(len(rows), siren, label, judged, **changes))
    return rows


def write_notices(rows: list[dict], landing: Path) -> None:
    months = defaultdict(list)
    for row in rows:
        months[row["published_on"][:7]].append(row)
    for month, content in months.items():
        write_landing(content, SCHEMA, landing_file(date.fromisoformat(f"{month}-01"), landing))


def _write_table(rows: list[tuple], table: str, path: Path) -> None:
    columns = next(source.columns for source in SOURCES if source.table == f"RAW.{table}")
    path.parent.mkdir(parents=True, exist_ok=True)
    types = {"timestamp_ntz": "timestamp"}
    declared = ", ".join(f"{name} {types.get(kind, kind)}" for name, kind in columns.items())
    marks = ", ".join(["?"] * len(columns))
    with duckdb.connect() as connection:
        connection.execute(f"create table content ({declared})")
        connection.executemany(f"insert into content values ({marks})", rows)  # noqa: S608
        connection.execute(f"copy content to {sql_text(path)} (format parquet)")


def write_register(landing: Path, stock_date: date = STOCK_DATE) -> None:
    """Company register and its history. One company in 40 is left out.

    A file of 2027 uses NAF 2025: every current period is closed and a new one starts.
    """
    units, history = [], []
    for company in range(COMPANY_COUNT + 80):
        if company % 40 == 8:
            continue
        siren, code = fictitious_siren(company), ACTIVITIES[company % len(ACTIVITIES)]
        former = ACTIVITIES[(company + 1) % len(ACTIVITIES)]
        category = "1000" if company % 3 == 0 else "5710"
        created = date(2008, 1, 5) + timedelta(days=11 * company)
        changed = created + timedelta(days=900)
        nomenclature, last_day = "NAFRev2", None
        if stock_date >= NAF_2025_START:
            nomenclature, last_day = "NAF2025", NAF_2025_START - timedelta(days=1)
            history.append((siren, NAF_2025_START, None, "A", category, code, nomenclature))
        unit = (siren, "O", created, "A", int(category), "NN", code, nomenclature, None, None)
        units.append(unit)
        first_end = changed - timedelta(days=1)
        history.append((siren, None, first_end, "A", category, former, "NAFRev2"))
        history.append((siren, changed, last_day, "A", category, code, "NAFRev2"))
    dated = f"stock_date={stock_date.isoformat()}/part.parquet"
    _write_table(units, "SIRENE_LEGAL_UNITS", landing / f"sirene/legal_units/{dated}")
    path = landing / f"sirene/legal_unit_history/{dated}"
    _write_table(history, "SIRENE_LEGAL_UNIT_HISTORY", path)


def write_totals(landing: Path) -> None:
    """Active stock and published failures."""
    stock = [
        (year, department, code, 100 + 10 * position, "F", "A")
        for year in range(2014, 2025)
        for department in DEPARTMENTS
        for position, code in enumerate(ACTIVITIES)
    ]
    published = [
        (f"{department}:{sector}:{year}", department, sector, date(year, 12, 31), 25)
        for year in range(2014, 2026)
        for department, sector in [
            ("ALL", "ALL"),
            ("ALL", "FZ"),
            *((d, "ALL") for d in DEPARTMENTS),
        ]
    ]
    path = landing / "insee/active_legal_units/part.parquet"
    _write_table(stock, "INSEE_ACTIVE_LEGAL_UNITS", path)
    path = landing / "bdf/published_failures/part.parquet"
    _write_table(published, "BDF_PUBLISHED_FAILURES", path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--landing", type=Path, required=True)
    landing = parser.parse_args().landing
    write_notices(sample_notices(), landing)
    write_register(landing)
    write_totals(landing)


if __name__ == "__main__":
    main()
