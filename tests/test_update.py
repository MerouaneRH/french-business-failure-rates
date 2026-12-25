from datetime import date

import pytest

from ingestion import __main__ as command
from ingestion import update as module
from ingestion.landing import LandingResult
from ingestion.load import LoadResult
from ingestion.sirene import Resource


@pytest.mark.parametrize(
    ("today", "first"),
    [
        (date(2026, 12, 24), date(2026, 10, 1)),
        (date(2027, 1, 5), date(2026, 11, 1)),
        (date(2027, 2, 28), date(2026, 12, 1)),
    ],
)
def test_the_two_previous_months_are_read_again(today, first):
    assert module.recent_months(today) == (first, today.replace(day=1))


class Connection:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Run an update where every source is replaced by one that writes an empty file."""
    landing, done = tmp_path / "landing", []

    def write(name):
        path = landing / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        done.append(name)
        return LandingResult(path, rows=1, changed=True)

    def ingest_month(client, start, end, folder):
        return write(f"bodacc/publication_month={start:%Y-%m}/notices.parquet")

    def land_active_stock(archive, folder):
        return write("insee/active_legal_units/part.parquet").path, 1

    def ingest_stock(client, resource, archive, folder):
        write(f"sirene/{resource.kind}/stock_date={resource.stock_date}/part.parquet")
        return 1

    def load_source(connection, source, folder):
        done.append(f"load {source.table}")
        return LoadResult(source.table, 1, 1)

    resources = {
        kind: Resource(kind, "url", 1, "sha1", date(2027, 1, 5))
        for kind in ("legal_units", "legal_unit_history")
    }
    monkeypatch.setattr(module, "connect", lambda user: Connection())
    monkeypatch.setattr(module.bodacc, "ingest_month", ingest_month)
    monkeypatch.setattr(
        module.published,
        "ingest_published",
        lambda *_: write("bdf/published_failures/part.parquet"),
    )
    monkeypatch.setattr(module.insee, "fetch_stock", lambda *_: tmp_path)
    monkeypatch.setattr(module.insee, "land_active_stock", land_active_stock)
    monkeypatch.setattr(module.sirene, "find_resources", lambda client: resources)
    monkeypatch.setattr(module.sirene, "ingest_stock", ingest_stock)
    monkeypatch.setattr(module, "load_source", load_source)

    def execute(known=frozenset()):
        monkeypatch.setattr(module, "known_files", lambda connection: known)
        done.append(module.update(None, landing, tmp_path / "archive", date(2027, 1, 11)))
        return done

    return execute


SIRENE_FILES = [
    f"sirene/{kind}/stock_date=2027-01-05/part.parquet"
    for kind in ("legal_units", "legal_unit_history")
]


def test_a_new_register_is_downloaded_and_loaded(run):
    *done, missed = run(known={"sirene/legal_units/stock_date=2026-12-01/part.parquet"})

    assert missed == []
    assert set(SIRENE_FILES) <= set(done)
    assert "load RAW.SIRENE_LEGAL_UNITS" in done
    assert "load RAW.SIRENE_LEGAL_UNIT_HISTORY" in done


def test_a_known_register_is_neither_downloaded_nor_loaded(run):
    *done, _ = run(known=set(SIRENE_FILES))

    assert not [name for name in done if "sirene" in name.lower()]
    assert [name for name in done if name.startswith("bodacc")] == [
        f"bodacc/publication_month={month}/notices.parquet"
        for month in ("2026-11", "2026-12", "2027-01")
    ]
    assert "load RAW.BODACC_NOTICES" in done
    assert "load RAW.BDF_PUBLISHED_FAILURES" in done


def out_of_reach(*_):
    raise TimeoutError("the server does not answer")


def test_each_source_is_loaded_before_the_next_download(run):
    *done, _ = run()

    assert done.index("load RAW.BODACC_NOTICES") < done.index("bdf/published_failures/part.parquet")


def test_the_run_goes_on_without_an_optional_source(run, monkeypatch, capsys):
    monkeypatch.setattr(module.published, "ingest_published", out_of_reach)

    *done, missed = run()

    assert missed == ["published"]
    assert "load RAW.INSEE_ACTIVE_LEGAL_UNITS" in done
    assert "::warning title=published not updated::TimeoutError" in capsys.readouterr().out


def test_the_run_stops_without_bodacc(run, monkeypatch):
    monkeypatch.setattr(module.bodacc, "ingest_month", out_of_reach)

    with pytest.raises(TimeoutError):
        run()


class DatabaseError(Exception):
    errno = 100038


@pytest.mark.parametrize(
    ("error", "written"),
    [
        (DatabaseError("Numeric value '732829320' is not recognized"), "DatabaseError 100038"),
        (ValueError("732829320"), "ValueError"),
        (
            module.RejectedLoadError("part.parquet: 3 rows"),
            "RejectedLoadError: part.parquet: 3 rows",
        ),
    ],
)
def test_the_value_that_caused_an_error_is_never_written(error, written):
    assert module.describe(error) == written


def test_a_failed_run_ends_without_the_text_of_the_error(monkeypatch, tmp_path):
    def fail(*_):
        raise DatabaseError("Numeric value '732829320' is not recognized")

    monkeypatch.setattr(command, "update", fail)

    with pytest.raises(SystemExit) as stopped:
        command.main(["--data", str(tmp_path), "update"])

    assert str(stopped.value) == "bodacc not updated: DatabaseError 100038"
    assert stopped.value.__cause__ is None
