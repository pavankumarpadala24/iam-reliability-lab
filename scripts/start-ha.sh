#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
dir=.iam-ha-private
if [[ ! -d "$dir" ]]; then
  tmp=$(mktemp -d .iam-ha-private.tmp.XXXXXXXX)
  trap 'rm -rf "$tmp"' EXIT
  for name in db_password replication_password; do
    printf '%s' "$(openssl rand -hex 24)" > "$tmp/$name"
    chmod 444 "$tmp/$name"
  done
  mv "$tmp" "$dir"
fi
for name in db_password replication_password; do
  [[ -s "$dir/$name" ]] || { echo "Incomplete private HA directory. Stop and inspect; never rotate credentials against existing volumes." >&2; exit 1; }
done
lab=(docker compose -f compose.ha.yml -p iam-ha-lab)
# Build the shared image once, not three competing tags.
"${lab[@]}" build pg1
"${lab[@]}" up -d --no-build
echo "Isolated IAM HA lab: PostgreSQL writer via 127.0.0.1:5545. Run the recovery drill after startup."
