"""SIREN clean-up: BODACC publishes the same number as '940139660' and '940 139 660'."""

import re

_SEPARATORS = re.compile(r"[\s.\-]+")


def is_valid_siren(value: str) -> bool:
    """Return True for nine ASCII digits that satisfy the Luhn check."""
    if not re.fullmatch(r"[0-9]{9}", value):
        return False
    total = 0
    for position, char in enumerate(reversed(value)):
        digit = int(char)
        if position % 2 == 1:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def normalize_siren(value: str | None) -> str | None:
    """Return the nine-digit SIREN, or None so the caller can reject the notice with a reason."""
    if value is None:
        return None
    compact = _SEPARATORS.sub("", value)
    return compact if is_valid_siren(compact) else None
