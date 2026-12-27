#!/usr/bin/env bash
# Only local Docker resources are provisioned by this configuration.
set -euo pipefail
cd "$(dirname "$0")/../infra/terraform"
umask 077
if [[ -d .private ]]; then
  for name in db_password replication_password monitor_password; do
    [[ -s ".private/$name" ]] || { echo "Incomplete private directory; inspect it before regenerating." >&2; exit 1; }
  done
  echo "Keeping existing private credentials."
  exit 0
fi
tmp=$(mktemp -d .private.tmp.XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
for name in db_password replication_password monitor_password; do
  printf '%s' "$(openssl rand -hex 24)" > "$tmp/$name"
  chmod 444 "$tmp/$name"
done
mv "$tmp" .private
trap - EXIT
echo "Created private file-backed IAM infrastructure credentials (not stored in Terraform variables)."
