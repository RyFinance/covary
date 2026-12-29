"""Local discovery service. Search policy never reads the replay table."""

import argparse
import csv
import io
from contextlib import closing
from datetime import timedelta
import fcntl
import json
import os
import secrets
import shutil
import sqlite3
import time
import zlib

import verification
from verification import economics, stress
from discovery_engine import explore
from . import markets, paper, history_depth, liquidity, annual, reserve
from .instances import ROOT, utc
from .panel import Input, digest, parse
from .web import contents, directory

LABEL = "org.triptych.discovery"
FILE = ".discovery.sqlite"
PERIOD = 90
FEEDS = {}
for basket, iv, days in [
    ("sectors", "1d", 3650),
    ("fx", "1d", 3650),
    ("stocks", "5m", 60),
    ("macro", "5m", 50),
    ("index", "5m", 45),
    ("stocks", "15m", 180),
    ("sectors", "1m", 12),
    ("stocks", "1m", 12),
    ("index", "15m", 150),
    ("index", "1m", 12),
    ("macro", "1d", 3650),
    ("stocks", "1d", 3650),
    ("countries", "1d", 3650),
    ("rates", "1d", 3650),
    ("industries", "1d", 3650),
    ("styles", "1d", 3650),
    ("resources", "1d", 3650),
]:
    _, asset, symbols = markets.PRESETS.get(basket, ("", "stocks", "SPY QQQ DIA IWM"))
    FEEDS[f"{basket} {iv}"] = dict(
        provider="massive" if basket == "index" and iv == "5m" else "lse",
        asset=asset,
        symbols=symbols.split(),
        interval=iv,
        days=days,
    )

DDL = """
CREATE TABLE IF NOT EXISTS daemon(id INTEGER PRIMARY KEY,paused INTEGER DEFAULT 0,pid INTEGER,heartbeat TEXT,phase TEXT,next REAL DEFAULT 0);
INSERT OR IGNORE INTO daemon(id,phase) VALUES(1,'not started');
CREATE TABLE IF NOT EXISTS feeds(name TEXT PRIMARY KEY,sha TEXT,end TEXT,due REAL DEFAULT 0,error TEXT);
CREATE TABLE IF NOT EXISTS panels(sha TEXT PRIMARY KEY,meta TEXT,raw BLOB);
CREATE TABLE IF NOT EXISTS trials(
 id INTEGER PRIMARY KEY,created TEXT,feed TEXT,sha TEXT,key TEXT,recipe TEXT,objective TEXT,arm TEXT,family TEXT,
 phase TEXT,attempted INTEGER,eligible INTEGER,qualified INTEGER,submitted INTEGER,win INTEGER,lesson TEXT,
 coaching TEXT,frozen BLOB,problem TEXT,UNIQUE(feed,key));
CREATE INDEX IF NOT EXISTS training ON trials(objective,family,win);
CREATE TABLE IF NOT EXISTS replays(id INTEGER PRIMARY KEY,verdict TEXT,risk TEXT,record BLOB);
CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY,grade TEXT,record BLOB);
CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY,at TEXT,message TEXT);
"""


def pack(obj):
    return zlib.compress(
        json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    )


def unpack(blob):
    return json.loads(zlib.decompress(blob))


def connect(root=ROOT, read=False):
    path = (root / FILE).absolute()
    db = sqlite3.connect(
        path.as_uri() + ("?mode=ro" if read else ""),
        uri=True,
        isolation_level=None,
        timeout=8,
    )
    db.row_factory = sqlite3.Row
    if not read:
        db.execute("PRAGMA journal_mode=WAL")
        from . import links

        db.executescript(DDL + links.DDL + liquidity.DDL + annual.DDL + reserve.DDL)
        from . import model_tests

        db.execute(model_tests.SCHEMA)
        db.execute(paper.SCHEMA)
        db.executemany(
            "INSERT OR IGNORE INTO feeds(name) VALUES(?)", [(k,) for k in FEEDS]
        )
    return db


def note(db, msg):
    db.execute("INSERT INTO activity(at,message) VALUES(?,?)", (utc(), msg))


def state(db, msg, after=0):
    db.execute(
        "UPDATE daemon SET heartbeat=?,pid=?,phase=?,next=? WHERE id=1",
        (utc(), os.getpid(), msg, time.time() + after),
    )


def paused(db):
    return bool(db.execute("SELECT paused FROM daemon").fetchone()[0])


def matches(name, source):
    opts = source["market"]
    expected = FEEDS[name]
    return (
        all(opts.get(k) == expected[k] for k in ("symbols", "provider", "asset"))
        and opts.get("interval", "1d") == expected["interval"]
    )


