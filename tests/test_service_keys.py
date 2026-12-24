"""The key script runs against a fake macOS keychain that writes to a file."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "create_service_keys.sh"
USERS = ["LOADER_SVC", "TRANSFORMER_SVC"]

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="needs openssl")


@pytest.fixture
def run(tmp_path):
    fake = tmp_path / "bin" / "security"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/bash\ncat >> "{tmp_path}/keychain"\n')
    fake.chmod(0o755)
    environment = os.environ | {
        "PATH": f"{fake.parent}:{os.environ['PATH']}",
        "SNOWFLAKE_KEY_FOLDER": str(tmp_path / "keys"),
    }

    def execute():
        return subprocess.run([SCRIPT], env=environment, capture_output=True, text=True)

    return execute


def passphrases(tmp_path):
    lines = (tmp_path / "keychain").read_text().splitlines()
    return {line.split()[3]: line.split()[-1] for line in lines}


def test_keys_are_encrypted_private_and_match_the_registered_public_key(run, tmp_path):
    result = run()

    assert result.returncode == 0, result.stderr
    for user in USERS:
        key = tmp_path / "keys" / f"{user}.p8"
        assert key.read_text().startswith("-----BEGIN ENCRYPTED PRIVATE KEY-----")
        assert key.stat().st_mode & 0o077 == 0
        public = subprocess.run(
            ["openssl", "rsa", "-in", key, "-passin", f"pass:{passphrases(tmp_path)[user]}"]
            + ["-pubout"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        body = "".join(public.splitlines()[1:-1])
        assert f"ALTER USER {user} SET RSA_PUBLIC_KEY = '{body}';" in result.stdout


def test_no_secret_is_displayed(run, tmp_path):
    result = run()

    shown = result.stdout + result.stderr
    assert "PRIVATE KEY" not in shown
    secrets = passphrases(tmp_path)
    assert len(set(secrets.values())) == len(USERS)
    assert not any(secret in shown for secret in secrets.values())


def test_an_existing_key_is_never_replaced(run, tmp_path):
    run()
    before = (tmp_path / "keys" / "LOADER_SVC.p8").read_bytes()

    result = run()

    assert result.returncode == 1
    assert (tmp_path / "keys" / "LOADER_SVC.p8").read_bytes() == before
    assert "ALTER USER" not in result.stdout
