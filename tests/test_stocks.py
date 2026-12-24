import zipfile
from datetime import date

import duckdb
import httpx
import pytest

from ingestion.insee import InconsistentStockError, land_active_stock
from ingestion.sirene import (
    COLUMNS,
    URL_NAMES,
    Resource,
    find_resources,
    ingest_stock,
    land_stock,
)

DAY = date(2026, 12, 1)
PERSONAL = ["nomUniteLegale", "prenom1UniteLegale", "denominationUniteLegale"]


def sirene_file(path, extra=(), without=(), rows=3):
    names = [n for n in [*COLUMNS["legal_units"], *PERSONAL, *extra] if n not in without]
    columns = ", ".join(f"'{name} value' as \"{name}\"" for name in names)
    duckdb.sql(f"copy (select {columns} from range({rows})) to '{path}' (format parquet)")  # noqa: S608
    return path


def columns_and_rows(path):
    relation = duckdb.read_parquet(str(path))
    return relation.columns, relation.fetchall()


def test_personal_columns_never_reach_the_landing_file(tmp_path):
    source = sirene_file(tmp_path / "in.parquet", ["activitePrincipaleNAF25UniteLegale"])
    target, rows = land_stock(source, "legal_units", DAY, tmp_path)
    names, _ = columns_and_rows(target)
    assert rows == 3
    assert names[:9] == list(COLUMNS["legal_units"].values())
    assert not any("nom" in name.replace("nomenclature", "") or "name" in name for name in names)


def test_naf25_column_may_disappear_after_january(tmp_path):
    target, _ = land_stock(sirene_file(tmp_path / "in.parquet"), "legal_units", DAY, tmp_path)
    names, rows = columns_and_rows(target)
    assert rows[0][names.index("activity_code_naf25")] is None


def test_a_removed_column_stops_the_load(tmp_path):
    source = sirene_file(tmp_path / "in.parquet", without=["dateCreationUniteLegale"])
    with pytest.raises(LookupError, match="dateCreationUniteLegale"):
        land_stock(source, "legal_units", DAY, tmp_path)


def test_landing_files_have_large_row_groups(tmp_path):
    """Snowflake reads the whole file again for each row group."""
    source = sirene_file(tmp_path / "in.parquet", rows=300_000)
    target, _ = land_stock(source, "legal_units", DAY, tmp_path)
    with duckdb.connect() as connection:
        groups = connection.execute(
            "select distinct row_group_id from parquet_metadata($path)", {"path": str(target)}
        ).fetchall()
    assert len(groups) == 1


def test_two_stock_dates_are_kept_side_by_side(tmp_path):
    source = sirene_file(tmp_path / "in.parquet")
    for day in (DAY, date(2027, 1, 1), DAY):
        land_stock(source, "legal_units", day, tmp_path)
    assert len(list((tmp_path / "sirene/legal_units").iterdir())) == 2


def test_resources_carry_date_size_and_checksum():
    resources = [
        {
            "url": f"https://static.example/20261201-075253/{name}",
            "filesize": 7,
            "checksum": {"type": "sha1", "value": "abc"},
        }
        for name in URL_NAMES.values()
    ]
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"resources": resources}))
    found = find_resources(httpx.Client(transport=transport))
    assert found["legal_units"].stock_date == DAY
    empty = httpx.MockTransport(lambda _: httpx.Response(200, json={"resources": []}))
    with pytest.raises(LookupError):
        find_resources(httpx.Client(transport=empty))


@pytest.mark.parametrize("broken", [False, True])
def test_published_file_with_names_never_stays_on_disk(tmp_path, monkeypatch, broken):
    calls = []

    def fake_download(client, url, target, size, checksum):
        calls.append(url)
        target.parent.mkdir(parents=True, exist_ok=True)
        sirene_file(target, without=["dateCreationUniteLegale"] if broken else [])

    monkeypatch.setattr("ingestion.sirene.download_verified", fake_download)
    resource = Resource("legal_units", "https://static.example/f", 1, "abc", DAY)
    archive, landing = tmp_path / "archive", tmp_path / "landing"
    if broken:
        with pytest.raises(LookupError):
            ingest_stock(None, resource, archive, landing)
    else:
        assert ingest_stock(None, resource, archive, landing) == 3
        assert ingest_stock(None, resource, archive, landing) is None
        assert len(calls) == 1
    assert not list(archive.rglob("*.parquet"))


def stock_archive(path, total):
    header = (
        "ACTIVITY;FREQ;GEO;GEO_OBJECT;SIDE_MEASURE;CONF_STATUS;OBS_STATUS;TIME_PERIOD;OBS_VALUE"
    )
    lines = [
        header,
        "4711A;A;01;DEP;LEGAL_UNIT;F;A;2024;60",
        "5610A;A;01;DEP;LEGAL_UNIT;F;A;2024;40",
        "5610C;A;01;DEP;LEGAL_UNIT;C;O;2024;",
        f"_T;A;01;DEP;LEGAL_UNIT;F;A;2024;{total}",
        "4711A;A;01;DEP;UNIT_LOC;F;A;2024;999",
        "4711A;A;84;REG;LEGAL_UNIT;F;A;2024;999",
    ]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("stock.csv", "\n".join(lines))
    return path


def test_only_department_legal_units_are_kept(tmp_path):
    target, rows = land_active_stock(stock_archive(tmp_path / "s.zip", 100), tmp_path)
    query = f"select sum(active_legal_units), count(*) - count(active_legal_units) from '{target}'"  # noqa: S608
    assert rows == 3
    assert duckdb.sql(query).fetchall() == [(100, 1)]


@pytest.mark.parametrize("total", [150, 101])
def test_stock_that_does_not_add_up_is_refused(tmp_path, total):
    with pytest.raises(InconsistentStockError):
        land_active_stock(stock_archive(tmp_path / "s.zip", total), tmp_path)
    assert not list(tmp_path.rglob("*.tmp"))
