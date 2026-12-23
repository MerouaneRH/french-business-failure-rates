"""Download BODACC insolvency notices, one publication month at a time.

Names and addresses are not requested. The free text of a judgment may name people: it is read in
memory to find the type of a catch-all notice, and only that type is written to the landing files.
"""

import json
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import httpx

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
    "registre",
    "jugement",
    "parutionavisprecedent",
)
SCHEMA = {
    "id": "varchar",
    "notice_type": "varchar",
    "published_on": "date",
    "department_code": "varchar",
    "siren": "varchar",
    "siren_issue": "varchar",
    "judgment_family": "varchar",
    "judgment_nature": "varchar",
    "judgment_date": "varchar",
    "judgment_text_type": "varchar",
    "previous_notice_id": "varchar",
}
ATTEMPTS = 4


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


def parse_notice(raw: dict) -> dict:
    judgment = _as_object(raw.get("jugement"))
    siren, issue = resolve_siren(raw.get("registre"))
    nature = judgment.get("nature")
    text = judgment.get("complementJugement")
    return {
        "id": raw["id"],
        "notice_type": raw.get("typeavis"),
        "published_on": raw["dateparution"],
        "department_code": raw.get("numerodepartement"),
        "siren": siren,
        "siren_issue": issue,
        "judgment_family": judgment.get("famille"),
        "judgment_nature": nature,
        "judgment_date": judgment.get("date"),
        "judgment_text_type": classify_judgment(text) if nature in CATCH_ALL_NATURES else None,
        "previous_notice_id": previous_notice_id(raw.get("parutionavisprecedent")),
    }


def _get(client: httpx.Client, path: str, params: dict) -> httpx.Response:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = client.get(f"{DATASET_URL}/{path}", params=params)
            if response.status_code != 429 and response.status_code < 500:
                return response.raise_for_status()
            error: Exception = httpx.HTTPStatusError(
                f"HTTP {response.status_code}", request=response.request, response=response
            )
        except httpx.TransportError as transport_error:
            error = transport_error
        if attempt < ATTEMPTS:
            time.sleep(2**attempt)
    raise error


def fetch_month(client: httpx.Client, start: date, end: date) -> list[dict]:
    """Return the parsed notices published in [start, end), or fail if any is missing."""
    where = (
        "familleavis='collective' "
        f"and dateparution>=date'{start.isoformat()}' and dateparution<date'{end.isoformat()}'"
    )
    expected = _get(client, "records", {"where": where, "limit": 0}).json()["total_count"]
    export = _get(client, "exports/jsonl", {"where": where, "select": ",".join(FIELDS)})
    notices = [parse_notice(json.loads(line)) for line in export.text.splitlines() if line]
    unique = {notice["id"]: notice for notice in notices}
    if len(unique) != expected:
        raise IncompleteExportError(f"{start:%Y-%m}: {len(unique)} notices, {expected} expected")
    return list(unique.values())


def landing_file(start: date, landing: Path) -> Path:
    return landing / "bodacc" / f"publication_month={start:%Y-%m}" / "notices.parquet"


def ingest_month(client: httpx.Client, start: date, end: date, landing: Path) -> LandingResult:
    return write_landing(fetch_month(client, start, end), SCHEMA, landing_file(start, landing))
