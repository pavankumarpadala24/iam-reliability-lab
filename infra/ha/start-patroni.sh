#!/usr/bin/env bash
set -euo pipefail
umask 077
export PATRONI_SUPERUSER_USERNAME=postgres
export PATRONI_SUPERUSER_PASSWORD="$(cat /run/secrets/db_password)"
export PATRONI_REPLICATION_USERNAME=replicator
export PATRONI_REPLICATION_PASSWORD="$(cat /run/secrets/replication_password)"
mkdir -p /var/lib/postgresql/data/pgdata
chown postgres:postgres /var/lib/postgresql/data /var/lib/postgresql/data/pgdata
chmod 700 /var/lib/postgresql/data/pgdata
exec gosu postgres /opt/patroni/bin/patroni /etc/patroni.yml
