"""The loader runs against a small imitation of Snowflake.

The imitation executes what the statements say, so a wrong DELETE, a COPY without its file list or a
wrong digest changes the final rows and breaks a test.
"""

import re
import tempfile
from pathlib import Path

import duckdb
import pytest

from ingestion import load
from ingestion.load import RejectedLoadError, Source, load_source

SOURCE = Source("demo", "RAW.DEMO", "demo", {"id": "varchar", "total": "integer"})
A, B = "demo/month=1/part.parquet", "demo/month=2/part.parquet"
COPY_OPTIONS = (
    "use_logical_type = true",
    "match_by_column_name = case_insensitive",
    "_source_file = metadata$filename",
    "_loaded_at = metadata$start_scan_time",
    "force = true",
    "on_error = abort_statement",
)


class FakeSnowflake:
    def __init__(self):
        self.stage: dict[str, bytes] = {}
        self.rows: list[tuple] = []  # (id, total, source file)
        self.known: dict[str, tuple] = {}  # source file: (digest, row count)
        self.log: list[tuple] = []
        self.columns = [("ID", "VARCHAR(16777216)"), ("TOTAL", "NUMBER(38,0)")]
        self.columns += [("_SOURCE_FILE", "VARCHAR(16777216)"), ("_LOADED_AT", "TIMESTAMP_LTZ(9)")]
        self.saved, self.answer, self.verbs = None, [], []
        self.lost_rows = 0

    def cursor(self):
        return self

    def fetchall(self):
        return self.answer

    def execute(self, statement, values=()):
        self.verbs.append(statement.split()[0])
        if statement == "begin":
            self.saved = (list(self.rows), dict(self.known), list(self.log))
        elif statement == "rollback":
            self.rows, self.known, self.log = self.saved
        elif statement.startswith("describe table"):
            self.answer = self.columns
        elif statement.startswith("select count(*) from RAW.DEMO"):
            self.answer = [(len(self.rows),)]
        elif statement.startswith("select coalesce(sum(row_count), 0)"):
            assert "startswith(source_file, %s)" in statement
            chosen = [rows for name, (_, rows) in self.known.items() if name.startswith(values[0])]
            self.answer = [(sum(chosen),)]
        elif statement.startswith("select source_file, sha256, row_count"):
            self.answer = [(name, *known) for name, known in self.known.items()]
        elif statement.startswith("put"):
            self._put(statement)
        elif statement.startswith("delete from RAW.DEMO where _source_file in"):
            self.rows = [row for row in self.rows if row[2] not in values]
        elif statement.startswith("copy into RAW.DEMO"):
            self._copy(statement, values)
        elif statement.startswith("select _source_file, count(*)"):
            names = [row[2] for row in self.rows]
            self.answer = [(name, names.count(name)) for name in set(names) & set(values)]
        elif statement.startswith("delete from RAW.LOADED_FILES where source_file in"):
            self.known = {k: v for k, v in self.known.items() if k not in values}
        elif statement.startswith("insert into RAW.LOADED_FILES"):
            for name, digest, rows in zip(values[::3], values[1::3], values[2::3], strict=True):
                assert name not in self.known
                self.known[name] = (digest, rows)
        elif statement.startswith("insert into RAW.LOAD_LOG"):
            self.log.append(tuple(values))
        else:
            assert statement.startswith(
                (
                    "create table if not exists",
                    "insert into RAW.LOAD_LOCK",
                    "update RAW.LOAD_LOCK",
                    "commit",
                )
            )

    def _put(self, statement):
        path, folder, options = re.fullmatch(
            r"put 'file://(.+?)' '@(.+?)' (.+)", statement
        ).groups()
        assert options == "auto_compress = false overwrite = true"
        name = f"{folder.removeprefix('RAW.LANDING/')}/{Path(path).name}"
        self.stage[name] = Path(path).read_bytes()

    def _copy(self, statement, values):
        assert all(option in statement for option in COPY_OPTIONS)
        chosen = values if "files = (" in statement else list(self.stage)
        copied = []
        for name in chosen:
            assert name in self.stage
            copied += [(*row, name) for row in rows_in(self.stage[name])]
        self.rows += copied[: len(copied) - self.lost_rows]


def rows_in(content: bytes) -> list[tuple]:
    with tempfile.NamedTemporaryFile(suffix=".parquet") as file, duckdb.connect() as connection:
        file.write(content)
        file.flush()
        query = "select id, total from read_parquet($path)"
        return connection.execute(query, {"path": file.name}).fetchall()


def write_file(
    landing: Path, name: str, rows: int, columns="i::varchar as id, i::integer as total"
):
    path = landing / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(
            f"copy (select {columns} from range({rows}) t(i)) to '{path}' (format parquet)"  # noqa: S608
        )


def rows_by_file(snowflake):
    names = [row[2] for row in snowflake.rows]
    return {name: names.count(name) for name in set(names)}


@pytest.fixture
def landing(tmp_path):
    write_file(tmp_path, A, 2)
    write_file(tmp_path, B, 3)
    return tmp_path


@pytest.fixture
def loaded(landing):
    """Snowflake after a first load, with a staged file that belongs to another source."""
    snowflake = FakeSnowflake()
    snowflake.stage["other/part.parquet"] = (landing / A).read_bytes()
    assert load_source(snowflake, SOURCE, landing) == load.LoadResult("RAW.DEMO", 2, 5)
    snowflake.verbs.clear()
    return snowflake