def sessions(data):
    """Normalize before computing returns. Preserve the provider snapshot separately."""
    import exchange_calendars as xc

    rows = csv.reader(io.StringIO(data.raw.decode("utf-8-sig")))
    header = next(rows)
    quotes = {r[0]: r[1:] for r in rows}
    calendar = xc.get_calendar("XNYS")
    days = [
        d.strftime("%Y-%m-%d")
        for d in calendar.sessions_in_range(min(quotes), max(quotes))
    ]
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(header)
    for day in days:
        out.writerow([day, *quotes.get(day, [""] * (len(header) - 1))])
    raw = buf.getvalue().encode()
    meta = dict(
        data.source,
        calendar="XNYS sessions, no fills",
        provider_sha256=digest(data.raw),
        sha256=digest(raw),
        excluded_dates=sorted(set(quotes) - set(days)),
        missing_dates=sorted(set(days) - set(quotes)),
    )
    return Input(raw, data.units, data.kind, meta)


def archive(db, data):
    db.execute(
        "INSERT OR IGNORE INTO panels VALUES(?,?,?)",
        (digest(data.raw), json.dumps(data.source), zlib.compress(data.raw)),
    )


def store_panel(db, name, data, *, deeper=False):
    if (
        data.kind != "historical"
        or data.units != "prices"
        or not matches(name, data.source)
    ):
        raise ValueError("Unapproved source or universe")
    panel = parse(data, max_rows=100000)
    sha = digest(data.raw)
    if (
        panel.names != FEEDS[name]["symbols"]
        or sha != data.source["sha256"]
        or len(panel.times) < 1000
    ):
        raise ValueError("Invalid panel, hash, length or symbols")
    prev = db.execute("SELECT end,sha FROM feeds WHERE name=?", (name,)).fetchone()
    original = sha
    if FEEDS[name]["asset"] == "stocks" and FEEDS[name]["interval"] == "1d":
        provider = data
        data = sessions(provider)
        panel = parse(data, max_rows=100000)
        sha = digest(data.raw)
        if prev["sha"] != sha:
            archive(db, provider)
    last = panel.times[-1]
    if (
        prev["end"]
        and (last < prev["end"] or (last == prev["end"] and not deeper))
        and not (prev["sha"] == original and sha != original)
    ):
        return False
    from . import links

    archive(db, data)
    links.measure(db, sha, data, panel)
    db.execute(
        "UPDATE feeds SET sha=?,end=?,error=NULL WHERE name=?", (sha, last, name)
    )
    note(db, f"Indexed {name} through {last} · {len(panel.times):,} returns")
    return True


def seed(db, root):
    for name, sha in db.execute(
        "SELECT name,sha FROM feeds WHERE sha IS NOT NULL"
    ).fetchall():
        if FEEDS[name]["asset"] == "stocks" and FEEDS[name]["interval"] == "1d":
            meta, raw = db.execute(
                "SELECT meta,raw FROM panels WHERE sha=?", (sha,)
            ).fetchone()
            if "provider_sha256" not in json.loads(meta):
                store_panel(
                    db,
                    name,
                    Input(
                        zlib.decompress(raw), "prices", "historical", json.loads(meta)
                    ),
                )

    for f in sorted(root.glob("*/manifest.json")):
        try:
            m = json.loads(f.read_bytes())
            if m["kind"] != "historical" or "market" not in m["source"]:
                continue
            for name in FEEDS:
                if matches(name, m["source"]):
                    raw = contents(directory(root, f.parent.name))["input.csv"]
                    store_panel(
                        db, name, Input(raw, m["units"], m["kind"], m["source"])
                    )
        except (OSError, ValueError, KeyError, TypeError):
            note(db, f"Skipped malformed run {f.parent.name}")


def refresh(db):
    # Claim the next slot before requesting data. At most one basket per 15 minutes.
    now = time.time()
    if db.execute("SELECT max(due) FROM feeds").fetchone()[0] > now + 86400 - 900:
        return
    row = db.execute(
        "SELECT * FROM feeds WHERE due<=? ORDER BY sha IS NOT NULL,due,rowid LIMIT 1",
        (now,),
    ).fetchone()
    if not row:
        return
    name = row["name"]
    db.execute("UPDATE feeds SET due=? WHERE name=?", (now + 86400, name))
    opts = FEEDS[name].copy()
    if opts["interval"] == "1d":
        opts["start"] = (
            markets.now().date() - timedelta(days=opts.pop("days"))
        ).isoformat()

    def progress(msg):
        if paused(db):
            raise InterruptedError("Paused during refresh")
        state(db, msg)

    with markets.traffic() as stats, liquidity.capture() as bars:
        try:
            complete = fetch_history(db, opts, row, name, progress)
            # A failed multi-symbol request may leave a partial capture. Never
            # let it occupy the immutable first observation for an entire feed.
            if complete and opts["asset"] == "stocks":
                liquidity.sample_quotes(db, name, bars)
                liquidity.store(db, name, bars)
                annual.record(db, name, bars, markets.now())
        finally:
            db.execute(
                "INSERT INTO downloads(at,name,requests,body_bytes) VALUES(?,?,?,?)",
                (utc(), name, stats["requests"], stats["body_bytes"]),
            )


