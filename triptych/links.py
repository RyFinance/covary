"""Persistent cross-market studies with a separate development and replay ledger."""

import json
import secrets
import numpy as np
from discovery_engine import equations as eq
from verification import stress
from verification.equation_audit import audit, forecast_checks
from . import autonomy as a, liquidity, annual, markets, reserve
from dataclasses import replace
from .instances import utc
from .panel import digest

DDL = """
CREATE TABLE IF NOT EXISTS downloads(id INTEGER PRIMARY KEY,at TEXT,name TEXT,requests INTEGER,body_bytes INTEGER);
CREATE TABLE IF NOT EXISTS coverage(sha TEXT PRIMARY KEY, first TEXT, bars INTEGER, quotes INTEGER,
    usable INTEGER, slots INTEGER, sessions INTEGER, bytes INTEGER);
CREATE TABLE IF NOT EXISTS links(
    id INTEGER PRIMARY KEY,created TEXT,trial INTEGER UNIQUE,target TEXT,driver TEXT,
    target_sha TEXT,driver_sha TEXT,seed INTEGER,parent INTEGER,parents TEXT,phase TEXT,
    attempts INTEGER,passed INTEGER,components INTEGER,plan BLOB,checksum TEXT,verdict TEXT,result BLOB,problem TEXT);
CREATE TABLE IF NOT EXISTS forecasts(id INTEGER PRIMARY KEY,record BLOB);
CREATE INDEX IF NOT EXISTS source_pair ON links(target,driver,id);
"""


def measure(db, sha, data, panel):
    cells = sum(
        sum(bool(v) for v in row.split(b",")[1:]) for row in data.raw.splitlines()[1:]
    )
    db.execute(
        "INSERT OR IGNORE INTO coverage VALUES(?,?,?,?,?,?,?,?)",
        (
            sha,
            data.raw.split(b"\n", 2)[1].split(b",")[0].decode(),
            len(panel.times) + 1,
            cells,
            int(np.isfinite(panel.values).sum()),
            panel.values.size,
            len(set(t[:10] for t in panel.times)),
            len(data.raw),
        ),
    )


def initialize(db):
    db.execute(
        "UPDATE links SET phase='interrupted' WHERE phase IN ('training','frozen')"
    )
    for row in db.execute(
        "SELECT sha FROM feeds WHERE sha IS NOT NULL AND sha NOT IN (SELECT sha FROM coverage)"
    ).fetchall():
        measure(db, row[0], a.snapshot(db, row[0]), a.source(db, row[0]))


def coverage(db):
    return [
        dict(r)
        for r in db.execute("""SELECT name,first,end,bars,quotes,usable,slots,sessions,bytes
        FROM feeds JOIN coverage USING(sha) ORDER BY name""")
    ]


def log(db, limit=30, before=None, search=""):
    terms = search.lower().split()[:8]
    where = (
        " AND instr(lower(target||' '||driver||' '||phase||' '||coalesce(verdict,'')||' c'||id),?)>0"
        * len(terms)
    )
    return [
        dict(r)
        for r in db.execute(
            """SELECT id,trial,created,target,driver,parent,phase,attempts,
        passed,components,verdict,problem FROM links WHERE id<?"""
            + where
            + " ORDER BY id DESC LIMIT ?",
            (before if before is not None else 2**63 - 1, *terms, limit),
        )
    ]


def total(db):
    return dict(
        db.execute("""SELECT count(*) studies,coalesce(sum(attempts),0) fits,
    coalesce(sum(passed),0) passed,coalesce(sum(components>1),0) blends,
    coalesce(sum(verdict='research lead'),0) leads,coalesce(sum(phase='done' AND problem IS NOT NULL),0) recovered,coalesce(sum(phase in ('failed','interrupted')),0) errors FROM links""").fetchone()
    )


def screen_detail(contrast, index):
    """Reconstruct the displayed grouped hurdle without altering any saved decision."""
    groups = contrast.get("groups")
    observed = None
    if groups and "lower" in contrast:
        se = np.std(groups, ddof=1) / np.sqrt(len(groups))
        if se > 0:
            observed = float(np.mean(groups) / se)
    return dict(
        index=index,
        required_t=stress.cutoff(index),
        observed_t=observed,
        status=contrast["status"],
    )


