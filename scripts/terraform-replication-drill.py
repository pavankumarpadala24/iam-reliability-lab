#!/usr/bin/env python3
"""Exercise only the isolated Terraform-owned synthetic replication lab."""
import json
import subprocess
import time
import urllib.request
import urllib.error
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PRIMARY="iam-infra-lab-primary"
STANDBY="iam-infra-lab-standby"
METRICS="http://127.0.0.1:9105/metrics"
DELIVERIES="http://127.0.0.1:9105/deliveries"
OUT=ROOT/"test-results"/"terraform"
PROMETHEUS="http://127.0.0.1:9095/-/ready"
ALERTMANAGER="http://127.0.0.1:9096/-/ready"

def docker(*args):
    return subprocess.run(["docker",*args], check=True,text=True,capture_output=True,timeout=45).stdout.strip()

def sql(container,statement):
    return docker("exec",container,"psql","-X","-qAt","-v","ON_ERROR_STOP=1",
                  "-U","iamlab","-d","iam","-c",statement)

def http(url):
    with urllib.request.urlopen(url,timeout=8) as r:
        return r.read().decode()

def metrics():
    return {line.split()[0]:float(line.split()[1]) for line in http(METRICS).splitlines()
            if line and not line.startswith("#")}

def ready():
    http(PROMETHEUS);http(ALERTMANAGER)
    m=metrics()
    return m.get("iam_primary_up")==m.get("iam_standby_up")==m.get("iam_replication_connected")==m.get("iam_standby_in_recovery")==1

def until(fn,label,timeout=100):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            value=fn()
            if value: return value
        except (subprocess.CalledProcessError,urllib.error.URLError,TimeoutError):
            pass
        time.sleep(1)
    raise AssertionError("Timed out: "+label)

def notification(name,status,after):
    events=json.loads(http(DELIVERIES))
    return next((x for x in events if x["name"]==name and x["status"]==status
                 and x["received_epoch"]>=after),None)

def stamp(epoch):
    return datetime.fromtimestamp(epoch,timezone.utc).isoformat(timespec="milliseconds")

def lag_drill():
    marker=uuid.uuid4().hex
    expected=2000
    start=time.time()
    try:
        sql(STANDBY,"SELECT pg_wal_replay_pause()")
        until(lambda:sql(STANDBY,"SELECT pg_get_wal_replay_pause_state()")=="paused","standby paused")
        sql(PRIMARY,f"INSERT INTO iam_revocation_events(subject_id,reason) "
                    f"SELECT '{marker}-'||g, repeat(md5(g::text),16) FROM generate_series(1,{expected}) g")
        lsn=sql(PRIMARY,"SELECT pg_current_wal_lsn()")
        def lag_sample():
            lag=metrics().get("iam_replication_lag_bytes",0)
            return int(lag) if lag>16384 else 0
        observed_lag=until(lag_sample,"replication lag exceeds threshold")
        firing=until(lambda:notification("IAMReplicationLag","firing",start),"lag webhook firing")
        assert sql(STANDBY,f"SELECT count(*) FROM iam_revocation_events WHERE subject_id LIKE '{marker}-%'")=="0"
    finally:
        sql(STANDBY,"SELECT pg_wal_replay_resume()")
        resumed=time.time()
    until(lambda:sql(STANDBY,f"SELECT coalesce(pg_last_wal_replay_lsn()>='{lsn}'::pg_lsn,false)")=="t","WAL replay")
    count=sql(STANDBY,f"SELECT count(*) FROM iam_revocation_events WHERE subject_id LIKE '{marker}-%'")
    assert int(count)==expected
    resolved=until(lambda:notification("IAMReplicationLag","resolved",resumed),"lag webhook resolved")
    return {"incident":"IAMReplicationLag", "trigger_epoch":start, "firing_epoch":firing["received_epoch"],
            "action_epoch":resumed, "resolved_epoch":resolved["received_epoch"],
            "observed_lag_bytes":observed_lag,"replayed_records":int(count),
            "cause":"Replay intentionally paused while synthetic revocation events were written.",
            "action":"Resumed WAL replay; verified target LSN and exact revocation event count."}

def disconnect_drill():
    start=time.time()
    try:
        docker("stop",STANDBY)
        firing=until(lambda:notification("IAMReplicationDisconnected","firing",start),"disconnect webhook firing")
        assert metrics().get("iam_replication_connected")==0
    finally:
        docker("start",STANDBY)
        resumed=time.time()
    until(ready,"standby connected after restart")
    resolved=until(lambda:notification("IAMReplicationDisconnected","resolved",resumed),"disconnect webhook resolved")
    return {"incident":"IAMReplicationDisconnected","trigger_epoch":start,"firing_epoch":firing["received_epoch"],
            "action_epoch":resumed,"resolved_epoch":resolved["received_epoch"],
            "cause":"Standby container intentionally stopped.",
            "action":"Restarted the same standby volume and verified streaming/recovery; no promotion."}

def postmortem(records):
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"incidents.json").write_text(json.dumps(records,indent=2)+"\n")
    lines=["# Terraform IAM replication incident postmortems",
           "", "Scope: intentionally injected incidents on a local synthetic fixture, not production outages.",
           "Time values below are observed from the test and local webhook receiver (UTC).",
           "No real user access grants or production data were changed."]
    for r in records:
        lines += ["",f"## {r['incident']}","",f"- **Cause:** {r['cause']}",
                  f"- **Trigger:** {stamp(r['trigger_epoch'])}",
                  f"- **Alert delivered:** {stamp(r['firing_epoch'])}",
                  f"- **Mitigation:** {r['action']}",
                  f"- **Mitigation initiated:** {stamp(r['action_epoch'])}",
                  f"- **Resolved notification:** {stamp(r['resolved_epoch'])}",
                  f"- **Observed detection/delivery delay:** {r['firing_epoch']-r['trigger_epoch']:.2f} s",
                  f"- **Observed mitigation-to-resolved delay:** {r['resolved_epoch']-r['action_epoch']:.2f} s"]
        if "observed_lag_bytes" in r:
            lines += [f"- **Observed WAL lag:** {r['observed_lag_bytes']:,} bytes",
                      f"- **Verified revocation event count on standby:** {r['replayed_records']:,}"]
        lines += ["- **Follow-up:** monitor slot retention and replay lag; keep standby read-only; test independent backup and restore."]
    lines += ["", "Limitations: same host, asynchronous streaming, no automatic promotion or real on-call responder. "
              "Measured intervals include Prometheus evaluation and Alertmanager delivery delays, not production SLAs."]
    (OUT/"incident-postmortems.md").write_text("\n".join(lines)+"\n")

def main():
    until(ready,"ready primary, standby, metrics and alerts")
    print("PASS: Terraform-provisioned streaming primary and standby")
    # Ensure an initial connected, caught-up state before injecting incidents.
    until(lambda:metrics().get("iam_replication_lag_bytes",float("inf")) <= 16384,"initial catch-up")
    results=[lag_drill()]
    print("PASS: lag alert firing/resolved and 2,000 replicated synthetic revocation events")
    results.append(disconnect_drill())
    print("PASS: disconnected standby alert and resolved notification")
    postmortem(results)
    print("Postmortems written to test-results/terraform/incident-postmortems.md")
if __name__=="__main__": main()