def fetch_history(db, opts, row, name, progress):
    try:
        data = markets.fetch(opts, progress)
        intraday = opts.get("interval") != "1d"
        if intraday and row["sha"]:
            previous = snapshot(db, row["sha"])
            if data.raw != previous.raw:
                try:
                    merged = history_depth.combine(previous, data)
                except ValueError as exc:
                    note(db, f"{name} · depth reset · {exc}")
                else:
                    archive(db, data)
                    data = merged
        if not store_panel(db, name, data):
            note(db, f"{name} · no new completed bar")
        if intraday and not paused(db):
            try:
                deepen(db, name, progress)
            except (ValueError, InterruptedError) as exc:
                note(db, f"{name} · backfill skipped · {exc}")
        db.execute("UPDATE feeds SET error=NULL WHERE name=?", (name,))
        return True
    except Exception as exc:
        msg = str(exc)[:240] if isinstance(exc, ValueError) else type(exc).__name__
        db.execute("UPDATE feeds SET error=? WHERE name=?", (msg, name))
        note(db, f"{name} · refresh failed · {msg}")
        return False


def snapshot(db, sha):
    r = db.execute("SELECT meta,raw FROM panels WHERE sha=?", (sha,)).fetchone()
    raw = zlib.decompress(r["raw"])
    if digest(raw) != sha:
        raise ValueError("Stored input checksum mismatch")
    return Input(raw, "prices", "historical", json.loads(r["meta"]))


def source(db, sha):
    return parse(snapshot(db, sha), max_rows=100000)


def deepen(db, name, progress):
    sha = db.execute("SELECT sha FROM feeds WHERE name=?", (name,)).fetchone()[0]
    data = snapshot(db, sha)
    older = history_depth.extend(data, progress)
    if older is None:
        return False
    merged = history_depth.combine(older, data)
    if merged.raw == data.raw:
        raise ValueError("No additional shared coverage")
    archive(db, older)
    return store_panel(db, name, merged, deeper=True)


def propose(db, feed, objective, seed_value):
    memory = {}
    parents = {}
    for r in db.execute(
        "SELECT family,sum(win) AS wins,count(*) AS n FROM trials WHERE objective=? AND win IS NOT NULL GROUP BY family",
        (objective,),
    ):
        memory[r["family"]] = (r["wins"], r["n"] - r["wins"])
    for r in db.execute(
        "SELECT id,family,recipe FROM trials WHERE feed=? AND objective=? AND win=1 ORDER BY id DESC LIMIT 30",
        (feed, objective),
    ):
        parents.setdefault(r["family"], []).append(
            (r["id"], json.loads(r["recipe"])["terms"])
        )

    def seen(key):
        return db.execute(
            "SELECT 1 FROM trials WHERE feed=? AND key=?", (feed, key)
        ).fetchone()

    recipe = explore.propose(FEEDS[feed]["symbols"], seed_value, memory, parents, seen)
    return dict(recipe, seed=seed_value)


def inputs(recipe, names, x):
    return x[:, [names.index(t[0]) for t in recipe["terms"]]]


def develop(panel, recipe, objective, source_name, *, schedule_gate=True):
    times, names, x = panel.block()
    train, report, lesson = explore.develop(recipe, times, names, x)
    plan = verification.freeze(
        report,
        *train,
        provenance=dict(
            kind="historical", source=source_name + " · transformed event features"
        ),
    )
    cut = len(train[0])
    raw = inputs(recipe, names, x)
    strategy = economics.fit(train[0], raw[:cut], train[2])
    probe = explore.compile_panel(recipe, times[cut:], names, x[cut:])
    audit = economics.evaluate(strategy, probe[0], raw[cut:], probe[2])
    if objective == "structure":
        win, reason = lesson["win"], lesson["reason"]
    else:
        win = audit["status"] in ("short sample", "exploratory")
        reason = "net gain vs control" if win else audit["status"]
        if schedule_gate:
            from .robustness import schedules

            gate = schedules(probe[0], raw[cut:], probe[2], strategy["winner"])
            audit["schedule"] = gate
            if win and gate["status"] != "screen passed":
                win, reason = False, gate["status"]
    return dict(recipe=recipe, plan=plan, strategy=strategy), dict(
        structure=lesson, economics=audit, win=win, reason=reason
    )


