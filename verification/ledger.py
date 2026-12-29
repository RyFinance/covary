"""Custodian-only SQLite registry. Requires external access control and backup."""

from contextlib import closing
from pathlib import Path
import sqlite3


def connect(path):
    if not path or str(path) == ":memory:":
        raise ValueError("A persistent ledger path is required.")
    return closing(sqlite3.connect(Path(path), timeout=30))


def register_entry(path, plan_id, plan, calendar, first, last):
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS registry(
            number INTEGER PRIMARY KEY, plan_id TEXT UNIQUE NOT NULL,
            plan TEXT NOT NULL, calendar TEXT NOT NULL, first TEXT, last TEXT,
            registered TEXT DEFAULT CURRENT_TIMESTAMP, opened TEXT, outcome TEXT,
            state TEXT DEFAULT 'registered')""")
        count, latest = db.execute(
            "SELECT COUNT(*), MAX(last) FROM registry"
        ).fetchone()
        if latest and latest >= first:
            raise ValueError("New observations must follow every reserved interval.")
        db.execute(
            """INSERT INTO registry(plan_id,plan,calendar,first,last)
                   VALUES (?,?,?,?,?)""",
            (plan_id, plan, calendar, first, last),
        )
        return count + 1


def consume(path, plan_id, plan, today):
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT number, calendar, last FROM registry
                        WHERE plan_id=? AND plan=? AND state='registered'""",
            (plan_id, plan),
        ).fetchone()
        if not row:
            raise ValueError("Plan missing, modified or already opened.")
        if row[2] >= today:
            raise ValueError("Wait for the full registered period to end.")
        db.execute(
            """UPDATE registry SET state='spent', opened=CURRENT_TIMESTAMP
                   WHERE plan_id=?""",
            (plan_id,),
        )
        return row[:2]


def record(path, plan_id, state, outcome):
    with connect(path) as db, db:
        db.execute(
            "UPDATE registry SET state=?, outcome=? WHERE plan_id=? AND state='spent'",
            (state, outcome, plan_id),
        )
