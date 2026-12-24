import json
from datetime import date

import duckdb
import httpx
import pytest

from ingestion.bodacc import (
    SCHEMA,
    IncompleteExportError,
    fetch_month,
    ingest_month,
    months,
    parse_notice,
    postcode_department,
)

START, END = date(2026, 10, 1), date(2026, 11, 1)


def raw_notice(number=1, **changes):
    notice = {
        "id": f"A20260200{number}",
        "typeavis": "annonce",
        "dateparution": "2026-10-15",
        "numerodepartement": "75",
        "cp": "92100",
        "registre": ["732829320", "732 829 320"],
        "jugement": json.dumps(
            {
                "famille": "Jugement d'ouverture",
                "nature": "Jugement d'ouverture de liquidation judiciaire",
                "date": "2026-10-08",
                "complementJugement": "free text that may name a person",
            }
        ),
        "parutionavisprecedent": None,
    }
    return notice | changes


def client_for(notices, total=None, failures=0, failure_status=503):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) <= failures:
            return httpx.Response(failure_status)
        if request.url.path.endswith("/records"):
            return httpx.Response(
                200, json={"total_count": len(notices) if total is None else total}
            )
        return httpx.Response(200, text="\n".join(json.dumps(n) for n in notices))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    client.calls = calls
    return client


def test_months_cross_the_year():
    assert list(months(date(2026, 11, 20), date(2027, 1, 3))) == [
        (date(2026, 11, 1), date(2026, 12, 1)),
        (date(2026, 12, 1), date(2027, 1, 1)),
        (date(2027, 1, 1), date(2027, 2, 1)),
    ]


def test_notice_is_flattened_without_free_text():
    notice = parse_notice(raw_notice())
    assert notice["siren"] == "732829320"
    assert notice["siren_issue"] is None
    assert notice["judgment_date"] == "2026-10-08"
    assert "free text" not in json.dumps(notice)


@pytest.mark.parametrize(
    ("registre", "issue"),
    [
        (None, "missing_siren"),
        ([], "missing_siren"),
        ([" "], "missing_siren"),
        (["123456789"], "invalid_siren"),
        (["732829320", "356000000"], "several_sirens"),
    ],
)
def test_unusable_company_numbers_get_a_reason(registre, issue):
    notice = parse_notice(raw_notice(registre=registre))
    assert (notice["siren"], notice["siren_issue"]) == (None, issue)


def test_catch_all_notice_keeps_the_type_but_not_the_text():
    judgment = {
        "nature": "Autre jugement et ordonnance",
        "complementJugement": "Ouvre la procédure de redressement - mandataire : Jane Example",
    }
    notice = parse_notice(raw_notice(jugement=json.dumps(judgment)))
    assert notice["judgment_text_type"] == "opening_redressement"
    assert "Example" not in json.dumps(notice)


def test_badly_encoded_catch_all_label_is_still_classified():
    judgment = {
        "nature": "Autre jugement prononÃ§ant",
        "complementJugement": "Ouvre la procÃ©dure de redressement",
    }
    notice = parse_notice(raw_notice(jugement=json.dumps(judgment)))
    assert notice["judgment_text_type"] == "opening_redressement"
    assert notice["judgment_nature"] == "Autre jugement prononÃ§ant"


def test_labelled_notice_is_not_classified_again():
    assert parse_notice(raw_notice())["judgment_text_type"] is None


def test_one_valid_number_is_enough():
    assert parse_notice(raw_notice(registre=["732829320", "unknown"]))["siren"] == "732829320"


def test_correction_points_to_the_original_notice():
    link = {"nomPublication": "BODACC A", "numeroParution": "20250225", "numeroAnnonce": "4921"}
    notice = parse_notice(raw_notice(parutionavisprecedent=json.dumps(link)))
    assert notice["previous_notice_id"] == "A202502254921"


@pytest.mark.parametrize(
    ("postcode", "department"),
    [
        ("25200", "25"),
        ("01000", "01"),
        ("20000", "2A"),
        ("20137", "2A"),
        ("20200", "2B"),
        ("20600", "2B"),
        ("97400", "974"),
        ("97150", "978"),
        ("97133", "977"),
        ("98000", None),
        ("99123", None),
        ("00100", None),
        ("L-1234", None),
        ("", None),
        (None, None),
    ],
)
def test_department_of_a_postcode(postcode, department):
    assert postcode_department(postcode) == department


