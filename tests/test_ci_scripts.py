"""The scripts that move the keys, run with fake keys, a fake keychain and a fake GitHub client."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "scripts"
KEY = "-----BEGIN ENCRYPTED PRIVATE KEY-----\nabc\n-----END ENCRYPTED PRIVATE KEY-----"


def run(script, *arguments, **environment):
    command = [SCRIPTS / script, *arguments]
    return subprocess.run(
        command, env=os.environ | environment, capture_output=True, text=True, check=False
    )


def test_the_key_of_the_runner_is_private_and_announced(tmp_path):
    env_file = tmp_path / "github_env"

    result = run(
        "write_ci_key.sh",
        "LOADER_SVC",
        PRIVATE_KEY=KEY,
        PASSPHRASE="secret words",  # noqa: S106
        SNOWFLAKE_ACCOUNT="my-account",
        RUNNER_TEMP=str(tmp_path),
        GITHUB_ENV=str(env_file),
    )

    key = tmp_path / "keys" / "LOADER_SVC.p8"
    assert result.returncode == 0, result.stderr
    assert key.read_text() == KEY + "\n"
    assert key.stat().st_mode & 0o077 == 0
    assert env_file.read_text() == f"SNOWFLAKE_KEY_FOLDER={key.parent}\n"
    assert "abc" not in result.stdout + result.stderr
    assert "secret words" not in result.stdout + result.stderr


@pytest.mark.parametrize("missing", ["PRIVATE_KEY", "PASSPHRASE", "SNOWFLAKE_ACCOUNT"])
def test_a_missing_secret_is_explained(tmp_path, missing):
    secrets = {"PRIVATE_KEY": KEY, "PASSPHRASE": "p", "SNOWFLAKE_ACCOUNT": "a"} | {missing: ""}

    result = run("write_ci_key.sh", "LOADER_SVC", RUNNER_TEMP=str(tmp_path), **secrets)

    assert result.returncode == 1
    assert f"The secret for {missing} of LOADER_SVC is missing" in result.stderr
    assert not (tmp_path / "keys").exists()


@pytest.fixture
def fake_tools(tmp_path):
    """gh writes what it receives to files; security answers with the name of the user."""
    folder = tmp_path / "bin"
    folder.mkdir()
    gh = f"""#!/bin/bash
echo "$@" >> "{tmp_path}/arguments"
if [ "$2" = set ]; then cat > "{tmp_path}/secret-$3"; fi
"""
    for name, content in {"gh": gh, "security": '#!/bin/bash\necho "passphrase of $3"\n'}.items():
        (folder / name).write_text(content)
        (folder / name).chmod(0o755)
    for user in ("LOADER_SVC", "TRANSFORMER_SVC"):
        (tmp_path / f"{user}.p8").write_text(f"key of {user}\n")
    return tmp_path


def test_secrets_reach_github_without_being_shown(fake_tools):
    result = run(
        "set_github_secrets.sh",
        SNOWFLAKE_ACCOUNT="my-account",
        SNOWFLAKE_KEY_FOLDER=str(fake_tools),
        PATH=f"{fake_tools / 'bin'}:{os.environ['PATH']}",
    )

    assert result.returncode == 0, result.stderr
    secrets = {path.name: path.read_text() for path in fake_tools.glob("secret-*")}
    assert secrets == {
        "secret-SNOWFLAKE_ACCOUNT": "my-account",
        "secret-LOADER_SVC_PRIVATE_KEY": "key of LOADER_SVC\n",
        "secret-LOADER_SVC_KEY_PASSPHRASE": "passphrase of LOADER_SVC",
        "secret-TRANSFORMER_SVC_PRIVATE_KEY": "key of TRANSFORMER_SVC\n",
        "secret-TRANSFORMER_SVC_KEY_PASSPHRASE": "passphrase of TRANSFORMER_SVC",
    }
    shown = result.stdout + result.stderr + (fake_tools / "arguments").read_text()
    assert "passphrase of" not in shown
    assert "key of" not in shown
