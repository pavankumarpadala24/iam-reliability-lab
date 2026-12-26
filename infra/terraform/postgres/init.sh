#!/bin/sh
set -eu
replica=$(cat /run/secrets/replication_password)
monitor=$(cat /run/secrets/monitor_password)
psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  --set=repl_password="$replica" --set=monitor_password="$monitor" <<'SQL'
CREATE ROLE iam_replica WITH REPLICATION LOGIN PASSWORD :'repl_password';
CREATE ROLE iam_monitor WITH LOGIN PASSWORD :'monitor_password';
GRANT pg_monitor TO iam_monitor;
GRANT EXECUTE ON FUNCTION pg_is_wal_replay_paused() TO iam_monitor;
SELECT pg_create_physical_replication_slot('iam_standby');
CREATE TABLE iam_revocation_events(
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  subject_id text NOT NULL,
  reason text NOT NULL,
  occurred timestamptz NOT NULL DEFAULT now()
);
SQL
printf '\nhost replication iam_replica all scram-sha-256\n' >> "$PGDATA/pg_hba.conf"
