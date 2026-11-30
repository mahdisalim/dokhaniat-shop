#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

for app in frontend admin-frontend vendor-panel creator-panel; do
  for asset in tokens.css status.json; do
    target="$app/src/design/$asset"
    if [[ ${1:-} == --check ]]; then
      if [[ ! -f "$target" || $(md5sum < "design/$asset") != "$(md5sum < "$target")" ]]; then
        printf 'Design asset differs: %s\n' "$target" >&2
        exit 1
      fi
    else
      mkdir -p "$(dirname "$target")"
      cp "design/$asset" "$target"
    fi
  done
done