def test_only_the_department_of_the_postcode_is_kept():
    notice = parse_notice(raw_notice(cp="25200", numerodepartement="90"))
    assert (notice["department_code"], notice["company_department_code"]) == ("90", "25")
    assert "25200" not in json.dumps(notice)


def test_personal_fields_are_never_requested():
    client = client_for([raw_notice()])
    fetch_month(client, START, END)
    selected = client.calls[-1].url.params["select"].split(",")
    assert not {"commercant", "listepersonnes", "ville", "tribunal"} & set(selected)


def test_truncated_export_is_refused():
    with pytest.raises(IncompleteExportError, match="1 notices, 2 expected"):
        fetch_month(client_for([raw_notice()], total=2), START, END)


@pytest.mark.parametrize("status", [429, 503])
def test_temporary_server_errors_are_retried(status):
    client = client_for([raw_notice()], failures=2, failure_status=status)
    assert len(fetch_month(client, START, END)) == 1


def test_only_insolvency_notices_of_the_month_are_requested():
    client = client_for([raw_notice()])
    fetch_month(client, START, END)
    for call in client.calls:
        where = call.url.params["where"]
        assert "familleavis='collective'" in where
        assert "dateparution>=date'2026-10-01'" in where
        assert "dateparution<date'2026-11-01'" in where


def test_lasting_server_error_is_raised():
    with pytest.raises(httpx.HTTPStatusError):
        fetch_month(client_for([raw_notice()], failures=99), START, END)


def test_same_month_twice_changes_nothing(tmp_path):
    notices = [raw_notice(2), raw_notice(1)]
    first = ingest_month(client_for(notices), START, END, tmp_path)
    content = first.path.read_bytes()
    second = ingest_month(client_for(notices[::-1]), START, END, tmp_path)
    assert (first.rows, first.changed) == (2, True)
    assert (second.rows, second.changed) == (2, False)
    assert second.path.read_bytes() == content


def test_late_notice_replaces_the_month_without_duplicates(tmp_path):
    ingest_month(client_for([raw_notice(1)]), START, END, tmp_path)
    result = ingest_month(client_for([raw_notice(1), raw_notice(2)]), START, END, tmp_path)
    query = f"select count(*), count(distinct id), min(published_on) from '{result.path}'"  # noqa: S608
    assert result.changed
    assert duckdb.sql(query).fetchall() == [(2, 2, date(2026, 10, 15))]


def test_failed_run_keeps_the_previous_file(tmp_path):
    first = ingest_month(client_for([raw_notice(1)]), START, END, tmp_path)
    content = first.path.read_bytes()
    with pytest.raises(IncompleteExportError):
        ingest_month(client_for([raw_notice(1)], total=5), START, END, tmp_path)
    assert first.path.read_bytes() == content
    assert not list(tmp_path.rglob("*.tmp"))


def test_crash_while_writing_keeps_the_previous_file(tmp_path, monkeypatch):
    first = ingest_month(client_for([raw_notice(1)]), START, END, tmp_path)
    content = first.path.read_bytes()

    def crash(source, target):
        assert first.path.read_bytes() == content
        raise OSError("disk full")

    monkeypatch.setattr("ingestion.landing.os.replace", crash)
    with pytest.raises(OSError, match="disk full"):
        ingest_month(client_for([raw_notice(1), raw_notice(2)]), START, END, tmp_path)
    assert first.path.read_bytes() == content


def test_damaged_file_is_written_again(tmp_path):
    first = ingest_month(client_for([raw_notice()]), START, END, tmp_path)
    content = first.path.read_bytes()
    first.path.write_bytes(content[:-10])
    assert ingest_month(client_for([raw_notice()]), START, END, tmp_path).changed
    assert first.path.read_bytes() == content


def test_columns_are_the_schema_even_in_a_folder_with_an_apostrophe(tmp_path):
    result = ingest_month(client_for([raw_notice()]), START, END, tmp_path / "l'essai")
    with duckdb.connect() as connection:
        table = connection.read_parquet(str(result.path), hive_partitioning=False)
        assert table.columns == list(SCHEMA)


def test_empty_month_gives_an_empty_file(tmp_path):
    result = ingest_month(client_for([]), START, END, tmp_path)
    assert duckdb.sql(f"select count(*) from '{result.path}'").fetchall() == [(0,)]  # noqa: S608
