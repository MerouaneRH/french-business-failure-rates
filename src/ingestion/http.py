"""One retry policy for every public API: wait on temporary refusals, fail at once on the others."""

import time

import httpx

ATTEMPTS = 5
LONGEST_WAIT = 120.0


def is_temporary(error: httpx.HTTPError) -> bool:
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code == 429 or error.response.status_code >= 500
    return isinstance(error, httpx.TransportError)


def waiting_time(error: httpx.HTTPError, attempt: int) -> float:
    """Follow Retry-After when the server gives it in seconds, else double the wait each time."""
    if isinstance(error, httpx.HTTPStatusError):
        requested = error.response.headers.get("Retry-After", "")
        if requested.isdigit():
            return min(float(requested), LONGEST_WAIT)
    return min(2.0**attempt, 30.0)


def get(client: httpx.Client, url: str, params: dict | None = None) -> httpx.Response:
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return client.get(url, params=params).raise_for_status()
        except httpx.HTTPError as error:
            if attempt == ATTEMPTS or not is_temporary(error):
                raise
            time.sleep(waiting_time(error, attempt))
    raise AssertionError("unreachable")
