#!/bin/bash
# Create one encrypted key pair per Snowflake service user, on this Mac only.
# The passphrase is random, stored in the macOS keychain and never displayed.
# Output: the SQL that registers the public keys. A public key is not a secret.
# An existing key is never replaced: running again only prints the same SQL.
set -euo pipefail
umask 077

folder="${SNOWFLAKE_KEY_FOLDER:-$HOME/.snowflake-keys/business-failures}"
service="business-failures-snowflake"

mkdir -p "$folder"
echo "USE ROLE USERADMIN;"
for user in LOADER_SVC TRANSFORMER_SVC REPORTER_SVC; do
  key="$folder/$user.p8"
  if [ -e "$key" ]; then
    KEY_PASSPHRASE="$(security find-generic-password -a "$user" -s "$service" -w)"
    export KEY_PASSPHRASE
  elif security find-generic-password -a "$user" -s "$service" >/dev/null 2>&1; then
    # Replacing this passphrase would make the existing key unreadable, wherever it is.
    echo "The keychain already has a passphrase for $user, but $key is missing." >&2
    echo "Restore the key, or delete the '$service' entry of $user from the keychain." >&2
    exit 1
  else
    KEY_PASSPHRASE="$(openssl rand -hex 32)"
    export KEY_PASSPHRASE
    # Written under another name first: an interrupted run never leaves half a key.
    openssl genrsa 2048 2>/dev/null |
      openssl pkcs8 -topk8 -v2 aes-256-cbc -inform PEM -out "$key.tmp" -passout env:KEY_PASSPHRASE
    # Sent through standard input, so the passphrase never appears in the process list.
    printf 'add-generic-password -a %s -s %s -w %s\n' "$user" "$service" "$KEY_PASSPHRASE" | security -i
    mv "$key.tmp" "$key"
  fi
  public_key="$(openssl rsa -in "$key" -passin env:KEY_PASSPHRASE -pubout 2>/dev/null | grep -v -- '-----' | tr -d '\n')"
  echo "ALTER USER $user SET RSA_PUBLIC_KEY = '$public_key';"
done
echo "Private keys are in $folder. Keep them there, never share them." >&2
