#!/bin/bash
# Copy the Snowflake account name, the two service keys and their passphrases to the secrets of the
# GitHub repository. Run by the owner, on the Mac that holds the keys:
#   SNOWFLAKE_ACCOUNT=<account> scripts/set_github_secrets.sh
# Every value goes through standard input: none is displayed, and none reaches the process list.
set -euo pipefail

: "${SNOWFLAKE_ACCOUNT:?set SNOWFLAKE_ACCOUNT}"
folder="${SNOWFLAKE_KEY_FOLDER:-$HOME/.snowflake-keys/business-failures}"
cd "$(dirname "$0")/.."

printf '%s' "$SNOWFLAKE_ACCOUNT" | gh secret set SNOWFLAKE_ACCOUNT
for user in LOADER_SVC TRANSFORMER_SVC; do
  gh secret set "${user}_PRIVATE_KEY" < "$folder/$user.p8"
  passphrase="$(security find-generic-password -a "$user" -s business-failures-snowflake -w)"
  printf '%s' "$passphrase" | gh secret set "${user}_KEY_PASSPHRASE"
done
gh secret list