def judge(panel, frozen):
    times, names, x = panel.block(later=True)
    recipe = frozen["recipe"]
    block = explore.compile_panel(recipe, times, names, x)
    ev = verification.evaluate(frozen["plan"], *block)
    risk = economics.evaluate(
        frozen["strategy"], times, inputs(recipe, names, x), block[2]
    )
    return dict(association=ev, economics=risk)


def sensitivity(ident, panel, frozen, replay):
    times, names, x = panel.block(later=True)
    recipe = frozen["recipe"]
    features = explore.compile_panel(recipe, times, names, x)[2]
    return dict(
        portfolio=stress.portfolio(
            ident,
            times,
            inputs(recipe, names, x),
            features,
            frozen["strategy"],
            replay["economics"],
        ),
        association=stress.association(
            ident, panel, frozen, replay["association"], explore.compile_panel
        ),
    )


def record_check(db, ident, check):
    db.execute(
        "INSERT INTO checks VALUES(?,?,?)",
        (ident, check["portfolio"]["status"], pack(check)),
    )


def recover_checks(db):
    # Recover a crash after base replay publication and add the stress record for older trials.
    pending = db.execute("""SELECT t.id,t.sha,t.frozen,r.record FROM trials t JOIN replays r USING(id)
        LEFT JOIN checks c USING(id) WHERE c.id IS NULL ORDER BY t.id""").fetchall()
    for r in pending:
        if paused(db):
            return
        try:
            result = sensitivity(
                r["id"], source(db, r["sha"]), unpack(r["frozen"]), unpack(r["record"])
            )
            record_check(db, r["id"], result)
        except Exception as exc:
            note(db, f"Stress check failed · #{r['id']} · {type(exc).__name__}")


def cycle(db, seed_value=None):
    # Balanced coverage by feed and objective, independent of evaluation outcomes.
    row = db.execute("""SELECT f.name,f.sha,count(t.id) n FROM feeds f
    LEFT JOIN trials t ON f.name=t.feed WHERE f.sha IS NOT NULL GROUP BY f.name ORDER BY n,f.rowid LIMIT 1""").fetchone()
    if not row:
        return
    feed, sha, n = row
    objective = ("structure", "economics")[n % 2]
    recipe = propose(
        db, feed, objective, secrets.randbits(63) if seed_value is None else seed_value
    )
    ident = db.execute(
        """INSERT INTO trials(created,feed,sha,key,recipe,objective,arm,family,phase)
    VALUES(?,?,?,?,?,?,?,?,'searching')""",
        (
            utc(),
            feed,
            sha,
            recipe["key"],
            json.dumps(recipe),
            objective,
            recipe["arm"],
            recipe["family"],
        ),
    ).lastrowid
    state(db, f"#{ident} · {feed} · {recipe['family']} · development")
    try:
        panel = source(db, sha)
        frozen, coaching = develop(panel, recipe, objective, feed)
        report = frozen["plan"]["report"]
        # Commit ALL policy feedback before opening replay. No replay fields are joined into learning.
        db.execute(
            """UPDATE trials SET phase='frozen',attempted=?,eligible=?,qualified=?,submitted=?,win=?,lesson=?,coaching=?,frozen=? WHERE id=?""",
            (
                report["attempted"],
                report["eligible"],
                report["qualifying"],
                len(report["candidates"]),
                int(coaching["win"]),
                coaching["reason"],
                json.dumps(coaching),
                pack(frozen),
                ident,
            ),
        )
        if objective == "economics":
            paper.register(db, ident, feed, frozen, coaching, markets.now())
        state(db, f"#{ident} · {feed} · frozen · historical replay")
        result = judge(
            panel,
            unpack(
                db.execute("SELECT frozen FROM trials WHERE id=?", (ident,)).fetchone()[
                    0
                ]
            ),
        )
        statuses = [v["status"] for v in result["association"]["verdicts"]]
        db.execute(
            "INSERT INTO replays VALUES(?,?,?,?)",
            (
                ident,
                ", ".join(statuses) or "no candidates",
                result["economics"]["status"],
                pack(result),
            ),
        )
        record_check(db, ident, sensitivity(ident, panel, frozen, result))
        db.execute("UPDATE trials SET phase='done' WHERE id=?", (ident,))
    except Exception as exc:
        db.execute(
            "UPDATE trials SET phase='failed',problem=? WHERE id=?",
            (str(exc)[:320], ident),
        )
        note(db, f"#{ident} · {type(exc).__name__} · {str(exc)[:180]}")
    return ident


