"""Run the dashboard on fictitious companies, without a browser."""

import json
import os
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="needs the dashboard group")

import pandas as pd  # noqa: E402
from build_local_raw import build_raw  # noqa: E402
from sample_landing import (  # noqa: E402
    sample_notices,
    write_notices,
    write_register,
    write_totals,
)
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def waits():
    """Keep the real time.sleep, which conftest replaces: Streamlit waits for the page with it."""


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    folder = tmp_path_factory.mktemp("dashboard")
    landing, database = folder / "landing", folder / "test.duckdb"
    write_notices(sample_notices(), landing)
    write_register(landing)
    write_totals(landing)
    build_raw(database, landing)
    command = ["dbt", "build", "--resource-type", "model", "--resource-type", "seed"]
    command += ["--profiles-dir", ".", "--target-path", str(folder / "target")]
    command += ["--vars", json.dumps({"full_data": False, "smallest_published_count": 2})]
    environment = os.environ | {"DBT_DUCKDB_PATH": str(database), "DBT_TARGET": "ci"}
    subprocess.run(command, cwd=ROOT / "dbt", env=environment, check=True, capture_output=True)
    return database


@pytest.fixture
def app(database, monkeypatch):
    monkeypatch.setenv("DASHBOARD_DUCKDB", str(database))
    monkeypatch.syspath_prepend(str(ROOT / "dashboard"))
    return AppTest.from_file(str(ROOT / "dashboard" / "streamlit_app.py"), default_timeout=60).run()


def text(app) -> str:
    return " ".join(element.value for element in [*app.markdown, *app.caption])


def test_the_first_page_has_every_section(app):
    assert not app.exception
    assert [header.value for header in app.header] == [
        "Quels secteurs sont les plus touchés ?",
        "Où ?",
        "Depuis 2014",
        "Combien échouent après leur création ?",
        "Peut-on s'y fier ?",
    ]
    assert "Taux de défaillance" in text(app)
    assert "France entière" in text(app)


def test_a_provisional_month_is_announced(app):
    assert "Mois provisoire" not in text(app), "the page must open on a complete month"

    month = app.selectbox[0]
    app = month.set_value(month.value + pd.offsets.MonthEnd(1)).run()

    assert not app.exception
    assert "Mois provisoire" in text(app)


@pytest.mark.parametrize(("sector", "department"), [("FZ", "ALL"), ("ALL", "25"), ("I", "974")])
def test_every_kind_of_selection_works(app, sector, department):
    app.selectbox[1].set_value(sector)
    app = app.selectbox[2].set_value(department).run()

    assert not app.exception
    if sector != "ALL" and department != "ALL":
        assert "même secteur, France entière" in text(app) or "taux non affiché" in text(app)


def test_sole_traders_come_with_a_warning(app):
    app = app.radio[0].set_value("Entrepreneurs individuels").run()

    assert not app.exception
    assert "Ne comparez pas" in text(app)


def tiles(app) -> str:
    return next(element.value for element in app.markdown if 'class="tiles"' in element.value)


def test_the_gap_belongs_to_the_selected_month(app):
    assert "décembre 2025" in tiles(app), "the last published month of the sample"

    app = app.selectbox[0].set_value(pd.Timestamp("2016-06-30")).run()

    assert not app.exception
    assert "décembre 2015" in tiles(app), "a later figure would be wrong"
    assert "agriculture comprise" in tiles(app)
    assert "hors agriculture" in tiles(app)
