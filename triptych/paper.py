"""One frozen future study per daily feed at a time. No interim scores."""

from datetime import date, timedelta
import json
from pathlib import Path

from discovery_engine import explore
from verification import economics
from .panel import digest
from .run import encode

SCHEMA = """CREATE TABLE IF NOT EXISTS paper(
 id INTEGER PRIMARY KEY,trial INTEGER UNIQUE,feed TEXT,registered TEXT,start TEXT,end TEXT,
 plan TEXT,checksum TEXT,status TEXT,source TEXT,result TEXT
)"""


def implementation():
    return digest(
        b"".join(
            Path(p).read_bytes()
            for p in (__file__, economics.__file__, explore.__file__)
        )
    )


def register(db, ident, feed, frozen, coaching, now):
    """Call after durable development feedback but before this trial's later replay."""
    if (
        not feed.endswith(" 1d")
        or not coaching["win"]
        or not frozen["strategy"]["winner"]
    ):
        return
    if db.execute(
        "SELECT 1 FROM paper WHERE feed=? AND status='locked'", (feed,)
    ).fetchone():
        return
    start = now.date() + timedelta(days=1)
    end = start + timedelta(days=182)
    plan = dict(
        trial=ident,
        feed=feed,
        start=start.isoformat(),
        end=end.isoformat(),
        registered=now.isoformat(),
        recipe=frozen["recipe"],
        winner=frozen["strategy"]["winner"],
        code=implementation(),
    )
    db.execute(
        "INSERT INTO paper(trial,feed,registered,start,end,plan,checksum,status) VALUES(?,?,?,?,?,?,?,'locked')",
        (
            ident,
            feed,
            plan["registered"],
            plan["start"],
            plan["end"],
            json.dumps(plan),
            digest(encode(plan)),
        ),
    )


def score(plan, panel):
    # Only outcomes wholly within the window. Drop the boundary return.
    ids = [i for i, t in enumerate(panel.times) if plan["start"] <= t < plan["end"]][1:]
    if len(ids) < 100:
        return dict(status="unavailable", reason="Incomplete future window")
    times = [panel.times[i] for i in ids]
    if (
        max(
            (date.fromisoformat(b) - date.fromisoformat(a)).days
            for a, b in zip(times, times[1:])
        )
        > 7
    ):
        return dict(status="unavailable", reason="Calendar gap")
    raw = panel.values[ids]
    r = plan["recipe"]
    _, _, features = explore.compile_panel(r, times, panel.names, raw)
    cols = [panel.names.index(t[0]) for t in r["terms"]]
    return economics.evaluate(plan, times, raw[:, cols], features)


def settle(db, now, load):
    pending = db.execute(
        """SELECT paper.*,feeds.sha,feeds.end AS latest FROM paper
        JOIN feeds ON feeds.name=paper.feed WHERE paper.status='locked'
        AND paper.end<? AND feeds.end>=paper.end""",
        (now.date().isoformat(),),
    ).fetchall()
    for row in pending:
        plan = json.loads(row["plan"])
        if (
            digest(encode(plan)) != row["checksum"]
            or any(
                plan[k] != row[k]
                for k in ("trial", "feed", "start", "end", "registered")
            )
            or implementation() != plan["code"]
        ):
            result = dict(status="unavailable", reason="Plan or method changed")
        else:
            result = score(plan, load(db, row["sha"]))
        db.execute(
            "UPDATE paper SET result=?,status='closed',source=? WHERE id=? AND status='locked'",
            (json.dumps(result), row["sha"], row["id"]),
        )
