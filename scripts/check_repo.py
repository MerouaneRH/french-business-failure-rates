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
GITHUB_COMMITTER = "GitHub <noreply@github.com>"
FORBIDDEN_FILE = re.compile(
    r"\.(parquet|duckdb|wal|sqlite3?|db|zip|gz|tgz|7z|tar|zst|bz2|xz|ndjson|jsonl?|csv|tsv|xlsx?"
    r"|p8|p12|pfx|pem|key|tmp|part)$"
    r"|(^|/)[^/]*\.env(\.|$)|^data/",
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


def unexpected_people(authors: set[str], committers: set[str]) -> set[str]:
    """Compare "Name <email>" with the versioned list, or accept one person without a list."""
    people = authors | (committers - {GITHUB_COMMITTER})
    if AUTHORS_FILE.exists():
        return people - set(AUTHORS_FILE.read_text(encoding="utf-8").splitlines())
    return people if len(people) > 1 else set()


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


def file_problems(revisions: str) -> list[str]:
    problems = []
    # Every path ever used: a renamed file keeps its content, so contents alone are not enough.
    paths = git("log", "--format=", "--name-only", "--no-renames", "-m", "--stdin", stdin=revisions)
    for path in dict.fromkeys(paths.splitlines()):
        if path and is_forbidden_file(path):
            problems.append(f"forbidden file in history: {path}")
    objects = git("rev-list", "--objects", "--stdin", stdin=revisions)
    details = git("cat-file", "--batch-check=%(objecttype)\t%(objectsize)\t%(rest)", stdin=objects)
    for line in details.splitlines():
        kind, size, path = line.split("\t", 2)
        if kind == "blob" and int(size) > MAX_BLOB_BYTES:
            problems.append(f"file over 1 MB in history: {path} ({size} bytes)")
    return problems


def commit_problems(revisions: str) -> list[str]:
    problems = []
    extra = local_pattern()
    authors, committers = set(), set()
    layout = "--format=%h%x1f%an <%ae>%x1f%cn <%ce>%x1f%B%x1e"
    for record in git("log", layout, "--stdin", stdin=revisions).split("\x1e"):
        if not record.strip("\n"):
            continue
        short_hash, author, committer, message = record.strip("\n").split("\x1f", 3)
        problems += [f"commit {short_hash} {p}" for p in message_problems(message, extra)]
        authors.add(author)
        committers.add(committer)
    if unexpected := unexpected_people(authors, committers):
        problems.append(f"unexpected author or committer: {', '.join(sorted(unexpected))}")
    return problems


def tag_problems(revisions: list[str]) -> list[str]:
    """An annotated tag has its own message and author, which git log does not show."""
    problems = []
    for revision in revisions:
        if git("cat-file", "-t", revision).strip() != "tag":
            continue
        header, _, message = git("cat-file", "tag", revision).partition("\n\n")
        problems += [f"tag {revision[:12]} {p}" for p in message_problems(message, local_pattern())]
        tagger = re.search(r"^tagger (.+>) \d+ [+-]\d{4}$", header, re.MULTILINE)
        if tagger and AUTHORS_FILE.exists() and unexpected_people({tagger[1]}, set()):
            problems.append(f"unexpected tagger: {tagger[1]}")
    return problems


def history_problems(revisions: list[str]) -> list[str]:
    joined = "\n".join(revisions) + "\n"
    return file_problems(joined) + commit_problems(joined) + tag_problems(revisions)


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
