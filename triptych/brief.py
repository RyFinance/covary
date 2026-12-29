"""Read-only explanations and comparable historical replays for the desk and MCP."""

import json
import sqlite3
import zlib
from datetime import UTC, datetime

import numpy as np

from discovery_engine import explore
from verification import economics

from . import autonomy as engine
from . import links
from .robustness import schedules

DATA_ERRORS = (ValueError, KeyError, IndexError, OSError, sqlite3.Error, zlib.error)

FAMILIES = {
    "drift": "Recent trends",
    "range": "Trading ranges",
    "surprise": "Unexpected moves",
    "alignment": "Trend alignment",
    "volatility": "Changes in volatility",
    "mixed": "Mixed signals",
}
POLICIES = {
    "fade": "Buy the negative signals and short the positive ones when they disagree.",
    "follow": "Buy the positive signals and short the negative ones when they disagree.",
    "agreement": "Follow the signals only when a majority points the same way.",
    "dispersion": "Switch between following and fading signals depending on their agreement.",
}
RISKS = {
    "gross loss": "Lost before costs",
    "cost loss": "Lost the gain at 2 bp",
    "control stronger": "Lower mean at 2 bp",
    "stress failure": "Failed stress test",
    "short sample": "Too little history",
    "unavailable": "No usable replay",
    "exploratory": "Needs testing",
}
RULE = (
    "Daily portfolios only. Every start must be profitable and beat simple reversal at 5 bp. "
    "Require multiple starts, a positive median at 10 bp and a gain after an extra day's delay at 5 bp on the original schedule. "
    "Rank by the weakest 5 bp start. This screen was designed after seeing historical results."
)


def activity(service, now=None):
    now = now or datetime.now(UTC)
    stamp = service.get("heartbeat")
    age = (now - datetime.fromisoformat(stamp)).total_seconds() if stamp else None
    task = service.get("phase") or "Starting research"
    if age is None or age > 180:
        return "Offline", "No recent heartbeat. Saved studies remain available."
    if service["paused"]:
        return "Paused", "New searches are paused. Work in progress may finish."
    if task.startswith("Waiting for next"):
        wait = max(0, int(service["next"] - now.timestamp()))
        return (
            "Running",
            f"Next search in {wait // 60}:{wait % 60:02d}."
            if wait
            else "Waiting for the next search.",
        )
    if "limit" in task.lower() or "retry" in task.lower() or "No data" in task:
        return "Waiting", task
    return "Running", task.replace(
        "frozen · historical replay", "testing fixed rules on later history"
    ).replace("development", "building and screening rules").replace(
        "cross-market regression", "checking relationships across markets"
    )


def summary(db):
    service = dict(db.execute("SELECT * FROM daemon").fetchone())
    status, message = activity(service)
    counts = dict(
        db.execute("""SELECT count(*) trials, count(distinct sha) datasets,
        count(r.id) replays, coalesce(sum(phase in ('failed','interrupted')),0) errors
        FROM trials t LEFT JOIN replays r USING(id)""").fetchone()
    )
    cross = links.total(db)
    plans = [
        dict(r)
        for r in db.execute("""SELECT trial id,'Paper' kind,feed,start,end,status FROM paper
        UNION ALL SELECT id,'Annual',target,start,end,status FROM cohorts ORDER BY start DESC,id DESC""")
    ]
    return {
        "service": service,
        "status": status,
        "message": message,
        "counts": counts,
        "cross": cross,
        "plans": plans,
    }


def library(db):
    results = []
    for row in db.execute("""SELECT t.id,feed,phase,family,objective,recipe,lesson,problem,verdict,grade,created,arm,attempted,eligible,qualified,submitted,
                    risk,r.record FROM trials t LEFT JOIN replays r USING(id)
                    LEFT JOIN checks USING(id) ORDER BY t.id DESC"""):
        item = dict(row)
        terms = json.loads(item.pop("recipe"))["terms"]
        raw = item.pop("record")
        econ = engine.unpack(raw)["economics"] if raw else {}
        net = econ.get("net", {}).get("returns", {})
        item.update(
            symbols="  ·  ".join(t[0] for t in terms),
            terms=terms,
            net=net.get("5"),
            delayed=econ.get("delayed", {}).get("returns", {}).get("5"),
            benchmark=econ.get("control", {}).get("returns", {}).get("5"),
            outcome=RISKS.get(item["risk"], item["phase"].capitalize()),
        )
        results.append(item)
    return results


def inputs(db, ident, panels=None):
    row = db.execute("SELECT sha,frozen FROM trials WHERE id=?", (ident,)).fetchone()
    if not row or not row["frozen"]:
        raise ValueError("No saved rule yet")
    f = engine.unpack(row["frozen"])
    pick = f["strategy"]["winner"]
    if not pick:
        raise ValueError("No complete portfolio on training data")
    if panels is None:
        panels = {}
    if row["sha"] not in panels:
        panels[row["sha"]] = engine.source(db, row["sha"]).block(later=True)
    times, names, x = panels[row["sha"]]
    raw = engine.inputs(f["recipe"], names, x)
    features = explore.compile_panel(f["recipe"], times, names, x)[2]
    return times, raw, features, pick


