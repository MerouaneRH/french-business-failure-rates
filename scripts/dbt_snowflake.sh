#!/bin/bash
# Run dbt on Snowflake from a Mac: scripts/dbt_snowflake.sh build
# The key passphrase goes from the keychain to dbt without being displayed.
set -euo pipefail

: "${SNOWFLAKE_ACCOUNT:?set SNOWFLAKE_ACCOUNT}"
folder="${SNOWFLAKE_KEY_FOLDER:-$HOME/.snowflake-keys/business-failures}"
DBT_ENV_SECRET_SNOWFLAKE_KEY_PASSPHRASE="$(security find-generic-password -a TRANSFORMER_SVC -s business-failures-snowflake -w)"
export DBT_ENV_SECRET_SNOWFLAKE_KEY_PASSPHRASE
export SNOWFLAKE_USER=TRANSFORMER_SVC SNOWFLAKE_PRIVATE_KEY_PATH="$folder/TRANSFORMER_SVC.p8"
export SNOWFLAKE_WAREHOUSE=PIPELINE_WH SNOWFLAKE_DATABASE=BUSINESS_FAILURES DBT_TARGET=snowflake

cd "$(dirname "$0")/../dbt"
exec uv run dbt "$@" --profiles-dir . --target-path target/snowflake
