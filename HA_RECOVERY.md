# Optional PostgreSQL high-availability and recovery lab

This isolated Docker Compose project, `iam-ha-lab`, never connects to the
existing IAM database or Terraform replication lab. All data are synthetic.
It demonstrates **automatic single-container failover** and **logical backup
restoration** with real PostgreSQL, Patroni, etcd and HAProxy.

```mermaid
flowchart LR
  C[Client] --> H[HAProxy writer endpoint]
  H --> P[(Elected Patroni primary)]
  P -->|Synchronous WAL| S[(Synchronous standby)]
  P -->|Streaming WAL| T[(Second standby)]
  E[3-member etcd quorum] --- P
  E --- S
  E --- T
  H --> D[pg_dump]
  D --> B[Private backup file]
  B --> R[(Independent restore instance)]
```

## Run locally

Docker Desktop/Engine, Bash, OpenSSL and Python 3.9+ are required. The lab
uses a separate network, three etcd volumes, three PostgreSQL volumes, a
dedicated restore volume and a dedicated writer port (127.0.0.1:5545).
It has no cloud account, OCI resource or external database requirement.
Stop unneeded local labs without deleting their data if memory is limited.

```bash
bash scripts/start-ha.sh
python3 scripts/ha-recovery-drill.py
```

The script waits for a genuine leader, two streaming replicas and one
synchronous standby. Patroni uses an etcd3 leader lease, synchronous mode
with one required synchronous standby, strict mode (writes block without
a synchronous peer), data checksums and pg_rewind. It does not choose a new
leader by blindly promoting any reachable node. HAProxy checks each
Patroni REST `/primary` endpoint to route new connections to the current
writer. The existing SQL connection may break; callers must handle retries
and ambiguous commits using idempotent operations.

The drill:
1. Writes 2,000 synthetic revocation events through HAProxy and records
   the acknowledged count and deterministic payload digest. Confirms the
   DCS-authorized synchronous standby is registered and has replayed the exact
   data before injecting a crash.
2. Abruptly stops the elected leader with SIGKILL. Does not issue a manual
   promote or switchover. Observes a different leader, validates every
   acknowledged event and writes a new idempotent marker through HAProxy.
3. Restarts the old leader, verifies it returns as a replica and checks
   two streaming replicas, one synchronous.
4. Creates a PostgreSQL custom-format logical backup of the synthetic
   database on the recovered writer, hashes the private dump, records a
   later source event, then restores into a **new** database on a separate
   PostgreSQL instance and volume. Matches all backup rows and checksums
   and proves the later write is excluded from the restore.

Measured output: `test-results/ha/recovery.json` and `test-results/ha/postmortem.md`.
CI uploads evidence (not database dump or credentials). Backup files in
`.iam-ha-private/backups/` use restrictive permissions. The script generates
a unique restore database each run; repeated runs retain synthetic source
and restore data. If a test is interrupted, start the old stopped node or
rerun the start script, inspect roles, and do not promote a node blindly.

```bash
docker compose -f compose.ha.yml -p iam-ha-lab ps
docker compose -f compose.ha.yml -p iam-ha-lab exec -T pg1 \
  /opt/patroni/bin/patronictl -c /etc/patroni.yml list
```

Stop and retain data:
```bash
docker compose -f compose.ha.yml -p iam-ha-lab down
```

Destroy only the disposable HA lab (after preserving evidence and only if
you intentionally want to discard its synthetic data):
```bash
docker compose -f compose.ha.yml -p iam-ha-lab down -v
```

## Scope and limitations

All nodes share one Docker host, so this is not independent-host/zone HA.
The failover drill crashes a database container while the DCS quorum and
remaining replicas are healthy; it does not simulate a network partition,
host loss, simultaneous multiple failures, or disk corruption. Strict
synchronous replication deliberately sacrifices write availability when no
synchronous standby is usable. Watchdog fencing is disabled in this local
container lab; do not infer production split-brain protection or zero RPO from
one successful scenario. Observed read/write recovery times are local
measurements; the logical backup has no continuous WAL archive or PITR.
Logical backups are deliberately restored on an independent instance, but
not off-host; actual backups require encrypted and off-site retention,
access controls, monitoring, tested restore schedules and disaster recovery.
No PostgreSQL/etcd/Patroni management ports are public. Database and DCS traffic
on the Compose network is not encrypted; the only published port binds to
loopback, and production deployment requires TLS, authentication, RBAC and
appropriate fencing. Generated credentials remain file-backed; Docker
administrators can access them. Do not commit private files or raw dumps.

References: [Patroni replication configuration](https://patroni.readthedocs.io/en/latest/replication_modes.html),
[Patroni dynamic configuration](https://patroni.readthedocs.io/en/latest/dynamic_configuration.html).
