"""Fixed annual cross-market cohorts using first-seen future vintages only."""

from datetime import date, timedelta
from pathlib import Path

import numpy as np

from discovery_engine import equations as eq, operators
from verification import economics, execution, equation_audit, stress, statistics
from . import liquidity
from .panel import digest

DDL = """
CREATE TABLE IF NOT EXISTS cohorts(
 id INTEGER PRIMARY KEY,target TEXT,driver TEXT,start TEXT,end TEXT,registered TEXT,
 contract BLOB,checksum TEXT,status TEXT,report BLOB);
CREATE UNIQUE INDEX IF NOT EXISTS active_cohort ON cohorts(target) WHERE status='sealed';
CREATE TABLE IF NOT EXISTS vintages(
 feed TEXT,day TEXT,observed TEXT,raw BLOB,checksum TEXT,PRIMARY KEY(feed,day));
"""


def version():
    return digest(
        b"".join(
            Path(m).read_bytes()
            for m in (
                __file__,
                eq.__file__,
                operators.__file__,
                economics.__file__,
                execution.__file__,
                equation_audit.__file__,
                stress.__file__,
                statistics.__file__,
            )
        )
    )


def register(db, row, plan, frame, now):
    from . import autonomy as a

    if (
        plan["version"] < 3
        or frame.guard
        or not row["target"].endswith(" 1d")
        or not plan["feedback"]
        or frame.driver_tape is None
    ):
        return
    if db.execute(
        "SELECT 1 FROM cohorts WHERE target=? AND status='sealed'", (row["target"],)
    ).fetchone():
        return
    start = now.date() + timedelta(days=1)
    end = start + timedelta(days=365)
    contract = dict(
        id=row["id"],
        target=row["target"],
        driver=row["driver"],
        start=start.isoformat(),
        end=end.isoformat(),
        registered=now.isoformat(),
        assets=frame.assets,
        drivers=frame.drivers,
        plan=plan,
        method=version(),
    )
    raw = a.pack(contract)
    db.execute(
        """INSERT INTO cohorts VALUES(?,?,?,?,?,?,?,?,'sealed',NULL)""",
        (
            row["id"],
            row["target"],
            row["driver"],
            contract["start"],
            contract["end"],
            contract["registered"],
            raw,
            digest(raw),
        ),
    )


def record(db, feed, bars, now):
    from . import autonomy as a

    if not feed.endswith(" 1d"):
        return
    ranges = db.execute(
        """SELECT start,end FROM cohorts WHERE status='sealed' AND (target=? OR driver=?)""",
        (feed, feed),
    ).fetchall()
    if not ranges:
        return
    for age in range(1, 4):
        day = (now.date() - timedelta(days=age)).isoformat()
        if not any(start <= day < end for start, end in ranges):
            continue
        sample = {
            symbol: series[day] for symbol, series in bars.items() if day in series
        }
        if not sample:
            continue
        stamp = now.isoformat()
        raw = a.pack(dict(feed=feed, day=day, observed=stamp, values=sample))
        db.execute(
            "INSERT OR IGNORE INTO vintages VALUES(?,?,?,?,?)",
            (feed, day, stamp, raw, digest(raw)),
        )


def tape(db, feed, dates, names):
    from . import autonomy as a

    grid = {name: {} for name in names}
    for r in db.execute(
        "SELECT * FROM vintages WHERE feed=? AND day BETWEEN ? AND ?",
        (feed, dates[0], dates[-1]),
    ):
        if digest(r["raw"]) != r["checksum"]:
            raise ValueError("Observation changed")
        event = a.unpack(r["raw"])
        if any(event[k] != r[k] for k in ("feed", "day", "observed")):
            raise ValueError("Observation dates changed")
        for name in names:
            if name in event["values"]:
                grid[name][event["day"]] = event["values"][name]
    data = liquidity.matrix(grid, names, dates)
    if not np.isfinite(data[:, :, 0]).all():
        raise ValueError("Incomplete first-seen history")
    return data


def score(db, p):
    import exchange_calendars as xc

    dates = [
        v.date().isoformat()
        for v in xc.get_calendar("XNYS").sessions_in_range(p["start"], p["end"])
        if v.date().isoformat() < p["end"]
    ]
    if len(dates) < 200:
        raise ValueError("Insufficient sessions")
    x = tape(db, p["target"], dates, p["assets"])
    y = tape(db, p["driver"], dates, p["drivers"])

    def returns(q):
        return q[1:, :, 0] / q[:-1, :, 0] - 1

    frame = eq.Frame(
        dates[1:],
        p["assets"],
        p["drivers"],
        returns(x),
        returns(y),
        tape=x[1:],
        driver_tape=y[1:],
    )
    return dict(
        status="evaluated",
        sessions=len(dates),
        forecasts=equation_audit.forecast_checks(p["plan"], frame, p["id"]),
        economics=equation_audit.audit(p["plan"], frame, p["id"]),
    )


def settle(db, now):
    from . import autonomy as a

    cutoff = (now.date() - timedelta(days=3)).isoformat()
    for r in db.execute(
        "SELECT * FROM cohorts WHERE status='sealed' AND end<=?", (cutoff,)
    ).fetchall():
        try:
            if digest(r["contract"]) != r["checksum"]:
                raise ValueError("Contract changed")
            p = a.unpack(r["contract"])
            if p["method"] != version() or any(
                r[k] != p[k]
                for k in ("id", "start", "end", "target", "driver", "registered")
            ):
                raise ValueError("Definition changed")
            report = score(db, p)
        except ValueError as exc:
            report = dict(status="unavailable", reason=str(exc))
        db.execute(
            "UPDATE cohorts SET status='closed',report=? WHERE id=? AND status='sealed'",
            (a.pack(report), r["id"]),
        )


def status(db):
    from . import autonomy as a

    rows = []
    for row in db.execute(
        "SELECT id,target,driver,start,end,registered,checksum,status,report FROM cohorts ORDER BY id DESC LIMIT 100"
    ):
        item = dict(row)
        blob = item.pop("report")
        item["result"] = a.unpack(blob) if blob and item["status"] == "closed" else None
        rows.append(item)
    return rows