def test_first_load_copies_every_file_once(loaded):
    assert rows_by_file(loaded) == {A: 2, B: 3}
    assert {name: rows for name, (_, rows) in loaded.known.items()} == {A: 2, B: 3}
    assert loaded.log == [("RAW.DEMO", 2, 2, 5)]


def test_a_second_load_changes_nothing_but_leaves_a_trace(loaded, landing):
    before = list(loaded.rows)

    assert load_source(loaded, SOURCE, landing).files == 0

    assert loaded.rows == before
    assert not {"put", "delete", "copy"} & set(loaded.verbs)
    assert loaded.log[-1] == ("RAW.DEMO", 2, 0, 0)


@pytest.mark.parametrize("rows", [1, 7])
def test_only_the_changed_file_is_replaced(loaded, landing, rows):
    write_file(landing, B, rows)

    assert load_source(loaded, SOURCE, landing) == load.LoadResult("RAW.DEMO", 1, rows)

    assert rows_by_file(loaded) == {A: 2, B: rows}
    assert loaded.verbs.count("put") == 1
    assert load_source(loaded, SOURCE, landing).files == 0


@pytest.mark.parametrize(("rows", "accepted"), [(3000, True), (2900, True), (2700, False)])
def test_a_file_that_lost_many_rows_is_refused(landing, rows, accepted):
    snowflake = FakeSnowflake()
    write_file(landing, B, 3000)
    load_source(snowflake, SOURCE, landing)
    write_file(landing, B, rows, "'new' as id, i::integer as total")

    if accepted:
        assert load_source(snowflake, SOURCE, landing).rows == rows
    else:
        with pytest.raises(RejectedLoadError, match="2700 rows instead of 3000"):
            load_source(snowflake, SOURCE, landing)
        assert rows_by_file(snowflake)[B] == 3000


def test_new_content_with_the_same_row_count_is_replaced(loaded, landing):
    write_file(landing, B, 3, "'new' as id, i::integer as total")

    load_source(loaded, SOURCE, landing)

    assert {row[0] for row in loaded.rows if row[2] == B} == {"new"}


@pytest.mark.parametrize("lost_rows", [1, -1])
def test_a_wrong_row_count_cancels_the_whole_load(loaded, landing, lost_rows):
    before = (list(loaded.rows), dict(loaded.known), list(loaded.log))
    write_file(landing, B, 4)
    loaded.lost_rows = lost_rows
    if lost_rows < 0:
        loaded._copy = lambda _, values: loaded.rows.extend([("x", 0, values[0])] * 5)

    with pytest.raises(RejectedLoadError, match="4 expected"):
        load_source(loaded, SOURCE, landing)

    assert (loaded.rows, loaded.known, loaded.log) == before
    assert loaded.verbs[-1] == "rollback"


def test_known_files_are_read_after_the_lock_is_taken(landing):
    snowflake = FakeSnowflake()

    load_source(snowflake, SOURCE, landing)

    start = snowflake.verbs.index("begin")
    assert snowflake.verbs[start : start + 3] == ["begin", "update", "select"]
    assert snowflake.verbs[-1] == "commit"


@pytest.mark.parametrize(
    "columns",
    [
        [("ID", "VARCHAR(16777216)")],
        [("ID", "NUMBER(38,0)"), ("TOTAL", "NUMBER(38,0)")],
        [("ID", "VARCHAR(16777216)"), ("TOTAL", "NUMBER(38,0)"), ("FORMER", "DATE")],
    ],
    ids=["missing column", "other type", "extra column"],
)
def test_a_table_with_other_columns_is_refused_before_the_load(landing, columns):
    snowflake = FakeSnowflake()
    snowflake.columns = columns + snowflake.columns[-2:]

    with pytest.raises(RejectedLoadError, match="must be migrated"):
        load_source(snowflake, SOURCE, landing)

    assert "put" not in snowflake.verbs


def test_a_file_with_another_column_is_refused_before_any_statement(landing):
    write_file(landing, A, 1, "'x' as id, 1 as total, 'y' as name")
    snowflake = FakeSnowflake()

    with pytest.raises(RejectedLoadError, match="name"):
        load_source(snowflake, SOURCE, landing)

    assert snowflake.verbs == []


def test_a_table_emptied_by_hand_is_not_reported_as_unchanged(loaded, landing):
    loaded.rows.clear()

    with pytest.raises(RejectedLoadError, match="holds 0 rows but LOADED_FILES records 5"):
        load_source(loaded, SOURCE, landing)


@pytest.mark.parametrize("name", ["month=1/part 2.parquet", "it's=1/part.parquet"])
def test_an_unexpected_file_name_is_refused(landing, name):
    unexpected = landing / "demo" / name
    unexpected.parent.mkdir(exist_ok=True)
    unexpected.write_bytes((landing / A).read_bytes())

    with pytest.raises(RejectedLoadError, match="unexpected landing file"):
        load_source(FakeSnowflake(), SOURCE, landing)


def test_a_source_without_files_is_an_error(tmp_path):
    with pytest.raises(RejectedLoadError, match="no landing file"):
        load_source(FakeSnowflake(), SOURCE, tmp_path)
