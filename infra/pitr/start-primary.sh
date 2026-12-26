#!/usr/bin/env bash
set -euo pipefail
mkdir -p /archive /backups
chown postgres:postgres /archive /backups
chmod 700 /archive /backups
exec docker-entrypoint.sh postgres \
  -c wal_level=replica -c max_wal_senders=5 \
  -c archive_mode=on -c 'archive_command=/bin/bash /lab/archive-wal.sh %p %f' \
  -c archive_timeout=60s
