from datetime import date

import pytest

from ingestion import __main__ as command
from ingestion.landing import LandingResult


@pytest.fixture
def requested(monkeypatch):
    calls = []

    def fake_ingest(client, start, end, landing):
        calls.append(start)
        return LandingResult(landing, rows=0, changed=True)

    monkeypatch.setattr(command, "ingest_month", fake_ingest)
    return calls


@pytest.mark.parametrize(("option", "expected"), [([], [10, 11]), (["--only-missing"], [11])])
def test_a_backfill_can_skip_landed_months(tmp_path, requested, option, expected):
    landed = command.landing_file(date(2026, 10, 1), tmp_path / "landing")
    landed.parent.mkdir(parents=True)
    landed.touch()
    period = ["bodacc", "--from", "2026-10", "--to", "2026-11"]
    command.main(["--data", str(tmp_path), *period, *option])
    assert [start.month for start in requested] == expected
