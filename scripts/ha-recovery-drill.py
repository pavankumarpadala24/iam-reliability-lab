#!/usr/bin/env python3
"""Controlled crash/failover and logical backup/restore of the isolated IAM HA lab."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LAB = ["docker", "compose", "-f", "compose.ha.yml", "-p", "iam-ha-lab"]
NODES = ("pg1", "pg2", "pg3")
PRIVATE = ROOT / ".iam-ha-private"
DB = "iam_ha"
ROW_COUNT = 2000

def compose(*args, data=None, timeout=45):
    # Do not include environment/passwords in the host command or logs.
    return subprocess.run(LAB + list(args), input=data, cwd=ROOT, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout).stdout

def client(command, *args, data=None, timeout=45):
    return compose("exec", "-T", "client", "sh", "-ec",
                   'export PGPASSWORD="$(cat /run/secrets/db_password)"; export PGCONNECT_TIMEOUT=3; exec "$@"',
                   "client", command, *args, data=data, timeout=timeout)

def sql(host, statement, db=DB, timeout=15):
    return client("psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-h", host,
                  "-U", "postgres", "-d", db, "-f", "-",
                  data=statement.encode(), timeout=timeout).decode().strip()

def wait_for(fn, description, timeout=150):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = fn()
            if value:
                return value
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError):
            pass
        time.sleep(1)
    raise AssertionError("Timed out: " + description)

def roles():
    # Query the actual Patroni REST role endpoint, not stale Docker identities.
    code = """
import json,sys,urllib.request
out={}
for host in sys.argv[1:]:
    try:
        with urllib.request.urlopen('http://'+host+':8008/patroni',timeout=1) as r:
            j=json.load(r)
            out[host]={'role':j.get('role'),'state':j.get('state'),'timeline':j.get('timeline')}
    except (OSError,ValueError):
        pass
