"""Connect to Snowflake as a service user, with a key pair."""

import os
import subprocess
from pathlib import Path

import snowflake.connector

KEYCHAIN_SERVICE = "business-failures-snowflake"
DATABASE = "BUSINESS_FAILURES"


def _passphrase(user: str) -> str:
    """Read the passphrase from the environment (CI) or from the macOS keychain (local)."""
    from_environment = os.environ.get("SNOWFLAKE_KEY_PASSPHRASE")
    if from_environment:
        return from_environment
    command = ["security", "find-generic-password", "-a", user, "-s", KEYCHAIN_SERVICE, "-w"]
    found = subprocess.run(command, capture_output=True, text=True)  # noqa: S603
    if found.returncode != 0:
        raise RuntimeError(f"no key passphrase for {user}: run scripts/create_service_keys.sh")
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
