#!/usr/bin/env python3
"""Physical base backup + timestamp-targeted WAL recovery; no writes to source during restore."""
import json
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LAB = ["docker", "compose", "-f", "compose.pitr.yml", "-p", "iam-pitr-lab"]

def run(args, timeout=60, data=None):
    return subprocess.run(args, cwd=ROOT, input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, timeout=timeout).stdout.decode().strip()

def source(statement, timeout=30):
    return run(LAB+["exec","-T","primary","psql","-X","-qAt","-v","ON_ERROR_STOP=1","-U","postgres","-d","iam_pitr","-f","-"], timeout, statement.encode())

def restored(container, statement, timeout=15):
    return run(["docker","exec","-i",container,"psql","-X","-qAt","-v","ON_ERROR_STOP=1","-U","postgres","-d","iam_pitr","-f","-"], timeout, statement.encode())

def wait_for(fn, label, timeout=120):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            val=fn()
            if val: return val
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError):
            pass
        time.sleep(1)
    raise AssertionError("Timed out: "+label)

def main():
    run_id=uuid4().hex
    container="iam-pitr-restore-"+run_id[:12]
    wait_for(lambda: source("SELECT 1;")=="1", "source available")
    assert source("SHOW archive_mode;")=="on"
    source("""CREATE TABLE IF NOT EXISTS iam_pitr_events
              (run_id text NOT NULL, seq integer NOT NULL, action text NOT NULL,
               PRIMARY KEY(run_id,seq));""")
    def insert(a,b,action):
        source(f"INSERT INTO iam_pitr_events SELECT '{run_id}', n, '{action}' FROM generate_series({a},{b}) AS n;")
    def fingerprint(query):
        return query(f"SELECT count(*) || '|' || coalesce(md5(string_agg(seq::text || ':' || action, ',' ORDER BY seq)),'') FROM iam_pitr_events WHERE run_id='{run_id}';")
    insert(1,1000,"BASE")
    base_state=fingerprint(source)
    started=time.monotonic()
    run(LAB+["exec","-T","primary","gosu","postgres","pg_basebackup","-U","postgres",
             "-D",f"/backups/{run_id}","-X","stream","--checkpoint=fast","--no-password"],timeout=180)
    run(LAB+["exec","-T","primary","gosu","postgres","pg_verifybackup",f"/backups/{run_id}"],timeout=90)
    base_s=round(time.monotonic()-started,2)
    print(f"PASS: physical base backup and pg_verifybackup ({base_s}s)",flush=True)

    # These 500 events ONLY exist in post-backup WAL; restore must replay them.
    insert(1001,1500,"POST_BACKUP_KEEP")
    target_state=fingerprint(source)
    assert base_state.split("|")[0]=="1000" and target_state.split("|")[0]=="1500"
    target=source("SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US') || '+00:00';")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}\+00:00",target)
    source("SELECT pg_sleep(1);")
    # A later destructive transaction, only on newly generated synthetic rows.
    source(f"BEGIN; DELETE FROM iam_pitr_events WHERE run_id='{run_id}' AND seq BETWEEN 1001 AND 1500; INSERT INTO iam_pitr_events VALUES ('{run_id}',1501,'LATER_DELETE'); COMMIT;")
    assert fingerprint(source).split("|")[0]=="1001"
    segment=source("SELECT pg_walfile_name(pg_current_wal_insert_lsn());")
    assert re.fullmatch("[0-9A-F]{24}",segment)
    source("SELECT pg_switch_wal();")
    wait_for(lambda: run(LAB+["exec","-T","primary","test","-s","/archive/"+segment])=="",
             "archive contains WAL segment for later commit",timeout=120)
    print(f"PASS: post-backup WAL archived; recovery target {target}",flush=True)

    restore_started=time.monotonic()
    launched=False
    try:
        run(LAB+["run","-d","--no-deps","--name",container,"-e",f"RUN_ID={run_id}",
                 "-e",f"RECOVERY_TARGET_TIME={target}","restore"],timeout=120)
        launched=True
        def paused():
            return restored(container,"SELECT CASE WHEN pg_is_in_recovery() THEN 't' ELSE 'f' END || '|' || pg_get_wal_replay_pause_state();")=="t|paused"
        wait_for(paused,"recovery paused at requested UTC timestamp",timeout=180)
        actual=fingerprint(lambda s: restored(container,s))
        assert actual==target_state, "restored count or payload checksum mismatched"
        assert restored(container,f"SELECT count(*) FROM iam_pitr_events WHERE run_id='{run_id}' AND seq=1501;")=="0"
        assert restored(container,f"SELECT count(*) FROM iam_pitr_events WHERE run_id='{run_id}' AND seq BETWEEN 1001 AND 1500;")=="500"
        assert fingerprint(source).split("|")[0]=="1001", "source should retain later transaction"
        restore_s=round(time.monotonic()-restore_started,2)
        print(f"PASS: recovered 1,500 exact rows (500 post-backup WAL rows); later deletion excluded; restore {restore_s}s",flush=True)
        out=ROOT/"test-results"/"pitr"
        out.mkdir(parents=True,exist_ok=True)
        result={"base_backup_rows":1000,"base_backup_verified":True,"target_utc":target,
                "archived_later_wal_segment":segment,"restore_rows":1500,"wal_replayed_rows":500,
                "later_deleted_rows_recovered":500,"later_marker_excluded":True,
                "checksum_match":True,"recovery_paused_read_only":True,"source_rows_after_later_transaction":1001,
                "base_backup_seconds":base_s,"restore_seconds":restore_s}
        (out/"recovery.json").write_text(json.dumps(result,indent=2)+"\n")
        (out/"postmortem.md").write_text(f"# Controlled PostgreSQL PITR drill\n\nBase backup: 1,000 rows, pg_verifybackup passed.\nTarget: {target}; 500 committed events replayed from archived WAL.\nRestored 1,500 rows, matching digest; later committed deletion and marker excluded.\nMeasured restore: {restore_s}s. Original source retained later transaction.\nRestored instance paused/read-only and disconnected from source. Single-host synthetic archive, not off-site disaster recovery.\n")
        print("Measured evidence: test-results/pitr/recovery.json and postmortem.md",flush=True)
    except Exception:
        if launched:
            out=ROOT/"test-results"/"pitr"; out.mkdir(parents=True,exist_ok=True)
            result=subprocess.run(["docker","logs","--tail","80",container],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            (out/"restore-diagnostics.txt").write_text(result.stdout)
        raise
    finally:
        if launched:
            subprocess.run(["docker","rm","-f",container],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)

if __name__=="__main__":
    main()