print(json.dumps(out))
"""
    return json.loads(compose("exec", "-T", "client", "/opt/patroni/bin/python", "-c", code, *NODES))

def primary(exclude=None):
    current = roles()
    leaders = [name for name, info in current.items() if info["role"] in ("primary", "master") and info["state"] == "running"]
    if len(leaders) > 1:
        raise AssertionError("Multiple running primaries observed; abort drill")
    if len(leaders) == 1 and leaders[0] != exclude:
        return leaders[0]
    return False

def sync_state():
    raw = compose("exec", "-T", "etcd1", "/usr/local/bin/etcdctl", "--endpoints=http://127.0.0.1:2379",
                  "get", "/service/iam-ha/sync", "--print-value-only").decode().strip()
    return json.loads(raw) if raw else {}

def eligible_sync(leader):
    state = sync_state()
    if state.get("leader") != leader:
        return False
    elected = set((state.get("sync_standby") or "").split(","))
    actual = set(sql("proxy", "SELECT application_name FROM pg_stat_replication WHERE state='streaming' AND sync_state='sync';", "postgres").splitlines())
    candidates = (elected & actual) - {leader}
    return sorted(candidates) if candidates else False

def healthy():
    leader = primary()
    if not leader:
        return False
    current = roles()
    if len(current) != 3 or any(info["state"] != "running" for info in current.values()):
        return False
    if any(info["role"] != "replica" for node, info in current.items() if node != leader):
        return False
    if sql("proxy", "SELECT pg_is_in_recovery();", "postgres") != "f":
        return False
    sync = sql("proxy", "SELECT count(*) FILTER (WHERE state='streaming') || '|' || count(*) FILTER (WHERE state='streaming' AND sync_state IN ('sync','quorum')) FROM pg_stat_replication;", "postgres")
    return leader if sync == "2|1" and eligible_sync(leader) else False

def fingerprint(host, db, where=""):
    # IDs and payloads, not just row count, must be identical.
    query = ("SELECT count(*) || '|' || coalesce(md5(string_agg(run_id::text || ':' || seq::text || ':' || subject || ':' || action, ',' ORDER BY run_id,seq)),'') FROM iam_ha_events " + where + ";")
    value = sql(host, query, db)
    count, digest = value.split("|", 1)
    return {"count": int(count), "digest": digest}

def main():
    start_leader = wait_for(healthy, "one primary, two streaming replicas, one synchronous standby", timeout=240)
    wait_for(lambda: sql("restore", "SELECT 1;", "postgres") == "1", "separate restore instance")
    # All writes go through HAProxy; the drill never calls pg_promote/patronictl failover.
    if sql("proxy", "SELECT count(*) FROM pg_database WHERE datname='iam_ha';", "postgres") == "0":
        sql("proxy", "CREATE DATABASE iam_ha;", "postgres", timeout=30)
    sql("proxy", """CREATE TABLE IF NOT EXISTS iam_ha_events (
        run_id uuid NOT NULL, seq integer NOT NULL, subject text NOT NULL,
        action text NOT NULL, PRIMARY KEY(run_id,seq));""", timeout=30)
    run = str(uuid4())
    where = f"WHERE run_id='{run}'"
    def insert(first, last):
        sql("proxy", f"""INSERT INTO iam_ha_events(run_id,seq,subject,action)
        SELECT '{run}', n, 'synthetic-user-' || n, 'REVOKE' FROM generate_series({first},{last}) n
        ON CONFLICT DO NOTHING;""", timeout=30)
    assert sql("proxy", "SHOW synchronous_commit;") == "on"
    insert(1, ROW_COUNT)
    before = fingerprint("proxy", DB, where)
    assert before["count"] == ROW_COUNT
    def acknowledged_on_elected_standby():
        if primary() != start_leader:
            raise AssertionError("Leader changed before planned crash")
        candidates = eligible_sync(start_leader)
        if candidates and all(fingerprint(node, DB, where) == before for node in candidates):
            return candidates
        return False
    candidates = wait_for(acknowledged_on_elected_standby, "DCS-authorized synchronous standby replayed exact committed data", timeout=90)
    # Ensure the DCS sync registration remains valid through a full HA loop.
    time.sleep(6)
    candidates = wait_for(acknowledged_on_elected_standby, "synchronous standby confirmed after HA loop", timeout=30)
    print(f"PASS: three Patroni nodes, synchronous replication, writer routed to {start_leader}; DCS-eligible standby {','.join(candidates)} has exact data", flush=True)

    # Explicitly crash the old leader (not a graceful/manual promotion).
    # It is stopped before a new leader can be observed; this is not a partition test.
    started = time.monotonic()
    stopped = False
    try:
        compose("kill", "-s", "SIGKILL", start_leader)
        stopped = True
        try:
            successor = wait_for(lambda: primary(exclude=start_leader), "automatic new leader election", timeout=90)
        except AssertionError:
            print("DCS sync state:", sync_state(), "Patroni roles:", roles(), flush=True)
            raise
        def recovered_read():
            return sql("proxy", "SELECT pg_is_in_recovery();") == "f" and fingerprint("proxy", DB, where) == before
        wait_for(recovered_read, "proxy routed to new primary with exact acknowledged data")
        read_s = round(time.monotonic() - started, 2)
        def writable():
            # On strict sync, a new write waits until an eligible synchronous peer exists.
            # Idempotent marker avoids duplicate rows if the client times out after commit.
            insert(ROW_COUNT + 1, ROW_COUNT + 1)
            return fingerprint("proxy", DB, where)["count"] == ROW_COUNT + 1
        wait_for(writable, "write through new primary after synchronous protection restored")
        write_s = round(time.monotonic() - started, 2)
        print(f"PASS: automatic failover {start_leader} -> {successor}; retained {ROW_COUNT} acknowledged events; write recovery {write_s}s", flush=True)
    finally:
        if stopped:
            compose("start", start_leader)
    final_leader = wait_for(healthy, "former leader safely rejoined; one primary and two streaming replicas", timeout=180)
    assert final_leader == successor
    assert roles()[start_leader]["role"] == "replica"
    print("PASS: former primary rejoined as a replica; no manual promotion", flush=True)

    # Backup to a restricted file; restore into a brand-new database on a
    # different instance/volume. Never restore over the source.
    snapshot = fingerprint("proxy", DB)
    private_backups = PRIVATE / "backups"
    private_backups.mkdir(mode=0o700, exist_ok=True)
    path = private_backups / (run + ".dump")
    backup_start = time.monotonic()
    dump = client("pg_dump", "-Fc", "--no-owner", "--no-privileges", "-h", "proxy",
                  "-U", "postgres", DB, timeout=90)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(dump)
    sha = hashlib.sha256(dump).hexdigest()
    backup_s = round(time.monotonic() - backup_start, 2)
    # Demonstrate the logical restore's recovery point: a later source row
    # is deliberately not in the backup.
    insert(ROW_COUNT + 2, ROW_COUNT + 2)
    assert fingerprint("proxy", DB)["count"] == snapshot["count"] + 1
    restore_db = "restore_" + run.replace("-", "")
    restore_start = time.monotonic()
    sql("restore", f"CREATE DATABASE {restore_db};", "postgres", timeout=30)
    backup_bytes = path.read_bytes()
    assert hashlib.sha256(backup_bytes).hexdigest() == sha
    client("pg_restore", "--exit-on-error", "--no-owner", "--no-privileges", "-h", "restore",
           "-U", "postgres", "-d", restore_db, data=backup_bytes, timeout=90)
    restored = fingerprint("restore", restore_db)
    assert restored == snapshot
    assert fingerprint("restore", restore_db, where)["count"] == ROW_COUNT + 1
    assert sql("restore", f"SELECT count(*) FROM iam_ha_events WHERE run_id='{run}' AND seq={ROW_COUNT+2};", restore_db) == "0"
    restore_s = round(time.monotonic() - restore_start, 2)
    print(f"PASS: restored {restored['count']} backup rows to separate instance; checksum matched; later write excluded", flush=True)

    evidence = ROOT / "test-results" / "ha"
    evidence.mkdir(parents=True, exist_ok=True)
    results = {"previous_primary": start_leader, "new_primary": successor, "acknowledged_events": ROW_COUNT,
               "acknowledged_events_missing": 0, "read_recovery_seconds": read_s,
               "write_recovery_seconds": write_s, "former_primary_rejoined": True,
               "backup_rows": snapshot["count"], "restored_rows": restored["count"],
               "logical_checksum_match": True, "backup_sha256": sha,
               "backup_bytes": len(dump), "backup_seconds": backup_s,
               "restore_seconds": restore_s, "later_write_excluded": True}
    (evidence / "recovery.json").write_text(json.dumps(results, indent=2) + "\n")
    (evidence / "postmortem.md").write_text(
        f"# Controlled IAM PostgreSQL recovery drill\n\n"
        f"- Injected fault: SIGKILL to {start_leader}; Patroni elected {successor} using etcd.\n"
        f"- Observed proxy read recovery: {read_s}s; successful write recovery: {write_s}s.\n"
        f"- All {ROW_COUNT} acknowledged synthetic events matched by count and digest.\n"
        f"- Former primary rejoined as a replica; two replicas streaming.\n"
        f"- Logical backup restored {restored['count']} rows on an independent PostgreSQL instance in {restore_s}s; checksum matched.\n"
        f"- A write after backup creation was absent from the restore, as expected.\n"
        f"- Scope: single host, one database-container crash, no production RTO/RPO or network-partition guarantee.\n")
    print("Measured evidence: test-results/ha/recovery.json and postmortem.md", flush=True)

if __name__ == "__main__":
    main()
