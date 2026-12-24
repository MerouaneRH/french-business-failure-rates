#!/bin/bash
# On a GitHub Actions runner: write the private key held in PRIVATE_KEY to a file that only this
# job can read, once every secret is there. The runner is erased at the end of the job.
set -euo pipefail

user="$1"
folder="$RUNNER_TEMP/keys"
for name in PRIVATE_KEY PASSPHRASE SNOWFLAKE_ACCOUNT; do
  if [ -z "${!name:-}" ]; then
    echo "The secret for $name of $user is missing: run scripts/set_github_secrets.sh on the Mac" >&2
    exit 1
  fi
done
umask 077
mkdir -p "$folder"
printf '%s\n' "$PRIVATE_KEY" > "$folder/$user.p8"
echo "SNOWFLAKE_KEY_FOLDER=$folder" >> "$GITHUB_ENV"
