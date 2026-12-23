"""Download large files over an unreliable connection, and prove they are complete."""

import hashlib
import time
from pathlib import Path

import httpx

ATTEMPTS = 12


class ChecksumError(RuntimeError):
    """The downloaded file is not the published one."""


def file_digest(path: Path, algorithm: str) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, algorithm).hexdigest()


def download_verified(
    client: httpx.Client, url: str, target: Path, size: int, checksum: str, algorithm: str = "sha1"
) -> bool:
    """Fetch url into target, resuming after a cut. Return False when it was already there.

    A partial file keeps the .part suffix: target only exists once size and checksum are right.
    """
    if target.exists() and file_digest(target, algorithm) == checksum:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")

    for attempt in range(1, ATTEMPTS + 1):
        offset = part.stat().st_size if part.exists() else 0
        if offset > size:
            part.unlink()
            offset = 0
        if offset == size:
            break
        try:
            _append(client, url, part, offset)
        except (httpx.TransportError, httpx.HTTPStatusError) as error:
            if attempt == ATTEMPTS or not _is_temporary(error):
                raise
            time.sleep(min(2**attempt, 30))

    actual = file_digest(part, algorithm)
    if actual != checksum:
        part.unlink()
        raise ChecksumError(f"{target.name}: {algorithm} {actual}, {checksum} expected")
    part.replace(target)
    return True


def _is_temporary(error: httpx.HTTPError) -> bool:
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code == 429 or error.response.status_code >= 500
    return True


def _append(client: httpx.Client, url: str, part: Path, offset: int) -> None:
    # Raw, unbuffered bytes: whatever arrived before a cut is on disk and will not be sent again.
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with client.stream("GET", url, headers=headers) as response:
        response.raise_for_status()
        resumed = response.status_code == httpx.codes.PARTIAL_CONTENT
        with part.open("ab" if resumed else "wb") as file:
            for chunk in response.iter_raw():
                file.write(chunk)
