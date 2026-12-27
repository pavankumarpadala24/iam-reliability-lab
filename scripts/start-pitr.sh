#!/usr/bin/env bash
# Optional direct startup, equivalent lab to the Ansible role.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
dir=.iam-pitr-private
if [[ ! -d "$dir" ]]; then
  mkdir "$dir"
fi
if [[ ! -e "$dir/db_password" ]]; then
  (set -o noclobber; printf '%s' "$(openssl rand -hex 24)" > "$dir/db_password")
  chmod 444 "$dir/db_password"
fi
[[ -s "$dir/db_password" && ! -L "$dir/db_password" ]] || exit 1
docker compose -f compose.pitr.yml -p iam-pitr-lab up -d --wait
echo "Isolated PITR lab ready. Run python3 scripts/pitr-drill.py."
