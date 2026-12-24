#!/bin/bash
# Run dbt on Snowflake: scripts/dbt_snowflake.sh build
# The key passphrase comes from the environment (GitHub Actions) or from the macOS keychain.
# It is never displayed.
set -euo pipefail

: "${SNOWFLAKE_ACCOUNT:?set SNOWFLAKE_ACCOUNT}"
user=TRANSFORMER_SVC
folder="${SNOWFLAKE_KEY_FOLDER:-$HOME/.snowflake-keys/business-failures}"
if [ -z "${TRANSFORMER_SVC_KEY_PASSPHRASE:-}" ]; then
  TRANSFORMER_SVC_KEY_PASSPHRASE="$(security find-generic-password -a "$user" -s business-failures-snowflake -w)"
fi
export DBT_ENV_SECRET_SNOWFLAKE_KEY_PASSPHRASE="$TRANSFORMER_SVC_KEY_PASSPHRASE"
export SNOWFLAKE_USER="$user" SNOWFLAKE_PRIVATE_KEY_PATH="$folder/$user.p8"
export SNOWFLAKE_WAREHOUSE=PIPELINE_WH SNOWFLAKE_DATABASE=BUSINESS_FAILURES DBT_TARGET=snowflake

cd "$(dirname "$0")/../dbt"
exec uv run dbt "$@" --profiles-dir . --target-path target/snowflake
