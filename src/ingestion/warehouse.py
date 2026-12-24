"""Connect to Snowflake as a service user, with a key pair."""

import os
import subprocess
from pathlib import Path

import snowflake.connector

KEYCHAIN_SERVICE = "business-failures-snowflake"
DATABASE = "BUSINESS_FAILURES"


def _passphrase(user: str) -> str:
    """Read the passphrase from the environment (CI) or from the macOS keychain (local)."""
    variable = f"{user}_KEY_PASSPHRASE"
    if variable in os.environ:
        return os.environ[variable]
    command = ["security", "find-generic-password", "-a", user, "-s", KEYCHAIN_SERVICE, "-w"]
    try:
        found = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603
    except (FileNotFoundError, subprocess.CalledProcessError):
        message = f"set {variable}, or run scripts/create_service_keys.sh on a Mac"
        raise RuntimeError(message) from None
    return found.stdout.strip()


def connect(user: str) -> snowflake.connector.SnowflakeConnection:
    folder = os.environ.get("SNOWFLAKE_KEY_FOLDER", "~/.snowflake-keys/business-failures")
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=user,
        private_key_file=str(Path(folder).expanduser() / f"{user}.p8"),
        private_key_file_pwd=_passphrase(user),
        database=DATABASE,
        login_timeout=30,
        # Close the session at once: nothing here runs in the background.
        enable_server_session_keep_alive_auto_detection=False,
    )
