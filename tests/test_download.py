import hashlib

import httpx
import pytest

from ingestion import download
from ingestion.download import ChecksumError, download_verified

BODY = bytes(range(256)) * 40
SHA1 = hashlib.sha1(BODY).hexdigest()  # noqa: S324
URL = "https://files.example/stock.parquet"


class Stream(httpx.SyncByteStream):
    """Send bytes, then lose the connection when cut is set, as the SIRENE server does."""

    def __init__(self, content, cut):
        self.content, self.cut = content, cut

    def __iter__(self):
        yield self.content
        if self.cut:
            raise httpx.RemoteProtocolError("connection lost")


def server(cuts=0, resumable=True, body=BODY):
    ranges = []

    def handler(request):
        header = request.headers.get("Range")
        ranges.append(header)
        offset = int(header[6:-1]) if header and resumable else 0
        status = 206 if offset else 200
        rest = body[offset:]
        cut = len(ranges) <= cuts
        return httpx.Response(status, stream=Stream(rest[:1000] if cut else rest, cut))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    client.ranges = ranges
    return client


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)


def test_resumes_after_each_cut(tmp_path):
    client, target = server(cuts=3), tmp_path / "stock.parquet"
    assert download_verified(client, URL, target, len(BODY), SHA1)
    assert target.read_bytes() == BODY
    assert client.ranges == [None, "bytes=1000-", "bytes=2000-", "bytes=3000-"]


def test_starts_again_when_the_server_ignores_ranges(tmp_path):
    target = tmp_path / "stock.parquet"
    download_verified(server(cuts=1, resumable=False), URL, target, len(BODY), SHA1)
    assert target.read_bytes() == BODY


def test_corrupt_file_is_refused_and_removed(tmp_path):
    target = tmp_path / "stock.parquet"
    with pytest.raises(ChecksumError):
        download_verified(server(body=b"x" * len(BODY)), URL, target, len(BODY), SHA1)
    assert list(tmp_path.iterdir()) == []


def test_verified_file_is_not_downloaded_again(tmp_path):
    client, target = server(), tmp_path / "stock.parquet"
    assert download_verified(client, URL, target, len(BODY), SHA1)
    assert not download_verified(client, URL, target, len(BODY), SHA1)
    assert len(client.ranges) == 1


@pytest.mark.parametrize(("status", "calls"), [(503, 2), (429, 2), (404, 1)])
def test_only_temporary_refusals_are_retried(tmp_path, status, calls):
    seen = []

    def handler(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(status)
        return httpx.Response(200, stream=Stream(BODY, cut=False))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = tmp_path / "stock.parquet"
    if calls == 1:
        with pytest.raises(httpx.HTTPStatusError):
            download_verified(client, URL, target, len(BODY), SHA1)
    else:
        assert download_verified(client, URL, target, len(BODY), SHA1)
    assert len(seen) == calls


def test_gives_up_after_too_many_cuts(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "ATTEMPTS", 2)
    target = tmp_path / "stock.parquet"
    with pytest.raises(httpx.TransportError):
        download_verified(server(cuts=9), URL, target, len(BODY), SHA1)
    assert not target.exists()
