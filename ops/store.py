"""A single queue, with a transaction per state transition and audit event."""
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3

from monitor import generate, monitor


class Conflict(Exception):
    pass


class Store:
    def __init__(self, url):
        self.url = url
        self.postgres = url.startswith(("postgres://", "postgresql://"))

    @contextmanager
    def session(self):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row
            db = psycopg.connect(self.url, row_factory=dict_row, connect_timeout=3)
        else:
            db = sqlite3.connect(self.url, timeout=3)
            db.row_factory = sqlite3.Row

        def query(sql, args=()):
            return db.execute(sql.replace("?", "%s") if self.postgres else sql, args)

        try:
            yield query
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self):
        # Telemetry recovery and operator review are separate state machines.
        cases = monitor(list(generate()))["tickets"]
        with self.session() as q:
            q("""CREATE TABLE IF NOT EXISTS lab_cases (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, priority TEXT NOT NULL,
                advice TEXT NOT NULL, evidence TEXT NOT NULL, state TEXT NOT NULL,
                owner TEXT, version INTEGER NOT NULL)""")
            q("""CREATE TABLE IF NOT EXISTS lab_audit (
                case_id TEXT REFERENCES lab_cases(id), revision INTEGER NOT NULL,
                actor TEXT NOT NULL, event TEXT NOT NULL, at_utc TEXT NOT NULL,
                PRIMARY KEY (case_id, revision))""")
            for case in cases:
                q("""INSERT INTO lab_cases VALUES (?,?,?,?,?,'pending',NULL,0)
                     ON CONFLICT(id) DO NOTHING""",
                  (case["id"], case["title"], case["priority"], case["advice"],
                   ", ".join(case["evidence"])))

    def cases(self):
        with self.session() as q:
            return [dict(row) for row in q("SELECT * FROM lab_cases ORDER BY priority,id")]

    def history(self):
        with self.session() as q:
            return [dict(row) for row in q("SELECT * FROM lab_audit ORDER BY at_utc,revision")]

    def transition(self, case_id, actor, event):
        previous, next_state = {"acknowledge": ("pending","acknowledged"),
                                "approve": ("acknowledged","reviewed")}[event]
        with self.session() as q:
            row = q("SELECT * FROM lab_cases WHERE id=?", (case_id,)).fetchone()
            if not row:
                raise KeyError(case_id)
            if row["state"] != previous:
                raise Conflict("Review already advanced or out of order")
            if event == "approve" and actor == row["owner"]:
                raise PermissionError("Independent reviewer required")
            revision = row["version"] + 1
            change = q("""UPDATE lab_cases SET state=?, owner=COALESCE(owner,?), version=?
                          WHERE id=? AND version=? AND state=?""",
                       (next_state,actor,revision,case_id,row["version"],previous))
            if change.rowcount != 1:
                raise Conflict("Another operator changed this review")
            q("INSERT INTO lab_audit VALUES(?,?,?,?,?)",
              (case_id,revision,actor,event,datetime.now(timezone.utc).isoformat()))
            return dict(q("SELECT * FROM lab_cases WHERE id=?", (case_id,)).fetchone())
