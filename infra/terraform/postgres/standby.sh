#!/bin/sh
set -eu
: "${PGDATA:=/var/lib/postgresql/data}"
umask 077
mkdir -p "$PGDATA"
chown postgres:postgres "$PGDATA"
chmod 700 "$PGDATA"
passfile=/tmp/iam-repl.pgpass
printf 'primary:5432:*:iam_replica:%s\n' "$(cat /run/secrets/replication_password)" > "$passfile"
chown postgres:postgres "$passfile"
chmod 600 "$passfile"
for attempt in $(seq 1 90); do
  if pg_isready -h primary -U iamlab -d iam -t 2 >/dev/null; then break; fi
  sleep 1
done
pg_isready -h primary -U iamlab -d iam -t 2 >/dev/null
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  if [ -n "$(ls -A "$PGDATA")" ]; then
    echo "Unknown standby data exists; refusing to overwrite." >&2; exit 1
  fi
  su-exec postgres pg_basebackup --pgdata="$PGDATA" --write-recovery-conf \
    --checkpoint=fast --wal-method=stream --slot=iam_standby \
    --dbname="host=primary port=5432 user=iam_replica application_name=iam_standby passfile=$passfile"
fi
test -f "$PGDATA/standby.signal"
exec docker-entrypoint.sh postgres -c hot_standby=on -c wal_receiver_status_interval=1s