def challenge(data):
    times, raw, features, pick = data
    gate = schedules(*data)
    if "starts" not in gate:
        return gate
    if len(times[0]) > 10:
        return dict(gate, desk="Intraday study")
    # Keep full signal histories. Move the first rebalance, never the lookbacks.
    weights = economics.positions(features, pick["policy"])
    for s in gate["starts"]:
        i = s["offset"]
        g, c, _, _ = economics.path(times[i:], raw[i:], weights[i:], pick["hold"])
        for cost in (10, 20):
            pnl = g - c * cost / 10000
            s[str(cost)] = float(np.prod(1 + pnl) - 1) if np.all(pnl > -1) else -1.0
    gate["median10"] = float(np.median([s["10"] for s in gate["starts"]]))
    gate["median20"] = float(np.median([s["20"] for s in gate["starts"]]))
    return gate


def shortlist(db, items, cache=None, *, cancelled=None, panels=None):
    cache = cache if cache is not None else {}
    panels = panels if panels is not None else {}
    selected = []
    for item in items:
        if cancelled and cancelled():
            break
        if (
            item["phase"] != "done"
            or not item["feed"].endswith(" 1d")
            or (item["net"] or 0) <= 0
            or (item["delayed"] or 0) <= 0
            or item["benchmark"] is None
            or item["benchmark"] >= item["net"]
        ):
            continue
        key = item["id"]
        if key not in cache:
            try:
                cache[key] = challenge(inputs(db, key, panels))
            except DATA_ERRORS:
                # An unreadable source cannot qualify. Keep the rest of the library usable.
                continue
        gate = cache[key]
        starts = gate.get("starts", [])
        if (
            len(starts) > 1
            and gate["wins"] == len(starts)
            and gate["worst"] > 0
            and gate.get("median10", 0) > 0
        ):
            selected.append(
                dict(
                    item,
                    worst=gate["worst"],
                    median=gate["median"],
                    median10=gate["median10"],
                    starts=len(starts),
                )
            )
    return sorted(selected, key=lambda r: (-r["worst"], r["id"]))


def replay(data, cost=5, delay=1, control="reversal"):
    if control not in ("reversal", "momentum"):
        raise ValueError("Unknown control")
    if cost not in (0, 2, 5, 10, 20) or delay not in (1, 2):
        raise ValueError("Unknown scenario")
    times, raw, features, pick = data
    dates = sorted({t[:10] for t in times})
    result = {"dates": dates, "pick": pick, "cost": cost, "delay": delay}
    for name, values, policy in (
        ("rule", features, pick["policy"]),
        ("benchmark", raw, "fade" if control == "reversal" else "follow"),
    ):
        w = economics.positions(values, policy)
        gross, fees, groups, count = economics.path(times, raw, w, pick["hold"], delay)
        pnl = gross - fees * cost / 10000
        if not np.isfinite(pnl).all() or np.any(pnl <= -1):
            raise ValueError("Incomplete or depleted path")
        eq = np.exp(
            np.cumsum(np.bincount(groups, weights=np.log1p(pnl), minlength=count))
        )
        result[name] = (eq - 1).tolist()
        if name == "rule":
            high = np.maximum.accumulate(np.r_[1.0, eq])[1:]
            result["drawdown"] = float(min(eq / high - 1))
    return result


def question(item):
    names = ", ".join(t[0] for t in item["terms"])
    feature = FAMILIES.get(item["family"], "Market signals").lower()
    if item["objective"] == "structure":
        return f"Do {feature} in {names} move together consistently?"
    return f"Can {feature} in {names} beat simple reversal after costs?"


def verdict(item):
    if item["problem"]:
        return item["problem"]
    if item["phase"] != "done":
        return (
            "This experiment is still in progress."
            if item["phase"] in ("searching", "frozen")
            else item["phase"].capitalize()
        )
    if item["objective"] == "structure":
        outcomes = item["verdict"].split(", ")
        if len(outcomes) > 1:
            n = outcomes.count("consistent")
            return (
                f"{n} of {len(outcomes)} relationships repeated in later history. Shared market moves may explain them."
                if n
                else "None of the relationships repeated reliably in later history."
            )
        return {
            "fragile": "The relationship was sensitive to the test conditions.",
            "no candidates": "No relationship cleared the initial screen.",
            "consistent": "A relationship repeated in later history. It may reflect shared market moves.",
            "insufficient": "There were too few examples to test the relationship.",
            "not_replicated": "The relationship did not repeat in later history.",
        }.get(
            item["verdict"],
            "Relationship checks returned "
            + str(item["verdict"]).replace("_", " ")
            + ".",
        )
    return item["outcome"] + "."