def evidence(db, number, verbose=False):
    row = db.execute("SELECT * FROM links WHERE id=?", (number,)).fetchone()
    if not row:
        raise ValueError("Unknown cross-market study")
    data = dict(row)
    raw = data.pop("plan")
    report = data.pop("result")
    data["parents"] = json.loads(data["parents"])
    if raw:
        if digest(raw) != data["checksum"]:
            raise ValueError("Changed cross-market plan")
        plan = a.unpack(raw)
        data["signals"] = []
        for c in plan["selected"]:
            m = plan["tests"][c["index"]]
            data["signals"].append(dict(**c, **m, expression=eq.formula(m["tree"])))
        if not verbose:
            plan.pop("tests")
            plan.pop("challenger", None)
        data["development"] = plan
    if report:
        data["audit"] = a.unpack(report)
    forecast = db.execute(
        "SELECT record FROM forecasts WHERE id=?", (number,)
    ).fetchone()
    if forecast:
        data["forecasts"] = a.unpack(forecast[0])
    ident = data["id"]
    data["screens"] = dict(
        forecasts=[
            screen_detail(f["contrast"], 3 * (ident - 1) + j + 1)
            for j, f in enumerate(data.get("forecasts", []))
            if "contrast" in f
        ],
        portfolio={
            k: screen_detail(data["audit"][k], ident)
            for k in ("cash", "relative")
            if k in data.get("audit", {})
        },
        assumptions="Eight ordered groups, at least ten days each. Mean must clear the index-dependent t(7) hurdle and be positive in both halves. Overlap limits inference. A missed threshold can reflect low power.",
    )
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='reserve_history'"
    ).fetchone():
        data["reserve"] = reserve.history(db, ident)
        if (
            data["reserve"]
            and data["reserve"]["training"]
            and data["reserve"]["training"]["allocation"]
        ):
            from . import pilot

            data["historical_holm"] = pilot.summary(db).get(ident)
    data["limits"] = (
        "Historical research. Overlapping fits, shared factors and execution uncertainty. No causal or trading conclusion."
    )
    return data


def frame(db, row):
    guard = int("fx 1d" in (row["target"], row["driver"]))
    f = eq.join(a.source(db, row["target_sha"]), a.source(db, row["driver_sha"]), guard)
    keys = db.execute("SELECT * FROM link_inputs WHERE id=?", (row["id"],)).fetchone()
    if not keys:
        return f

    def load(key, names):
        if key is None:
            return None
        return liquidity.matrix(liquidity.read(db, key), names, f.times)

    tape = load(keys["target_key"], f.assets)
    drivers = load(keys["driver_key"], f.drivers)
    start = 0
    for q in (tape, drivers):
        if q is None:
            continue
        idx = np.flatnonzero(np.isfinite(q[:, :, 0]).all(axis=1))
        if not len(idx):
            raise ValueError("No joint liquidity coverage")
        start = max(start, int(idx[0]))
    if len(f.times) - start < 640:
        raise ValueError("Insufficient joint liquidity history")
    return replace(
        f,
        times=f.times[start:],
        raw=f.raw[start:],
        external=f.external[start:],
        tape=tape[start:] if tape is not None else None,
        driver_tape=drivers[start:] if drivers is not None else None,
    )


def fit(panel, seed, parents, version=2):
    mid = len(panel.times) // 2
    k = mid * 3 // 4
    plan = eq.search(
        panel.block(0, k), panel.block(k, mid), seed, parents, version=version
    )
    plan.update(
        rows=len(panel.times), guard=panel.guard, version=version, first=panel.times[0]
    )
    return plan


