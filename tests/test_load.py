"""The loader runs against a fake cursor that records the statements."""

import duckdb
import pytest

from ingestion import load
from ingestion.load import RejectedLoadError, Source, load_source

SOURCE = Source("demo", "RAW.DEMO", "demo", {"id": "varchar"})


class FakeSnowflake:
    """Answers the two queries of the loader and records every statement."""

    def __init__(self, known=None, loaded=None):
        self.known, self.loaded = known or {}, loaded or {}
        self.statements, self.answer = [], []

    def cursor(self):
        return self

    def execute(self, statement, values=None):
        self.statements.append(statement)
        if statement.startswith("select source_file"):
            self.answer = list(self.known.items())
        elif statement.startswith("select _source_file"):
            self.answer = list(self.loaded.items())

    def fetchall(self):
        return self.answer

    def verbs(self):
        return [statement.split()[0] for statement in self.statements]


@pytest.fixture
def landing(tmp_path):
    for name, rows in {"a": 2, "b": 3}.items():
        path = tmp_path / "demo" / f"month={name}" / "part.parquet"
        path.parent.mkdir(parents=True)
        duckdb.connect().execute(
            f"copy (select i::varchar as id from range({rows}) t(i)) to '{path}' (format parquet)"  # noqa: S608
        )
    return tmp_path


def digests(landing):
    return {file.name: file.digest for file in load.landing_files(SOURCE, landing)}


def test_only_changed_files_are_loaded(landing):
    known = digests(landing) | {"demo/month=b/part.parquet": "former digest"}
    snowflake = FakeSnowflake(known, loaded={"demo/month=b/part.parquet": 3})

    result = load_source(snowflake, SOURCE, landing)

    assert (result.files, result.rows) == (1, 3)
    puts = [statement for statement in snowflake.statements if statement.startswith("put")]
    assert len(puts) == 1
    assert "month=b" in puts[0]


def test_nothing_is_sent_when_every_file_is_known(landing):
    snowflake = FakeSnowflake(digests(landing))

    assert load_source(snowflake, SOURCE, landing).files == 0
    assert not {"put", "begin", "delete", "copy"} & set(snowflake.verbs())


def test_former_rows_are_deleted_in_the_transaction_of_the_copy(landing):
    snowflake = FakeSnowflake(
        loaded={"demo/month=a/part.parquet": 2, "demo/month=b/part.parquet": 3}
    )

    load_source(snowflake, SOURCE, landing)

    after_upload = snowflake.verbs()[snowflake.verbs().index("begin") :]
    assert after_upload == ["begin", "delete", "copy", "select", "delete", "insert", "commit"]


def test_a_missing_row_cancels_the_whole_load(landing):
    snowflake = FakeSnowflake(
        loaded={"demo/month=a/part.parquet": 2, "demo/month=b/part.parquet": 2}
    )

    with pytest.raises(RejectedLoadError, match="2 rows loaded, 3 expected"):
        load_source(snowflake, SOURCE, landing)

    assert snowflake.verbs()[-1] == "rollback"
    assert "commit" not in snowflake.verbs()
    assert "insert" not in snowflake.verbs()


def test_a_file_with_another_column_is_refused_before_any_statement(landing):
    path = landing / "demo" / "month=a" / "part.parquet"
    duckdb.connect().execute(f"copy (select 'x' as id, 'y' as name) to '{path}' (format parquet)")
    snowflake = FakeSnowflake()

    with pytest.raises(RejectedLoadError, match="name"):
        load_source(snowflake, SOURCE, landing)

    assert snowflake.statements == []


def test_a_source_without_files_is_an_error(tmp_path):
    with pytest.raises(RejectedLoadError, match="no landing file"):
        load_source(FakeSnowflake(), SOURCE, tmp_path)
