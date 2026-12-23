#!/bin/sh
# Refuse raw data, key files and co-author trailers. Run locally before a push, and in CI.
set -eu
cd "$(git rev-parse --show-toplevel)"
status=0

files=$(git ls-files | grep -iE '\.(parquet|duckdb|zip|jsonl|p8|pem|env)$|(^|/)\.env|^data/' || true)
if [ -n "$files" ]; then
  echo "Forbidden files are tracked:" >&2; echo "$files" >&2; status=1
fi

large=$(git ls-files -z | xargs -0 -I{} find {} -type f -size +1024k 2>/dev/null || true)
if [ -n "$large" ]; then
  echo "Tracked files over 1 MB:" >&2; echo "$large" >&2; status=1
fi

if git log --format='%B' | grep -qiE '^[[:space:]]*co-authored-by:|^[^a-z]*generated (with|by) '; then
  echo "A commit message credits a co-author or a generator" >&2; status=1
fi

[ "$status" -eq 0 ] && echo "Repository checks passed"
exit "$status"
