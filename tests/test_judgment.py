import pytest

from ingestion.judgment import classify_judgment

DATE = "date de cessation des paiements : 3 mars 2026"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"Ouvre les opérations de la liquidation judiciaire - {DATE}", "opening_liquidation"),
        (f"Ouvre la procédure de redressement - {DATE}", "opening_redressement"),
        ("Ouverture d'une procédure de sauvegarde", "opening_sauvegarde"),
        (f"Jugement prononçant la liquidation judiciaire, {DATE}", "opening_liquidation"),
        ("Jugement prononçant la liquidation judiciaire", "liquidation_unspecified"),
        (
            f"Prononce la liquidation judiciaire sur conversion du redressement - {DATE}",
            "conversion",
        ),
        (
            "Ouvre la liquidation judiciaire après résolution du plan de redressement",
            "plan_resolution",
        ),
        ("Clôture pour insuffisance d'actif - ouvre des voies de recours", "closure"),
        ("Arrête un plan de redressement", "plan"),
        ("Extension de la liquidation judiciaire à une autre société", "extension"),
        ("Ordonnance juge commissaire: acceptation - liquidation judiciaire ouverte", "other"),
        ("Autre décision - ouvre la liquidation judiciaire d'une filiale", "other"),
        ("", "no_text"),
        (None, "no_text"),
    ],
)
def test_type_comes_from_the_first_clause(text, expected):
    assert classify_judgment(text) == expected


def test_case_and_spacing_do_not_matter():
    text = "OUVRE  LA\u00a0PROCÉDURE\nDE REDRESSEMENT"
    assert classify_judgment(text) == "opening_redressement"
