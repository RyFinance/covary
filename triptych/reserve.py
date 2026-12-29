"""A single additional prospective family and a separate historical research stream."""

from datetime import datetime, timedelta
from pathlib import Path
from discovery_engine import calibration, allocation, equations as eq
from verification import allocation_audit, family
from . import annual, liquidity
from .panel import digest

DDL = """
CREATE TABLE IF NOT EXISTS reserve_family(
 id INTEGER PRIMARY KEY CHECK(id=1), start TEXT,end TEXT,registered TEXT,contract BLOB,
 checksum TEXT, status TEXT, result BLOB);
CREATE TABLE IF NOT EXISTS reserve_history(
 id INTEGER PRIMARY KEY, target TEXT, sha TEXT, training BLOB, checksum TEXT, report BLOB);
CREATE INDEX IF NOT EXISTS reserve_source ON reserve_history(target,sha);
"""


def version():
    return digest(
        annual.version().encode()
        + b"".join(
            Path(m).read_bytes()
            for m in (
                __file__,
                allocation.__file__,
                calibration.__file__,
                family.__file__,
                allocation_audit.__file__,
                liquidity.__file__,
            )
        )
    )


def train(frame, plan, allocate):
    mid = len(frame.times) // 2
    models = calibration.fit(frame.block(mid * 3 // 4, mid), plan)
    return dict(
        models=models,
        allocation=allocation.select(frame.block(0, mid)) if allocate else None,
    )


def evaluate(frame, training):
    report = None
    if training["allocation"]:
        choice = training["allocation"]["choice"]
        report = allocation_audit.audit(frame, choice)
        if report["status"] == "stress survivor":
            report["timing"] = allocation_audit.timing_sensitivity(frame, choice)
    return dict(
        forecasts=calibration.evaluate(frame, training["models"]), allocation=report
    )


def historical(db, row, frame, plan):
    """Keep one allocation search per daily target snapshot. No decision depends on replay."""
    from . import autonomy as a

    include = bool(
        row["target"].endswith(" 1d")
        and frame.tape is not None
        and not frame.guard
        and not db.execute(
            "SELECT 1 FROM reserve_history WHERE target=? AND sha=? AND training IS NOT NULL",
            (row["target"], row["target_sha"]),
        ).fetchone()
    )
    try:
        training = train(frame, plan, include)
        blob = a.pack(training)
        db.execute(
            "INSERT INTO reserve_history VALUES(?,?,?,?,?,NULL)",
            (
                row["id"],
                row["target"],
                row["target_sha"] if include else None,
                blob,
                digest(blob),
            ),
        )
        report = evaluate(frame.block(len(frame.times) // 2, None), training)
    except (ValueError, ArithmeticError) as e:
        report = dict(error=str(e))
        db.execute(
            "INSERT OR IGNORE INTO reserve_history(id,target) VALUES(?,?)",
            (row["id"], row["target"]),
        )
    db.execute(
        "UPDATE reserve_history SET report=? WHERE id=?", (a.pack(report), row["id"])
    )


def history(db, ident):
    from . import autonomy as a

    row = db.execute("SELECT * FROM reserve_history WHERE id=?", (ident,)).fetchone()
    if not row:
        return None
    if row["training"] and digest(row["training"]) != row["checksum"]:
        raise ValueError("Changed calibration plan")
    return dict(
        training=a.unpack(row["training"]) if row["training"] else None,
        replay=a.unpack(row["report"]) if row["report"] else None,
    )


def register(db, now):
    """Explicit one-shot registration. Requires all original annual plans still sealed."""
    from . import autonomy as a, links

    if db.execute("SELECT 1 FROM reserve_family").fetchone():
        raise ValueError("Family already registered")
    rows = db.execute(
        "SELECT * FROM cohorts WHERE status='sealed' ORDER BY id"
    ).fetchall()
    if (
        len(rows) != 8
        or len({(r["start"], r["end"]) for r in rows}) != 1
        or len({r["target"] for r in rows}) != 8
    ):
        raise ValueError("Need exactly eight synchronized annual targets")
    start, end = rows[0]["start"], rows[0]["end"]
    if now.date().isoformat() >= start:
        raise ValueError("Cannot register after the window opens")
    members = []
    for row in rows:
        if digest(row["contract"]) != row["checksum"]:
            raise ValueError("Original contract changed")
        original = a.unpack(row["contract"])
        if original["method"] != annual.version() or any(
            row[k] != original[k] for k in ("start", "end", "target", "driver", "id")
        ):
            raise ValueError("Invalid source study")
        record = links.evidence(db, row["id"], True)
        f = links.frame(db, record)
        if (
            record["development"] != original["plan"]
            or f.assets != original["assets"]
            or f.drivers != original["drivers"]
        ):
            raise ValueError("Mismatched annual inputs")
        if f.times[-1] >= start or len(original["plan"]["feedback"]) > 3:
            raise ValueError("Invalid family")
        training = train(f, original["plan"], True)
        members.append(
            dict(
                id=row["id"],
                target=row["target"],
                driver=row["driver"],
                assets=f.assets,
                drivers=f.drivers,
                training=training,
                source=row["checksum"],
            )
        )
    event = dict(
        start=start,
        end=end,
        registered=now.isoformat(),
        method=version(),
        members=members,
    )
    payload = a.pack(event)
    db.execute(
        "INSERT INTO reserve_family VALUES(1,?,?,?,?,?,'sealed',NULL)",
        (start, end, event["registered"], payload, digest(payload)),
    )


def fresh_frame(db, member, dates, calendar):
    # Public availability of the bar on day t is not proof of timely local receipt.
    def load(feed, names):
        tape = annual.tape(db, feed, dates, names)
        observed = dict(
            db.execute(
                "SELECT day,observed FROM vintages WHERE feed=? AND day BETWEEN ? AND ?",
                (feed, dates[0], dates[-1]),
            )
        )
        for d, nxt in zip(dates, dates[1:]):
            stamp = datetime.fromisoformat(observed[d])
            if (
                stamp.tzinfo is None
                or stamp >= calendar.session_close(nxt).to_pydatetime()
            ):
                raise ValueError("Late first observation")
        return tape

    x = load(member["target"], member["assets"])
    y = load(member["driver"], member["drivers"])
    return eq.Frame(
        dates[1:],
        member["assets"],
        member["drivers"],
        x[1:, :, 0] / x[:-1, :, 0] - 1,
        y[1:, :, 0] / y[:-1, :, 0] - 1,
        tape=x[1:],
        driver_tape=y[1:],
    )


def score(db, contract):
    import exchange_calendars as xc

    cal = xc.get_calendar("XNYS")
    dates = [
        d.date().isoformat()
        for d in cal.sessions_in_range(contract["start"], contract["end"])
        if d.date().isoformat() < contract["end"]
    ]
    if len(dates) < 200:
        raise ValueError("Insufficient exchange sessions")
    tests = []
    results = []
    for m in contract["members"]:
        try:
            frame = fresh_frame(db, m, dates, cal)
            report = evaluate(frame, m["training"])
            signals = [f["test"] for f in report["forecasts"]]
            tests.extend(
                signals
                + [dict(p=1.0, reason="unused") for _ in range(3 - len(signals))]
                + [report["allocation"]["test"]]
            )
        except (ValueError, ArithmeticError) as e:
            tests.extend([dict(p=1.0, reason=str(e))] * 4)
            report = dict(error=str(e))
        results.append(dict(target=m["target"], id=m["id"], **report))
    adjusted = family.assess(tests)
    for i, r in enumerate(results):
        r["screens"] = adjusted[4 * i : 4 * i + 4]
    return dict(
        status="evaluated", results=results, positive=sum(t["screen"] for t in adjusted)
    )


def settle(db, now):
    from . import autonomy as a

    row = db.execute(
        "SELECT * FROM reserve_family WHERE status='sealed' AND end<=?",
        ((now.date() - timedelta(days=3)).isoformat(),),
    ).fetchone()
    if not row:
        return
    try:
        if digest(row["contract"]) != row["checksum"]:
            raise ValueError("Changed contract")
        contract = a.unpack(row["contract"])
        if contract["method"] != version() or any(
            row[k] != contract[k] for k in ("registered", "start", "end")
        ):
            raise ValueError("Changed method or dates")
        report = score(db, contract)
    except ValueError as exc:
        report = dict(status="unavailable", reason=str(exc))
    db.execute(
        "UPDATE reserve_family SET status='closed',result=? WHERE id=1 AND status='sealed'",
        (a.pack(report),),
    )


def status(db):
    from . import autonomy as a

    row = db.execute(
        "SELECT start,end,registered,checksum,status,result FROM reserve_family"
    ).fetchone()
    if not row:
        return None
    out = dict(row)
    out["result"] = a.unpack(row["result"]) if row["status"] == "closed" else None
    return out


def recent(db):
    from . import autonomy as a

    rows = db.execute(
        """SELECT id,target,report FROM reserve_history WHERE sha IS NOT NULL AND report IS NOT NULL ORDER BY id DESC LIMIT 50"""
    )
    return [
        dict(
            id=r["id"],
            target=r["target"],
            report=a.unpack(r["report"]).get("allocation")
            or dict(status="unavailable"),
        )
        for r in rows
    ]
