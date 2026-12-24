import httpx
import pytest

from ingestion.http import get

URL = "https://api.example/"


def client_answering(*answers):
    remaining = list(answers)
    return httpx.Client(transport=httpx.MockTransport(lambda _: remaining.pop(0)))


def test_server_waiting_time_is_respected(waits):
    busy = httpx.Response(429, headers={"Retry-After": "60"})
    assert get(client_answering(busy, httpx.Response(200)), URL).status_code == 200
    assert waits == [60.0]


def test_waits_grow_without_instruction(waits):
    get(client_answering(httpx.Response(503), httpx.Response(503), httpx.Response(200)), URL)
    assert waits == [2.0, 4.0]


def test_a_permanent_refusal_is_not_repeated(waits):
    with pytest.raises(httpx.HTTPStatusError):
        get(client_answering(httpx.Response(404)), URL)
    assert waits == []
