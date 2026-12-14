#!/usr/bin/env bash
# CI-only helper for disposable env files copied from the committed examples.
set -euo pipefail

if [[ "${CI:-}" != "true" ]]; then
  printf '%s\n' 'Refusing to populate credentials outside CI.' >&2
  exit 2
fi

env_file="${1:-.env}"
if [[ ! -f "$env_file" ]]; then
  printf 'Environment file not found: %s\n' "$env_file" >&2
  exit 2
fi

umask 077
tmp_file="$(mktemp "${env_file}.ci.XXXXXX")"
trap 'rm -f "$tmp_file"' EXIT
count=0
while IFS= read -r line || [[ -n "$line" ]]; do
  if [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*_(PASSWORD|TOKEN|SECRET|API_KEY|PEPPER|DATA_KEY))= ]]; then
    name="${BASH_REMATCH[1]}"
    printf '%s=%s\n' "$name" "$(openssl rand -hex 32)" >> "$tmp_file"
    count=$((count + 1))
  else
    printf '%s\n' "$line" >> "$tmp_file"
  fi
done < "$env_file"
if [[ "$count" -eq 0 ]]; then
  printf '%s\n' 'No CI credential variables were found in the copied env file.' >&2
  exit 2
fi
mv "$tmp_file" "$env_file"
trap - EXIT
