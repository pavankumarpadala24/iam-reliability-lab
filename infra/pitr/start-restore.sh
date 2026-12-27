#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "${RUN_ID:-}" =~ ^[0-9a-f]{32}$ ]] || { echo "Invalid restore run ID" >&2; exit 2; }
# A generated UTC timestamp, never arbitrary SQL/config text.
[[ "${RECOVERY_TARGET_TIME:-}" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}\+00:00$ ]] || { echo "Invalid UTC recovery timestamp" >&2; exit 2; }
src="/backups/$RUN_ID"
dest="/restored/$RUN_ID"
[[ -f "$src/backup_manifest" && -f "$src/PG_VERSION" && ! -e "$dest" ]] || { echo "Missing base backup or restore destination exists" >&2; exit 1; }
mkdir -p "$dest"
cp -a "$src/." "$dest/"
# Only mutate the new volume; original backup and WAL mounts are read-only.
rm -f "$dest/standby.signal"
cat >> "$dest/postgresql.auto.conf" <<CONF
restore_command = 'cp /archive/%f %p'
recovery_target_time = '$RECOVERY_TARGET_TIME'
recovery_target_inclusive = on
recovery_target_timeline = 'current'
recovery_target_action = 'pause'
CONF
touch "$dest/recovery.signal"
chown -R postgres:postgres "$dest"
chmod 700 "$dest"
exec gosu postgres postgres -D "$dest" -c archive_mode=off -c "listen_addresses=" -c hot_standby=on
