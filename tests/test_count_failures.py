from datetime import date

import duckdb
import pytest
from count_failures import build

from ingestion.bodacc import SCHEMA
from ingestion.landing import write_landing

OPENING = "Jugement d'ouverture"
LIQUIDATION = "Jugement d'ouverture de liquidation judiciaire"
REDRESSEMENT = "Jugement d'ouverture d'une procédure de redressement judiciaire"
RESOLUTION = (
    "Jugement prononçant la résolution du plan de redressement et la liquidation judiciaire"
)
PLAN = ("Extrait de jugement", "Jugement de plan de redressement")
CLOSURE = ("Jugement de clôture", "Jugement de clôture pour insuffisance d'actif")
CLAIMS = (
    "Avis de dépôt",
    "Liste des créances nées après le jugement d'ouverture d'une procédure de liquidation "
    "judiciaire",
)
CATCH_ALL = ("Extrait de jugement", "Autre jugement et ordonnance")


def notice(number, label, judged="2026-03-10", published="2026-03-20", **changes):
    family, nature = label if isinstance(label, tuple) else (OPENING, label)
    row = dict.fromkeys(SCHEMA) | {
        "id": f"A{number}",
        "notice_type": "annonce",
        "published_on": published,
        "department_code": "75",
        "siren": "732829320",
        "judgment_family": family,
        "judgment_nature": nature,
        "judgment_date": judged,
    }
    return row | changes


@pytest.fixture
def count(tmp_path):
    def run(*rows, columns="judged_on"):
        write_landing(rows, SCHEMA, tmp_path / "bodacc" / "month" / "notices.parquet")
        with duckdb.connect() as connection:
            build(connection, tmp_path)
            query = f"select {columns} from failure order by judged_on"  # noqa: S608
            return [row[0] for row in connection.execute(query).fetchall()]

    return run


MARCH, JUNE, SEPTEMBER = "2026-03-10", "2026-06-10", "2026-09-10"


@pytest.mark.parametrize(
    ("events", "failures"),
    [
        ([(REDRESSEMENT, MARCH), (LIQUIDATION, JUNE)], 1),
        ([(REDRESSEMENT, MARCH), (CLOSURE, JUNE), (LIQUIDATION, SEPTEMBER)], 2),
        ([(REDRESSEMENT, MARCH), (PLAN, JUNE), (RESOLUTION, SEPTEMBER)], 2),
        ([(REDRESSEMENT, MARCH), (RESOLUTION, SEPTEMBER)], 2),
        ([(RESOLUTION, MARCH), (LIQUIDATION, MARCH)], 1),
        ([(LIQUIDATION, MARCH), (CLAIMS, SEPTEMBER)], 1),
        ([(CLAIMS, SEPTEMBER)], 0),
        ([("Jugement d'ouverture d'une procédure de sauvegarde", MARCH)], 0),
        ([("Jugement d'ouverture d'une procÃ©dure de redressement judiciaire", MARCH)], 1),
    ],
)
def test_failure_episodes(count, events, failures):
    rows = [notice(i, label, judged) for i, (label, judged) in enumerate(events)]
    assert len(count(*rows)) == failures


def test_unclear_liquidation_counts_only_without_an_open_procedure(count):
    unclear = notice(2, CATCH_ALL, JUNE, judgment_text_type="liquidation_unspecified")
    assert len(count(unclear)) == 1
    assert count(notice(1, REDRESSEMENT, MARCH), unclear) == [date(2026, 3, 10)]


def test_cancelled_notice_is_removed(count):
    cancellation = notice(2, LIQUIDATION, None, notice_type="annulation", previous_notice_id="A1")
    assert count(notice(1, LIQUIDATION), cancellation) == []


def test_correction_replaces_the_original(count):
    correction = notice(
        2, LIQUIDATION, "2026-03-11", notice_type="rectificatif", previous_notice_id="A1"
    )
    assert count(notice(1, LIQUIDATION), correction) == [date(2026, 3, 11)]


def test_notices_without_a_company_are_counted_one_by_one(count):
    rows = [notice(i, LIQUIDATION, siren=None) for i in range(2)]
    assert count(*rows, columns="siren") == [None, None]


@pytest.mark.parametrize("text", ["1er août 2008", "1\u00a0août\u00a02008", "2008-08-01"])
def test_every_date_format_is_read(count, text):
    assert count(notice(1, LIQUIDATION, text, "2008-08-20")) == [date(2008, 8, 1)]


def test_swapped_publication_date_is_repaired(tmp_path):
    row = notice(1, LIQUIDATION, "20 janvier 2012", "2012-01-02")
    write_landing([row], SCHEMA, tmp_path / "bodacc" / "month" / "notices.parquet")
    with duckdb.connect() as connection:
        build(connection, tmp_path)
        found = connection.execute("select published_on from current_notice").fetchone()
    assert found == (date(2012, 2, 1),)
