"""Local desktop workers. SQLite contains progress and controls, never provider keys."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading
import sys
import time
from uuid import uuid4
from datetime import datetime, timezone
from contextlib import closing

from . import markets
from .run import run

ROOT = Path(__file__).resolve().parents[1] / "runs"
FINISHED = {"complete", "stopped", "failed", "interrupted"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS instances(
 id TEXT PRIMARY KEY, created TEXT, options TEXT, cadence INTEGER, control TEXT DEFAULT 'run',
 stage TEXT DEFAULT 'queued', message TEXT DEFAULT 'Waiting for process', cycle INTEGER DEFAULT 0,
 run TEXT, updated TEXT, pid INTEGER, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, worker TEXT, cycle INTEGER, utc TEXT, stage TEXT, message TEXT, run TEXT);
CREATE INDEX IF NOT EXISTS by_worker ON events(worker,seq);
CREATE TABLE IF NOT EXISTS tests(
 seq INTEGER PRIMARY KEY, worker TEXT, cycle INTEGER, utc TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS tests_by_worker ON tests(worker,seq);
"""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def database(root=ROOT, *, read=False):
    path = root / ".instances.sqlite"
    if not read:
        root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(
        path.as_uri() + "?mode=ro" if read else path,
        uri=read,
        timeout=8,
        isolation_level=None,
    )
    db.row_factory = sqlite3.Row
    if not read:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    return db


def instances(db, limit=100):
    out = []
    for row in db.execute(
        """SELECT * FROM instances ORDER BY stage IN ('complete','failed','stopped'), rowid DESC LIMIT ?""",
        (limit,),
    ):
        item = dict(row)
        item["options"] = json.loads(item["options"])
        if item["pid"] and item["stage"] not in FINISHED:
            try:
                os.kill(item["pid"], 0)
            except ProcessLookupError:
                item.update(
                    stage="interrupted", message="Process ended before completion"
                )
        out.append(item)
    return out


def recent(db, worker, limit=60, *, events=False, cycle=None):
    table = "events" if events else "tests"
    where = "worker=?" if cycle is None else "worker=? AND cycle=?"
    params = (worker, limit) if cycle is None else (worker, cycle, limit)
    rows = db.execute(
        f"SELECT * FROM {table} WHERE {where} ORDER BY seq DESC LIMIT ?",
        params,
    )
    return [
        dict(r)
        if events
        else dict(
            seq=r["seq"], cycle=r["cycle"], utc=r["utc"], **json.loads(r["detail"])
        )
        for r in rows
    ]


def control(db, worker, action):
    if action not in ("run", "pause", "stop"):
        raise ValueError("Invalid control")
    db.execute(
        "UPDATE instances SET control=? WHERE id=? AND control!='stop' AND stage NOT IN ('complete','stopped','failed')",
        (action, worker),
    )


def create(db, options, cadence=0):
    options = markets.spec(options)
    if type(cadence) is not int or cadence not in (0, 15, 60, 360, 1440):
        raise ValueError("Invalid refresh interval")
    key = uuid4().hex[:12]
    db.execute(
        "INSERT INTO instances(id,created,options,cadence,updated) VALUES (?,?,?,?,?)",
        (key, utc(), json.dumps(options, sort_keys=True), cadence, utc()),
    )
    return key


def launch(db, options, cadence=0):
    key = create(db, options, cadence)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-I", "-m", "triptych.instances", key],
            cwd=ROOT.parent,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        threading.Thread(target=proc.wait, daemon=True).start()
        db.execute("UPDATE instances SET pid=? WHERE id=?", (proc.pid, key))
    except OSError:
        db.execute(
            "UPDATE instances SET stage='failed',message='Unable to launch worker' WHERE id=?",
            (key,),
        )
        raise
    return key


class Stopped(Exception):
    pass


