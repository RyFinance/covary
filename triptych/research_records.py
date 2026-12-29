"""Read-only research library shared by the desktop and MCP adapters."""

from datetime import datetime
import json

from verification import economics
from . import autonomy as engine
from . import annual, liquidity, markets, links, reserve


def status(db):
    service = dict(db.execute("SELECT * FROM daemon").fetchone())
    stamp = service["heartbeat"]
    service["fresh"] = bool(
        stamp and (markets.now() - datetime.fromisoformat(stamp)).total_seconds() < 180
    )
    counts = dict(
        db.execute("""SELECT count(*) AS batches,sum(attempted) AS interactions,
        12*count(win) AS portfolios,sum(submitted) AS submissions,
        sum(phase='failed' OR phase='interrupted') AS errors FROM trials""").fetchone()
    )

    def rows(sql):
        return [dict(r) for r in db.execute(sql)]

    # The read-only client can start before the service migrates an older library.
    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    return dict(
        service=service,
        cross_market=links.total(db),
        intake=links.coverage(db),
        volume=links.volume(db),
        annual=annual.status(db) if "cohorts" in tables else [],
        family=reserve.status(db) if "reserve_family" in tables else None,
        allocations=reserve.recent(db) if "reserve_history" in tables else [],
        liquidity=liquidity.summary(db) if "tape" in tables else [],
        quote_access=rows("SELECT at,state,next FROM quote_access")
        if "quote_access" in tables
        else [],
        counts=counts,
        feeds=rows("SELECT name,end,due,error FROM feeds ORDER BY rowid"),
        learning=rows("""SELECT objective,family,arm,count(*) AS n,sum(win) AS wins FROM trials WHERE win IS NOT NULL
            GROUP BY objective,family,arm ORDER BY objective,family,arm"""),
        losses=rows(
            "SELECT objective,lesson,count(*) n FROM trials WHERE win=0 GROUP BY objective,lesson ORDER BY n DESC"
        ),
        stress=rows("SELECT grade,count(*) n FROM checks GROUP BY grade"),
        risk=rows("SELECT risk,count(*) n FROM replays GROUP BY risk ORDER BY n DESC"),
        paper=rows(
            "SELECT trial,feed,start,end,status,result FROM paper ORDER BY id DESC LIMIT 100"
        ),
        activity=rows("SELECT at,message FROM activity ORDER BY id DESC LIMIT 30"),
        limits="Historical replay only. Development scores train the search policy. Overlapping adaptive tests do not establish a trading edge. Future windows are locally registered diagnostics.",
    )


def recent(db, limit=100, before=None, search=""):
    query = "SELECT id,created,feed,objective,arm,family,recipe,lesson,phase,submitted,verdict,risk,grade FROM trials LEFT JOIN replays USING(id) LEFT JOIN checks USING(id) WHERE id<?"
    params = [before if before is not None else 2**63 - 1]
    for word in search.split()[:8]:
        query += " AND instr(lower(feed||' '||objective||' '||arm||' '||recipe||' '||coalesce(lesson,'')||' '||coalesce(verdict,'')||' '||coalesce(risk,'')||' '||coalesce(grade,'')||' '||phase),?)>0"
        params.append(word.lower())
    records = []
    for r in db.execute(query + " ORDER BY id DESC LIMIT ?", [*params, limit]):
        row = dict(r)
        row["terms"] = json.loads(row.pop("recipe"))["terms"]
        records.append(row)
    return records


def evidence(db, ident):
    return read_trial(db, ident)[0]


def follow_control(panel, recipe):
    """Post hoc diagnostic only. Never used for scoring or future registration."""
    times, names, x = panel.block(later=True)
    raw = engine.inputs(recipe, names, x)
    try:
        result = economics.metrics(
            economics.path(times, raw, economics.positions(raw, "follow"), 1)
        )
    except ValueError as exc:
        return dict(status="unavailable", reason=str(exc))
    return dict(status="post hoc", policy="follow", hold=1, net=result)


def read_trial(db, ident):
    panel = None
    r = db.execute(
        """SELECT t.*,r.record,p.meta FROM trials t JOIN panels p ON t.sha=p.sha
        LEFT JOIN replays r ON r.id=t.id WHERE t.id=?""",
        (ident,),
    ).fetchone()
    if not r:
        raise ValueError("Unknown research trial")
    data = dict(r)
    for field in ("recipe", "coaching", "meta"):
        if data[field]:
            data[field] = json.loads(data[field])
    frozen = data.pop("frozen")
    record = data.pop("record")
    if frozen:
        f = engine.unpack(frozen)
        plan = f["plan"]
        data.update(
            plan_id=plan["plan_id"],
            search=plan["report"],
            train_end=plan["train_end"],
            strategy=f["strategy"],
        )
    if record:
        data.update(engine.unpack(record))
        if "net" in data["economics"]:
            panel = engine.source(db, data["sha"])
            data["simple_control"] = follow_control(panel, data["recipe"])
            from .robustness import schedules

            t, n, x = panel.block(later=True)
            z = engine.explore.compile_panel(data["recipe"], t, n, x)[2]
            data["schedule"] = schedules(
                t, engine.inputs(data["recipe"], n, x), z, data["strategy"]["winner"]
            )
        if data["search"]["candidates"]:
            from .robustness import order_control

            data["time_shuffle"] = order_control(
                panel or engine.source(db, data["sha"]),
                data["recipe"],
                data["search"],
                data["association"],
            )
        check = db.execute("SELECT record FROM checks WHERE id=?", (ident,)).fetchone()
        data["sensitivity"] = (
            engine.unpack(check[0])
            if check
            else engine.sensitivity(
                ident, engine.source(db, data["sha"]), f, engine.unpack(record)
            )
        )
    data["limits"] = (
        "Development feedback is separate from historical replay. No cross-search guarantee. Portfolio results are cost scenarios, not fills. No edge is confirmed."
    )
    return data, panel
