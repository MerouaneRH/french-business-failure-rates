import subprocess

import check_access
import pytest
from snowflake.connector.errors import ProgrammingError

from ingestion import warehouse


class FailingCursor:
    def __init__(self, message):
        self.message = message

    def execute(self, statement):
        raise ProgrammingError(self.message)


@pytest.mark.parametrize(
    "message",
    [
        "Object 'RAW.X' does not exist or not authorized.",
        "SQL access control error: Insufficient privileges to operate on schema 'RAW'",
        "Requested role 'ACCOUNTADMIN' is not assigned to the executing user.",
    ],
)
def test_a_refusal_is_recognised(message):
    assert check_access.is_allowed(FailingCursor(message), "select 1") is False


def test_another_error_is_not_taken_for_a_refusal():
    with pytest.raises(ProgrammingError):
        check_access.is_allowed(FailingCursor("syntax error line 1"), "selec 1")


def test_passphrase_comes_from_the_environment_first(monkeypatch):
    monkeypatch.setenv("SNOWFLAKE_KEY_PASSPHRASE", "from-ci")
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: pytest.fail("keychain was read"))

    assert warehouse._passphrase("LOADER_SVC") == "from-ci"


def test_a_missing_passphrase_is_explained(monkeypatch):
    monkeypatch.delenv("SNOWFLAKE_KEY_PASSPHRASE", raising=False)
    missing = subprocess.CompletedProcess([], returncode=44, stdout="", stderr="")
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: missing)

    with pytest.raises(RuntimeError, match="create_service_keys.sh"):
        warehouse._passphrase("LOADER_SVC")
