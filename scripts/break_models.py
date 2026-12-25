"""Break the incremental models on purpose: tests/test_incremental.py must fail each time.

A test that never fails proves nothing. Each fault is written in a copy of the project.

uv run python scripts/break_models.py
"""

import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent
MODELS = "dbt/models/intermediate"
COPIED = ("dbt", "scripts", "src", "tests", "pyproject.toml")
IGNORED = shutil.ignore_patterns("target", "logs", "__pycache__")
# fault: (model, text to replace, replacement)
FAULTS = {
    "a company left without failure is forgotten": (
        "int_failures.sql",
        "where failures.company_key is null",
        "where false",
    ),
    "a notice that left its file is forgotten": (
        "int_bodacc__notices.sql",
        "where source.notice_version_key is null",
        "where false",
    ),
    "a file loaded again is ignored": (
        "int_bodacc__notices.sql",
        "or files.loaded_at > known_files.loaded_at",
        "",
    ),
    "a chain of corrections is not followed": (
        "int_failures.sql",
        "on linked_notices.original_id = changed_chains.original_id",
        "on linked_notices.original_id = changed_chains.original_id and linked_notices.batch_number"
        " = (select max(latest.batch_number) from linked_notices as latest)",
    ),
}


def is_caught(fault: tuple[str, str, str]) -> bool:
    model, text, replacement = fault
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        for name in COPIED:
            if (ROOT / name).is_dir():
                shutil.copytree(ROOT / name, copy / name, ignore=IGNORED)
            else:
                shutil.copy(ROOT / name, copy / name)
        path = copy / MODELS / model
        content = path.read_text(encoding="utf-8")
        if text not in content:
            raise LookupError(f"{model} changed: update the fault {text!r}")
        path.write_text(content.replace(text, replacement), encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-q", "tests/test_incremental.py"]
        result = subprocess.run(command, cwd=copy, capture_output=True, text=True)  # noqa: S603
    # 1 means that a test failed. Any other code is a problem of the check itself.
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stdout[-2000:])
    return result.returncode == 1


def main() -> int:
    with ThreadPoolExecutor(max_workers=2) as pool:
        caught = dict(zip(FAULTS, pool.map(is_caught, FAULTS.values()), strict=True))
    for name, seen in caught.items():
        print(f"{'caught' if seen else 'MISSED'}  {name}")
    return 0 if all(caught.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
