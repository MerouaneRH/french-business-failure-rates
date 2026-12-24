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


def test_grants_must_be_exactly_the_expected_ones():
    required, optional = {("USAGE", "SCHEMA", "RAW")}, {("OWNERSHIP", "TABLE", "RAW")}

    assert check_access.grant_errors(required, required, optional) == ""
    assert check_access.grant_errors(required | optional, required, optional) == ""
    assert "missing" in check_access.grant_errors(set(), required, optional)
    too_wide = required | {("USAGE", "ROLE", "")}
    assert "extra" in check_access.grant_errors(too_wide, required, optional)


def test_each_user_has_its_own_passphrase_in_the_environment(monkeypatch):
    monkeypatch.setenv("LOADER_SVC_KEY_PASSPHRASE", "one")
    monkeypatch.setenv("TRANSFORMER_SVC_KEY_PASSPHRASE", "two")
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: pytest.fail("keychain was read"))

    assert warehouse._passphrase("LOADER_SVC") == "one"
    assert warehouse._passphrase("TRANSFORMER_SVC") == "two"


@pytest.mark.parametrize(
    "error", [FileNotFoundError("security"), subprocess.CalledProcessError(44, "security")]
)
def test_a_missing_passphrase_is_explained(monkeypatch, error):
    def fail(*_, **__):
        raise error

    monkeypatch.delenv("LOADER_SVC_KEY_PASSPHRASE", raising=False)
    monkeypatch.setattr(subprocess, "run", fail)

    with pytest.raises(RuntimeError, match="LOADER_SVC_KEY_PASSPHRASE"):
        warehouse._passphrase("LOADER_SVC")
