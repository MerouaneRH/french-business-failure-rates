import pytest

from ingestion.published import UnexpectedSeriesError, parse_series

MONTHLY = "Nombre - Cumul brut glissant sur 12 mois - x"


def series(
    area, sector="ENS", title=MONTHLY, freq="M", stopped="FALSE", values=(("2024-02", "7"),)
):
    observations = "".join(f'<Obs TIME_PERIOD="{p}" OBS_VALUE="{v}"/>' for p, v in values)
    return (
        f'<Series REF_AREA="{area}" ACTIVITE_CREAT_ENT="{sector}" TITLE_FR="{title}" '
        f'FREQ="{freq}" SERIE_ARRETEE="{stopped}">{observations}</Series>'
    )


def document(*extra):
    departments = [series(f"Dother{number}") for number in range(112)]
    return f"<Data>{''.join([*departments, *extra])}</Data>".encode()


def found(*extra):
    return {
        row["id"]: row
        for row in parse_series(document(*extra))
        if not row["id"].startswith("other")
    }


def test_france_and_departments_are_read():
    rows = found(series("FE", "PQS"), series("D2A"))
    assert rows["ALL:PS:2024-02"]["period_end"] == "2024-02-29"
    assert rows["2A:ALL:2024-02"]["failures_12m"] == 7
    assert rows["2A:ALL:2024-02"]["department_code"] == "2A"


@pytest.mark.parametrize(
    "other",
    [
        series("R11"),
        series("DOM"),
        series("FE", freq="T"),
        series("FE", stopped="TRUE"),
        series("FE", title="Nombre - Données CVS-CJO - France"),
        series("FE", sector="NEW"),
        series("FE", values=(("2008-12", "7"), ("2024-02", "NaN"))),
    ],
)
def test_other_series_are_left_out(other):
    assert found(other) == {}


def test_a_truncated_file_is_refused():
    with pytest.raises(UnexpectedSeriesError, match="1 series found"):
        parse_series(f"<Data>{series('FE')}</Data>".encode())
