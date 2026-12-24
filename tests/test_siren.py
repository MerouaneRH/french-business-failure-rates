import pytest

from ingestion.siren import is_valid_siren, normalize_siren


@pytest.mark.parametrize(
    "raw",
    ["732829320", "732 829 320", "732\u00a0829\u00a0320", " 732.829.320 ", "732-829-320"],
)
def test_equivalent_formats_give_one_siren(raw):
    assert normalize_siren(raw) == "732829320"


@pytest.mark.parametrize(
    "raw", [None, "", "732829321", "73282932", "7328293200", "RCS non inscrit", "000000000"]
)
def test_unusable_values_are_rejected(raw):
    assert normalize_siren(raw) is None


def test_non_ascii_digits_are_rejected():
    assert not is_valid_siren("٧٣٢٨٢٩٣٢٠")
