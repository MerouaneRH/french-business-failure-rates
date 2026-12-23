"""Refuse raw data, key files, large blobs, extra authors and credit trailers.

Every commit reachable from the given revisions is checked, not only the current files:
a file that was added and then deleted stays downloadable once the repository is public.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

MAX_BLOB_BYTES = 1024 * 1024
SEED_FOLDER = "dbt/seeds/"
AUTHORS_FILE = Path("scripts/authors.txt")
FORBIDDEN_FILE = re.compile(
    r"\.(parquet|duckdb|wal|zip|gz|7z|tar|jsonl?|csv|tsv|xlsx?|p8|p12|pfx|pem|key)$"
    r"|(^|/)\.env(\.|$)|^data/",
    re.IGNORECASE,
)
CREDIT_LINE = re.compile(r"^\s*[\w-]+-by\s*:|^\W*generated (with|by)\b", re.IGNORECASE)
SUBJECT = re.compile(
    r"^(feat|fix|docs|test|refactor|perf|build|ci|chore|revert)(\([a-z0-9_-]+\))?!?: .+"
    r"|^Merge |^Revert \""
)


def git(*args: str, stdin: str | None = None) -> str:
    command = ["git", "-c", "core.quotePath=false", *args]
    result = subprocess.run(command, input=stdin, capture_output=True, text=True, check=True)  # noqa: S603
    return result.stdout


def local_pattern() -> re.Pattern[str] | None:
    """Extra words refused on this machine only (git config guard.forbidden)."""
    command = ["git", "config", "--get", "guard.forbidden"]
    value = subprocess.run(command, capture_output=True, text=True).stdout.strip()  # noqa: S603
    return re.compile(value, re.IGNORECASE) if value else None


def unexpected_authors(authors: set[str]) -> set[str]:
    """Compare with the versioned list, or accept a single author when there is no list."""
    if AUTHORS_FILE.exists():
        return authors - set(AUTHORS_FILE.read_text(encoding="utf-8").splitlines())
    return authors if len(authors) > 1 else set()


def is_forbidden_file(path: str) -> bool:
    if path.startswith(SEED_FOLDER) and path.endswith(".csv"):
        return False
    return FORBIDDEN_FILE.search(path) is not None


def message_problems(message: str, extra: re.Pattern[str] | None = None) -> list[str]:
    problems = []
    for line in message.splitlines():
        if CREDIT_LINE.search(line) or (extra and extra.search(line)):
            problems.append(f"credits a co-author or a tool: {line.strip()[:80]}")
    return problems


def history_problems(revisions: list[str]) -> list[str]:
    problems = []
    objects = git("rev-list", "--objects", "--stdin", stdin="\n".join(revisions) + "\n")
    details = git("cat-file", "--batch-check=%(objecttype)\t%(objectsize)\t%(rest)", stdin=objects)
    for line in details.splitlines():
        kind, size, path = line.split("\t", 2)
        if kind != "blob":
            continue
        if is_forbidden_file(path):
            problems.append(f"forbidden file in history: {path}")
        if int(size) > MAX_BLOB_BYTES:
            problems.append(f"file over 1 MB in history: {path} ({size} bytes)")

    extra = local_pattern()
    authors = set()
    log = git("log", "--format=%h%x1f%P%x1f%an%x1f%B%x1e", "--stdin", stdin="\n".join(revisions))
    for record in filter(None, (part.strip("\n") for part in log.split("\x1e"))):
        short_hash, parents, author, message = record.split("\x1f", 3)
        problems += [f"commit {short_hash} {p}" for p in message_problems(message, extra)]
        if len(parents.split()) < 2:
            authors.add(author)
    if unexpected := unexpected_authors(authors):
        problems.append(f"unexpected author: {', '.join(sorted(unexpected))}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revisions", nargs="*", default=["HEAD"])
    parser.add_argument("--message", type=Path, help="check one commit message file")
    args = parser.parse_args()

    if args.message:
        text = args.message.read_text(encoding="utf-8")
        text = "\n".join(line for line in text.splitlines() if not line.startswith("#")).strip()
        problems = message_problems(text, local_pattern())
        if not SUBJECT.match(text):
            problems.append(
                "subject is not a Conventional Commit, e.g. feat(ingestion): add client"
            )
    else:
        problems = history_problems(args.revisions)

    for problem in dict.fromkeys(problems):
        print(f"check_repo: {problem}", file=sys.stderr)
    if not problems:
        print("Repository checks passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