class Worker:
    def __init__(self, db, key, root=ROOT):
        self.db, self.key, self.root = db, key, root
        row = db.execute("SELECT * FROM instances WHERE id=?", (key,)).fetchone()
        self.options = json.loads(row["options"])
        self.cadence = row["cadence"]
        self.cycle = 0
        self.pending = []
        self.last_flush = 0

    def record(self, stage, message, run_id=None):
        now = utc()
        self.db.execute(
            "UPDATE instances SET stage=?,message=?,cycle=?,updated=?,run=COALESCE(?,run) WHERE id=?",
            (stage, message, self.cycle, now, run_id, self.key),
        )
        self.db.execute(
            "INSERT INTO events(worker,cycle,utc,stage,message,run) VALUES(?,?,?,?,?,?)",
            (self.key, self.cycle, now, stage, message, run_id),
        )

    def checkpoint(self):
        prior = None
        while True:
            action = self.db.execute(
                "SELECT control FROM instances WHERE id=?", (self.key,)
            ).fetchone()[0]
            if action == "stop":
                raise Stopped
            if action == "run":
                if prior:
                    self.record(*prior)
                return
            if not prior:
                prior = tuple(
                    self.db.execute(
                        "SELECT stage,message FROM instances WHERE id=?", (self.key,)
                    ).fetchone()
                )
                self.record("paused", "Paused at a checkpoint")
            time.sleep(0.3)

    def progress(self, msg):
        self.flush()
        self.checkpoint()
        self.record(msg.split()[0].lower(), msg)

    def flush(self):
        if not self.pending:
            return
        last = self.pending[-1]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.executemany(
                "INSERT INTO tests(worker,cycle,utc,detail) VALUES (?,?,?,?)",
                [(self.key, self.cycle, t, json.dumps(d)) for t, d in self.pending],
            )
            info = last[1]
            self.db.execute(
                "UPDATE instances SET done=?,total=?,updated=? WHERE id=?",
                (info["done"], info["total"], last[0], self.key),
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.pending.clear()
        self.last_flush = time.monotonic()

    def observe(self, detail):
        self.pending.append((utc(), detail))
        if time.monotonic() - self.last_flush > 0.08:
            self.flush()
            self.checkpoint()

    def work(self):
        if not self.db.execute(
            "UPDATE instances SET stage='starting' WHERE id=? AND stage='queued'",
            (self.key,),
        ).rowcount:
            return
        try:
            self.loop()
        except Stopped:
            self.record("stopped", "Stopped by operator")
        except Exception as exc:
            self.record(
                "failed",
                str(exc)
                if isinstance(exc, ValueError)
                else f"{type(exc).__name__} during research",
            )
        finally:
            self.flush()

    def loop(self):
        previous = None
        while True:
            self.cycle += 1
            self.checkpoint()
            self.db.execute(
                "UPDATE instances SET done=0,total=0 WHERE id=?", (self.key,)
            )
            data = markets.fetch(self.options, self.progress)
            self.checkpoint()
            end = min(c["last"] for c in data.source["coverage"].values())
            if previous and end < previous:
                raise ValueError("Common coverage moved backwards. Check the feed.")
            if end == previous:
                self.record("unchanged", f"No newer common bar since {end}")
            else:
                dest = self.root / f"instance-{self.key}-{self.cycle:04}"
                _, ev = run(data, dest, self.progress, observe=self.observe)
                previous = end
                self.record(
                    "saved" if self.cadence else "complete",
                    f"{ev['attempted']:,} attempted · {ev['n_submitted']} submitted · through {end}",
                    dest.name,
                )
            if not self.cadence:
                return
            self.record("cooling", f"Checking for new bars every {self.cadence} min")
            until = time.monotonic() + self.cadence * 60
            while time.monotonic() < until:
                self.checkpoint()
                time.sleep(0.75)


if __name__ == "__main__":
    os.nice(5)
    with closing(database()) as db:
        Worker(db, sys.argv[1]).work()
