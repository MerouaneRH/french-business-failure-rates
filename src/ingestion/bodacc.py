"""Download BODACC insolvency notices, one publication month at a time.

Names and addresses are not requested, except the postcode: it is read in memory and only its
department is written. The free text of a judgment may name people: it is read in memory to find
the type of a catch-all notice, and only that type is written to the landing files.
"""

import json
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import httpx

from ingestion.http import get
from ingestion.judgment import CATCH_ALL_NATURES, classify_judgment
from ingestion.landing import LandingResult, write_landing
from ingestion.siren import normalize_siren

DATASET_URL = (
    "https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
    "annonces-commerciales"
)
FIELDS = (
    "id",
    "typeavis",
    "dateparution",
    "numerodepartement",
    "cp",
    "registre",
    "jugement",
    "parutionavisprecedent",
)
SCHEMA = {
    "id": "varchar",
    "notice_type": "varchar",
    "published_on": "date",
    "department_code": "varchar",
    "company_department_code": "varchar",
    "siren": "varchar",
    "siren_issue": "varchar",
    "judgment_family": "varchar",
    "judgment_nature": "varchar",
    "judgment_date": "varchar",
    "judgment_text_type": "varchar",
    "previous_notice_id": "varchar",
}


class IncompleteExportError(RuntimeError):
    """The export does not hold the number of notices announced by the API."""


def months(first: date, last: date) -> Iterator[tuple[date, date]]:
    """Yield (first day, first day of the next month) for every month from first to last."""
    current = first.replace(day=1)
    while current <= last:
        following = date(current.year + current.month // 12, current.month % 12 + 1, 1)
        yield current, following
        current = following


def _as_object(value: object) -> dict:
    """BODACC stores nested objects as JSON text."""
    if isinstance(value, str) and value:
        value = json.loads(value)
    return value if isinstance(value, dict) else {}


def repair_encoding(value: str | None) -> str | None:
    """Undo UTF-8 text once read as Windows-1252: 'procÃ©dure', found from 2016 to 2018."""
    if not value or "Ã" not in value:
        return value
    try:
        return value.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return value


def resolve_siren(registre: object) -> tuple[str | None, str | None]:
    """Return (siren, issue). The issue explains why a notice cannot be linked to one company."""
    values = registre if isinstance(registre, list) else str(registre or "").split(",")
    values = [value for value in values if value and str(value).strip()]
    if not values:
        return None, "missing_siren"
    found = {siren for value in values if (siren := normalize_siren(str(value)))}
    if not found:
        return None, "invalid_siren"
    if len(found) > 1:
        return None, "several_sirens"
    return found.pop(), None


def previous_notice_id(value: object) -> str | None:
    """Rebuild the id of the corrected or cancelled notice: series letter, issue, number."""
    link = _as_object(value)
    series = str(link.get("nomPublication") or "").strip()[-1:]
    issue, number = link.get("numeroParution"), link.get("numeroAnnonce")
    return f"{series}{issue}{number}" if series and issue and number else None


OVERSEAS_DEPARTMENTS = frozenset(
    ["971", "972", "973", "974", "975", "976", "977", "978", "984", "986", "987", "988"]
)
# Two islands left Guadeloupe in 2007 but kept its postcodes.
FORMER_GUADELOUPE = {"97133": "977", "97150": "978"}


def postcode_department(postcode: str | None) -> str | None:
    """Return the department of a French postcode, or None when it is missing or foreign."""
    if not postcode or not re.fullmatch(r"\d{5}", postcode.strip()):
        return None
    code = postcode.strip()
    if code.startswith("20"):  # Corsica: 200 and 201 in the south, 202 and 206 in the north
        return {"0": "2A", "1": "2A", "2": "2B", "6": "2B"}.get(code[2])
    if code in FORMER_GUADELOUPE:
        return FORMER_GUADELOUPE[code]
    if code[:2] in ("97", "98"):  # 980 is Monaco
        return code[:3] if code[:3] in OVERSEAS_DEPARTMENTS else None
    return code[:2] if "01" <= code[:2] <= "95" else None


def parse_notice(raw: dict) -> dict:
    judgment = _as_object(raw.get("jugement"))
    siren, issue = resolve_siren(raw.get("registre"))
    nature = judgment.get("nature")
    text = repair_encoding(judgment.get("complementJugement"))
    is_catch_all = repair_encoding(nature) in CATCH_ALL_NATURES
    return {
        "id": raw["id"],
        "notice_type": raw.get("typeavis"),
        "published_on": raw["dateparution"],
        # The first one is the department of the court, which can judge companies of its neighbours.
        "department_code": raw.get("numerodepartement"),
        "company_department_code": postcode_department(raw.get("cp")),
        "siren": siren,
        "siren_issue": issue,
        "judgment_family": judgment.get("famille"),
        "judgment_nature": nature,
        "judgment_date": judgment.get("date"),
        "judgment_text_type": classify_judgment(text) if is_catch_all else None,
        "previous_notice_id": previous_notice_id(raw.get("parutionavisprecedent")),
    }


def fetch_month(client: httpx.Client, start: date, end: date) -> list[dict]:
    """Return the parsed notices published in [start, end), or fail if any is missing."""
    where = (
        "familleavis='collective' "
        f"and dateparution>=date'{start.isoformat()}' and dateparution<date'{end.isoformat()}'"
    )
    expected = get(client, f"{DATASET_URL}/records", {"where": where, "limit": 0}).json()[
        "total_count"
    ]
    export = get(
        client,
        f"{DATASET_URL}/exports/jsonl",
        {"where": where, "select": ",".join(FIELDS)},
    )
    notices = [parse_notice(json.loads(line)) for line in export.text.splitlines() if line]
    unique = {notice["id"]: notice for notice in notices}
    if len(unique) != expected:
        raise IncompleteExportError(f"{start:%Y-%m}: {len(unique)} notices, {expected} expected")
    return list(unique.values())


def landing_file(start: date, landing: Path) -> Path:
    return landing / "bodacc" / f"publication_month={start:%Y-%m}" / "notices.parquet"


def ingest_month(client: httpx.Client, start: date, end: date, landing: Path) -> LandingResult:
    return write_landing(fetch_month(client, start, end), SCHEMA, landing_file(start, landing))