def reproduce(db, ident):
    row = db.execute(
        "SELECT * FROM trials JOIN replays USING(id) WHERE id=?", (ident,)
    ).fetchone()
    if not row:
        raise ValueError("No completed trial")
    panel = source(db, row["sha"])
    frozen, coaching = develop(
        panel,
        json.loads(row["recipe"]),
        row["objective"],
        row["feed"],
        schedule_gate="schedule" in json.loads(row["coaching"])["economics"],
    )
    if (
        frozen != unpack(row["frozen"])
        or coaching != json.loads(row["coaching"])
        or judge(panel, frozen) != unpack(row["record"])
    ):
        raise ValueError("Reproduction differs. Original preserved.")
    check = db.execute("SELECT record FROM checks WHERE id=?", (ident,)).fetchone()
    if not check or sensitivity(ident, panel, frozen, unpack(row["record"])) != unpack(
        check[0]
    ):
        raise ValueError("Stress record missing or changed")
    return "Exact match for search, feedback, frozen rules and later diagnostics."


def search_delay(root, ident):
    """Skip only the successful local batch cooldown during a timed run."""
    if not ident:
        return PERIOD
    try:
        until = int((root / ".fast-until").read_text(encoding="ascii"))
    except (OSError, ValueError):
        until = 0
    if time.time() < until:
        return 0
    return 3 if ident <= 48 else PERIOD


def serve(root=ROOT):
    root.mkdir(exist_ok=True, parents=True)
    with (root / ".discovery.lock").open("a") as lock, closing(connect(root)) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db.execute(
            "UPDATE trials SET phase='done' WHERE phase='frozen' AND id IN (SELECT id FROM replays)"
        )
        db.execute(
            "UPDATE trials SET phase='interrupted' WHERE phase IN ('searching','frozen')"
        )
        state(db, "Starting research")
        if not paused(db):
            seed(db, root)
        recover_checks(db)
        from . import links

        links.initialize(db)
        from . import pension

        history_worker = None
        note(db, "Service started")
        while True:
            delay = PERIOD
            try:
                if paused(db):
                    state(db, "Paused")
                    time.sleep(4)
                    continue
                if (
                    shutil.disk_usage(root).free < 3 * 1024**3
                    or (root / FILE).stat().st_size >= 2 * 1024**3
                ):
                    state(db, "Storage limit · research suspended")
                    time.sleep(60)
                    continue
                refresh(db)
                if paused(db):
                    continue
                paper.settle(db, markets.now(), source)
                annual.settle(db, markets.now())
                reserve.settle(db, markets.now())
                try:
                    history_worker = pension.schedule(root, history_worker)
                except (OSError, KeyError, ValueError) as exc:
                    note(db, "Long-history refresh unavailable · " + type(exc).__name__)
                ident = cycle(db)
                if ident and not paused(db):
                    target = db.execute(
                        "SELECT feed FROM trials WHERE id=?", (ident,)
                    ).fetchone()[0]
                    state(db, f"#{ident} · {target} · cross-market regression")
                    links.cycle(db, target, trial=ident)
                # One current snapshot per daily market and horizon, independent of the trial policy.
                from . import model_tests

                if not paused(db) and (job := model_tests.next_job(db)):
                    state(db, f"Model test · {job[0]} · {job[2]} sessions")
                    model_tests.run_one(db)
                delay = search_delay(root, ident)
                msg = (
                    "Waiting for next search"
                    if ident
                    else "No data · waiting for next refresh"
                )
            except Exception as exc:
                msg = f"Retrying · {type(exc).__name__}"
                note(db, msg + " · " + str(exc)[:200])
            state(db, msg, delay)
            end = time.monotonic() + delay
            while time.monotonic() < end and not paused(db):
                time.sleep(min(3, max(0, end - time.monotonic())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["serve", "check", "check-link", "pause", "resume"]
    )
    parser.add_argument("number", type=int, nargs="?")
    args = parser.parse_args()
    if args.command == "serve":
        os.nice(8)
        serve()
    else:
        with closing(connect(read=args.command in ("check", "check-link"))) as db:
            if args.command == "check-link":
                from triptych import links

                print(links.reproduce(db, args.number))
            elif args.command == "check":
                print(reproduce(db, args.number))
            else:
                db.execute(
                    "UPDATE daemon SET paused=?", (int(args.command == "pause"),)
                )
