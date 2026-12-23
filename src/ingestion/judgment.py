"""Read the type of a judgment from its free text, and keep nothing but the type.

Since late 2025 many openings are published under a catch-all label. The text says what was
decided, but it may also name people: it is read in memory and never returned, logged or stored.
"""

import re

CATCH_ALL_NATURES = frozenset(
    {
        "Autre jugement et ordonnance",
        "Autre jugement d'ouverture",
        "Autre jugement prononçant",
    }
)

_LIQUIDATION = r"liquidation(?:\s+judiciaire)?"
_REDRESSEMENT = r"redressement(?:\s+judiciaire)?"
_OPENS = r"(?:ouvr\w*|ouvert\w*|prononc\w*|prononç\w*|mise? en)"
_NEAR = r"[^.;]{0,60}?"
_EXPLICIT_OPENING = re.compile(r"\bouv(?:r|ert)")
_INSOLVENCY_DATE = "cessation des paiements"

# The first rule that matches wins: acts on an existing procedure come before openings.
_RULES = tuple(
    (label, re.compile(pattern))
    for label, pattern in (
        ("closure", r"\bcl[oô]tur"),
        ("plan_resolution", rf"résolution\b{_NEAR}\bplan\b"),
        ("conversion", r"\bconver(?:sion|ti)"),
        ("extension", rf"\bexten(?:sion|d)\w*{_NEAR}(?:{_LIQUIDATION}|{_REDRESSEMENT})"),
        ("plan", r"\b(?:arrêt\w*|modifi\w*|homologu\w*|adopt\w*)\b[^.;]{0,30}\bplan\b"),
        ("opening_sauvegarde", rf"\b{_OPENS}\b{_NEAR}\bsauvegarde\b"),
        ("opening_liquidation", rf"\b{_OPENS}\b{_NEAR}\b{_LIQUIDATION}\b"),
        ("opening_redressement", rf"\b{_OPENS}\b{_NEAR}\b{_REDRESSEMENT}\b"),
    )
)


def classify_judgment(text: str | None) -> str:
    """Return the type of act announced by the first clause of the text.

    "Prononce la liquidation" describes both a new failure and the end of a redressement. New
    failures also give the insolvency date; without it the type stays liquidation_unspecified.
    """
    if not text or not text.strip():
        return "no_text"
    normalized = " ".join(text.lower().split())
    clause = re.split(r"\s-\s", normalized, maxsplit=1)[0][:200]
    label = next((label for label, pattern in _RULES if pattern.search(clause)), "other")
    if (
        label == "opening_liquidation"
        and not _EXPLICIT_OPENING.search(clause)
        and _INSOLVENCY_DATE not in normalized
    ):
        return "liquidation_unspecified"
    return label
