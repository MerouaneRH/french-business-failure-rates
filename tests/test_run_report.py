import pytest
from run_report import measures_section, number, reason, steps_section


def result(name, status, seconds=1.0, message=None):
    return {
        "unique_id": f"test.business_failures.{name}.abc",
        "status": status,
        "execution_time": seconds,
        "message": message,
    }


def test_failures_are_listed_and_counted():
    lines = steps_section(
        [
            result("good", "pass"),
            result("bad", "fail", message="Got 3 results, configured to fail"),
            result("m", "success", 9.4),
        ]
    )

    text = "\n".join(lines)
    assert "1 pass, 1 fail, 1 success" in text
    assert "| bad | fail | Got 3 results |" in text
    assert "| good |" not in text.split("Slowest")[0]
    assert text.index("| m | 9 |") < text.index("| good | 1 |")


def test_no_failure_table_when_everything_passes():
    assert "Failed or warned" not in "\n".join(steps_section([result("good", "pass")]))


def test_measures_show_the_previous_run():
    assert measures_section([("notices", 3399751.0, None), ("gap", 0.333, -1.0)])[-2:] == [
        "| notices | 3,399,751 |  |",
        "| gap | 0.33 | -1 |",
    ]
    assert number(0.0) == "0"


@pytest.mark.parametrize(
    ("message", "written"),
    [
        ("Got 1 result, configured to fail if != 0", "Got 1 result"),
        ("Database Error 100090 (42P18): Duplicate row detected: [732829320]", "100090 (42P18)"),
        ("Runtime Error: value 732829320 is wrong", "see the log of the run"),
        (None, "see the log of the run"),
    ],
)
def test_the_text_of_an_error_is_never_written(message, written):
    assert reason(message) == written


def test_a_run_that_stopped_early_does_not_show_former_figures_as_its_own():
    text = "\n".join(measures_section([("notices", None, 12.0)]))
    assert "did not reach the quality report" in text
    assert "| notices |  | 12 |" in text
    assert "did not reach" not in "\n".join(measures_section([("notices", 13.0, 12.0)]))
