import time

import pytest


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """Record the waits instead of sleeping."""
    recorded = []
    monkeypatch.setattr(time, "sleep", recorded.append)
    return recorded
