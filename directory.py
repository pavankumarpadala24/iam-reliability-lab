"""A synthetic access directory. Callers are fixture IDs, never real users."""
import json
import sqlite3
from contextlib import closing
from time import perf_counter

RIGHTS = {"reader": {"view"}, "operator": {"view", "acknowledge"},
          "approver": {"view", "approve"}}


def seed(db):
    db.executescript("""
        CREATE TABLE grants(id INTEGER PRIMARY KEY, team INTEGER NOT NULL,
          role TEXT CHECK(role IN ('reader','operator','approver')),
          enabled INTEGER NOT NULL CHECK(enabled IN (0,1)));
        CREATE TABLE applied(seq INTEGER PRIMARY KEY, subject INTEGER);
        CREATE TABLE audit(actor INTEGER, action TEXT, team INTEGER,
          requester INTEGER, outcome TEXT);
    """)
    with db:
        db.executemany("INSERT INTO grants VALUES(?,?,?,1)",
                       [(i, i % 5, list(RIGHTS)[i % 3]) for i in range(1, 1001)])


def check(db, actor, action, team, requester=None):
    """Require team membership, an active grant and separate approval."""
    row = db.execute("SELECT team,role,enabled FROM grants WHERE id=?", (actor,)).fetchone()
    if not row or not row[2]:
        outcome = "inactive or unknown"
    elif row[0] != team or action not in RIGHTS.get(row[1], set()):
        outcome = "outside scope"
    elif action == "approve" and (requester is None or requester == actor):
        outcome = "separation of duties"
    elif action == "approve" and not db.execute(
            "SELECT 1 FROM grants WHERE id=? AND enabled=1 AND team=?",
            (requester, team)).fetchone():
        outcome = "invalid requester"
    else:
        outcome = "allow"
    with db:
        db.execute("INSERT INTO audit VALUES(?,?,?,?,?)",
                   (actor, action, team, requester, outcome))
    return outcome


def replay(db, events):
    """Apply an ordered revocation journal atomically. Replays are idempotent."""
    with db:
        for seq, subject in events:
            previous = db.execute("SELECT subject FROM applied WHERE seq=?", (seq,)).fetchone()
            if previous:
                if previous != (subject,):
                    raise ValueError("Conflicting journal entry")
                continue
            if seq != db.execute("SELECT coalesce(max(seq),0)+1 FROM applied").fetchone()[0]:
                raise ValueError("Missing journal entry")
            if db.execute("UPDATE grants SET enabled=0 WHERE id=?", (subject,)).rowcount != 1:
                raise ValueError("Unknown grant")
            db.execute("INSERT INTO applied VALUES(?,?)", (seq, subject))


def state(db):
    return [db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
            for table in ("grants", "applied", "audit")]


def validate(db, expected):
    if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or state(db) != expected:
        raise ValueError("Restored state differs from the pre-outage reference")


def drill(root):
    """Use private temporary paths. The original primary is left offline."""
    journal = root / "changes.json"
    with closing(sqlite3.connect(root / "primary.db")) as primary:
        seed(primary)
        cases = [(2, "approve", 2, 7), (2, "approve", 2, 2),
                 (1, "approve", 1, 6), (1, "view", 3, None)]
        decisions = [check(primary, *case) for case in cases]
        with closing(sqlite3.connect(root / "snapshot.db")) as snap:
            primary.backup(snap)
        journal.write_text(json.dumps([[i,i] for i in range(1,26)]))
        events = json.loads(journal.read_text())
        replay(primary, events)
        expected = state(primary)  # Test oracle only. The restore uses snapshot + journal.
    (root / "primary.db").rename(root / "offline.db")
    start = perf_counter()
    with closing(sqlite3.connect(root / "snapshot.db")) as snap, \
         closing(sqlite3.connect(root / "standby.db")) as standby:
        snap.backup(standby)
        replay(standby, json.loads(journal.read_text()))
        validate(standby, expected)
        denied = sum(check(standby, i, "view", i % 5) == "inactive or unknown"
                     for _, i in events)
        if denied != len(events) or check(standby, 26, "view", 1) != "allow":
            raise ValueError("Post-restore authorization failed")
        elapsed = round((perf_counter() - start) * 1000, 2)
        return dict(grants=len(expected[0]), revocations=denied, differences=0,
                    elapsed_ms=elapsed, decisions=decisions, integrity="ok")