def replay(panel, plan, ident):
    return audit(plan, panel.block(len(panel.times) // 2, None), ident)


def reproduce(db, ident):
    row = evidence(db, ident, True)
    panel = frame(db, row)
    plan = fit(panel, row["seed"], row["parents"], row["development"]["version"])
    if plan != row.get("development") or replay(panel, plan, ident) != row.get("audit"):
        raise ValueError("Cross-market study differs. Original preserved.")
    if row.get("forecasts") != forecast_checks(
        plan, panel.block(len(panel.times) // 2, None), ident
    ):
        raise ValueError("Changed forecast assessment")
    if extra := row.get("reserve"):
        if not extra["training"] or not extra["replay"]:
            raise ValueError("Incomplete calibration study")
        training = reserve.train(
            panel, plan, extra["training"]["allocation"] is not None
        )
        if (
            training != extra["training"]
            or reserve.evaluate(panel.block(len(panel.times) // 2, None), training)
            != extra["replay"]
        ):
            raise ValueError("Changed calibration or allocation study")
    return "Exact match for equations, gates, weights and challenges."


def cycle(db, target, trial=None, seed=None, *, pilot_driver=None, version=4):
    feeds = {
        r["name"]: r["sha"]
        for r in db.execute("SELECT name,sha FROM feeds WHERE sha IS NOT NULL")
    }
    if target not in feeds:
        return
    opts = a.FEEDS[target]
    choices = sorted(
        k
        for k in feeds
        if k != target
        and a.FEEDS[k]["interval"] == opts["interval"]
        and len(set(a.FEEDS[k]["symbols"]) - set(opts["symbols"])) >= 2
    )
    if not choices:
        return
    counts = dict(
        db.execute(
            "SELECT driver,count(*) FROM links WHERE target=? GROUP BY driver",
            (target,),
        )
    )
    driver = min(choices, key=lambda k: counts.get(k, 0))
    if pilot_driver is not None:
        if pilot_driver not in choices:
            raise ValueError("Incompatible driver")
        driver = pilot_driver
    seed = secrets.randbits(63) if seed is None else seed
    ident = db.execute(
        """INSERT INTO links(created,trial,target,driver,target_sha,driver_sha,seed,parents,phase)
        VALUES(?,?,?,?,?,?,?,'[]','training')""",
        (utc(), trial, target, driver, feeds[target], feeds[driver], seed),
    ).lastrowid
    try:
        row = db.execute("SELECT * FROM links WHERE id=?", (ident,)).fetchone()
        keys = (
            liquidity.latest(db, target, feeds[target]),
            liquidity.latest(db, driver, feeds[driver]),
        )
        db.execute("INSERT INTO link_inputs VALUES(?,?,?)", (ident, *keys))
        panel = frame(db, row)
        parents = []
        # Inherit only on identical snapshots. Never read later performance.
        last = db.execute(
            """SELECT id,plan,checksum FROM links WHERE target=? AND driver=? AND target_sha=?
            AND driver_sha=? AND passed=1 AND id<? ORDER BY id DESC LIMIT 1""",
            (target, driver, feeds[target], feeds[driver], ident),
        ).fetchone()
        if (
            not pilot_driver
            and last
            and seed % 4
            and digest(last["plan"]) == last["checksum"]
        ):
            prev = db.execute(
                "SELECT target_key,driver_key FROM link_inputs WHERE id=?",
                (last["id"],),
            ).fetchone()
            if not prev or tuple(prev) != keys:
                last = None
        else:
            last = None
        if last:
            old = a.unpack(last["plan"])
            parents = [old["tests"][m["index"]]["tree"] for m in old["selected"]]
            db.execute(
                "UPDATE links SET parent=?,parents=? WHERE id=?",
                (last["id"], json.dumps(parents), ident),
            )
        plan = fit(panel, seed, parents, version if any(keys) else 2)
        raw = a.pack(plan)
        db.execute(
            """UPDATE links SET phase='frozen',attempts=?,passed=?,components=?,plan=?,checksum=? WHERE id=?""",
            (
                plan["attempted"],
                int(plan["passed"]),
                len(plan["selected"]),
                raw,
                digest(raw),
                ident,
            ),
        )
        annual.register(db, row, plan, panel, markets.now())
        if plan["version"] >= 4:
            reserve.historical(db, row, panel, plan)
        score_forecasts(db, ident, plan, panel)
        result = replay(panel, a.unpack(raw), ident)
        db.execute(
            "UPDATE links SET phase='done',verdict=?,result=? WHERE id=?",
            (result["verdict"], a.pack(result), ident),
        )
    except Exception as exc:
        db.execute(
            "UPDATE links SET phase='failed',problem=? WHERE id=?",
            (str(exc)[:220], ident),
        )
        a.note(db, f"Cross-market #{ident} · {type(exc).__name__} · {str(exc)[:150]}")
    return ident


def recover_serialization(db):
    """Repair only missing audit encodings, preserving error, seed, plan and study ID."""
    pending = db.execute("""SELECT id FROM links WHERE phase='failed' AND plan IS NOT NULL
      AND result IS NULL AND problem='Object of type int64 is not JSON serializable'""").fetchall()
    for r in pending:
        row = evidence(db, r[0], True)
        panel = frame(db, row)
        frozen = row["development"]
        if frozen != fit(panel, row["seed"], row["parents"], frozen["version"]):
            raise ValueError("Refusing to replay a modified plan")
        result = replay(panel, frozen, r[0])
        db.execute(
            "UPDATE links SET phase='done',verdict=?,result=? WHERE id=? AND result IS NULL",
            (result["verdict"], a.pack(result), r[0]),
        )
        a.note(db, f"Recovered serialized audit #{r[0]} from unchanged plan")


def score_forecasts(db, ident, plan, panel):
    checks = forecast_checks(plan, panel.block(len(panel.times) // 2, None), ident)
    db.execute("INSERT INTO forecasts VALUES(?,?)", (ident, a.pack(checks)))


def volume(db):
    intake = coverage(db)
    result = dict(
        db.execute("""SELECT min(at) since,count(*) refreshes,coalesce(sum(requests),0) requests,
        coalesce(sum(body_bytes),0) body_bytes FROM downloads""").fetchone()
    )
    result.update(
        {
            k: sum(row[k] for row in intake)
            for k in ("quotes", "usable", "slots", "bars", "bytes")
        }
    )
    result["symbols"] = len(
        {s for row in intake for s in a.FEEDS[row["name"]]["symbols"]}
    )
    result["saved_bytes"] = db.execute("""SELECT
      coalesce((SELECT sum(length(frozen)) FROM trials),0)+
      coalesce((SELECT sum(length(record)) FROM replays),0)+
      coalesce((SELECT sum(length(record)) FROM checks),0)+
      coalesce((SELECT sum(length(plan)) FROM links),0)+
      coalesce((SELECT sum(length(result)) FROM links),0)+
      coalesce((SELECT sum(length(record)) FROM forecasts),0)""").fetchone()[0]
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='reserve_history'"
    ).fetchone():
        result["saved_bytes"] += db.execute(
            "SELECT coalesce(sum(coalesce(length(training),0)+coalesce(length(report),0)),0) FROM reserve_history"
        ).fetchone()[0]
    result["units"] = (
        "Current normalized CSV bytes, prices and usable return cells across feeds, with overlap. Saved bytes are compressed plan and result blobs across all trials. Network bytes cover response bodies read by metered research downloads since metering began."
    )
    return result
