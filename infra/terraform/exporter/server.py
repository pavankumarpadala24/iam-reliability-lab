"""Local replication metrics and bounded Alertmanager webhook capture."""
import json
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import psycopg

PASSWORD=Path("/run/secrets/monitor_password").read_text().strip()
DELIVERIES=deque(maxlen=200)
LOCK=threading.Lock()

def query(host, statement):
    with psycopg.connect(host=host, port=5432, dbname="iam", user="iam_monitor",
                         password=PASSWORD, connect_timeout=2,
                         options="-c statement_timeout=2000", autocommit=True) as conn:
        return conn.execute(statement).fetchone()

def metrics():
    lines=[
      "# HELP iam_primary_up Primary query succeeds.",
      "# TYPE iam_primary_up gauge",
      "# HELP iam_replication_connected Streaming standby observed.",
      "# TYPE iam_replication_connected gauge",
      "# HELP iam_replication_lag_bytes Primary WAL minus replay LSN.",
      "# TYPE iam_replication_lag_bytes gauge",
      "# HELP iam_standby_up Standby query succeeds.",
      "# TYPE iam_standby_up gauge",
      "# HELP iam_standby_in_recovery Standby reports recovery mode.",
      "# TYPE iam_standby_in_recovery gauge",
      "# HELP iam_standby_replay_paused Standby replay is paused.",
      "# TYPE iam_standby_replay_paused gauge",
    ]
    try:
        connected, lag=query("primary","SELECT count(*) FILTER (WHERE state='streaming'), "
          "coalesce(max(pg_wal_lsn_diff(pg_current_wal_lsn(),replay_lsn)),0) "
          "FROM pg_stat_replication WHERE application_name='iam_standby'")
        lines += ["iam_primary_up 1",f"iam_replication_connected {int(connected>0)}",
                  f"iam_replication_lag_bytes {int(lag)}"]
    except (psycopg.Error, OSError):
        lines += ["iam_primary_up 0","iam_replication_connected 0"]
    try:
        recovery, paused=query("standby","SELECT pg_is_in_recovery(), "
                              "CASE WHEN pg_is_in_recovery() THEN pg_is_wal_replay_paused() ELSE false END")
        lines += ["iam_standby_up 1",f"iam_standby_in_recovery {int(recovery)}",
                  f"iam_standby_replay_paused {int(paused)}"]
    except (psycopg.Error, OSError):
        lines += ["iam_standby_up 0"]
    return ("\n".join(lines)+"\n").encode()

class Handler(BaseHTTPRequestHandler):
    def respond(self,status,body,mime):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path=="/metrics":
            self.respond(200,metrics(),"text/plain; version=0.0.4")
        elif self.path=="/deliveries":
            with LOCK:
                body=json.dumps(list(DELIVERIES)).encode()
            self.respond(200,body,"application/json")
        else:
            self.respond(404,b"not found","text/plain")

    def do_POST(self):
        if self.path!="/alerts":
            return self.respond(404,b"not found","text/plain")
        try:
            length=int(self.headers.get("Content-Length","-1"))
            if length < 0 or length > 65536: raise ValueError("size")
            payload=json.loads(self.rfile.read(length))
            alerts=payload["alerts"]
            if not isinstance(alerts,list): raise ValueError("alerts")
            cleaned=[]
            for alert in alerts:
                status=alert["status"]
                name=alert["labels"]["alertname"]
                if status not in ("firing","resolved") or not isinstance(name,str):
                    raise ValueError("alert")
                cleaned.append({"name":name,"status":status,"received_epoch":time.time()})
            with LOCK:
                DELIVERIES.extend(cleaned)
            self.respond(200,b"ok","text/plain")
        except (ValueError,KeyError,TypeError):
            self.respond(400,b"invalid webhook","text/plain")

if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",9105),Handler).serve_forever()
