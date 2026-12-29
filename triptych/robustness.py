"""Schedule sensitivity and time-order controls. Never train on the later block."""

import numpy as np
from discovery_engine import explore
from verification import economics
from verification.statistics import cells, table, effect


def schedules(times, raw, features, pick):
    if not pick:
        return dict(status="unavailable", reason="No fitted portfolio")
    hold = pick["hold"]
    w = economics.positions(features, pick["policy"])
    base = economics.positions(raw, "fade")
    i = np.arange(len(times))
    age = i
    if len(times[0]) > 10:
        days = np.array([t[:10] for t in times])
        age = i - np.maximum.accumulate(
            np.where(np.r_[True, days[1:] != days[:-1]], i, 0)
        )
    paths = []
    for offset in range(hold):
        keep = age >= offset
        ticks = [times[j] for j in i[keep]]

        def net(weights):
            if len(ticks) < 3:
                raise ValueError("Short offset")
            gross, cost, _, _ = economics.path(ticks, raw[keep], weights[keep], hold)
            pnl = gross - 0.0005 * cost
            if not np.isfinite(pnl).all() or min(pnl) <= -1 or not cost.any():
                raise ValueError("Incomplete or inactive offset")
            total = float(np.prod(1 + pnl) - 1)
            if not np.isfinite(total):
                raise ValueError("Nonfinite path")
            return total

        try:
            paths.append(dict(offset=offset, rule=net(w), reversal=net(base)))
        except ValueError as exc:
            return dict(status="unavailable", reason=str(exc), offset=offset)
    rule = np.array([p["rule"] for p in paths])
    wins = sum(p["rule"] > p["reversal"] for p in paths)
    passed = np.median(rule) > 0 and wins > hold / 2
    return dict(
        status="screen passed" if passed else "schedule fragile",
        wins=wins,
        profitable=int(sum(rule > 0)),
        median=float(np.median(rule)),
        worst=float(min(rule)),
        starts=paths,
        scope="5 bp per turnover. Overlapping histories, no fill evidence.",
    )


def order_control(panel, recipe, search, record, draws=49):
    """Shuffle synchronized complete rows within day, or across daily sessions."""
    if not search["candidates"]:
        return {}
    times, names, x = panel.block(later=True)
    groups = np.array_split(np.arange(record["embargo"], len(times)), 8)
    days = np.array([t[:10] for t in times])
    clean = np.isfinite(x).all(axis=1)
    slots = (
        [np.flatnonzero(clean)]
        if len(times[0]) == 10
        else [np.flatnonzero(clean & (days == d)) for d in np.unique(days)]
    )
    slots = [s for s in slots if len(s) > 1]
    if not slots:
        return {}

    def values(data):
        _, labels, z = explore.compile_panel(recipe, times, names, data)
        for c in search["candidates"]:
            vals = [
                effect(table(cells(c["spec"]["events"], labels, z[g]))) for g in groups
            ]
            if all(v is not None and np.isfinite(v) for v in vals):
                yield c["id"], float(np.mean(vals))

    actual = dict(values(x))
    rng = np.random.default_rng(3721)
    sims = {k: [] for k in actual}
    for _ in range(draws):
        tmp = x.copy()
        for ix in slots:
            tmp[ix] = x[rng.permutation(ix)]
        for k, v in values(tmp):
            if k in sims:
                sims[k].append(v)
    return {
        k: dict(
            observed=v,
            usable=len(sims[k]),
            draws=draws,
            as_extreme=sum(abs(s) >= abs(v) for s in sims[k]),
        )
        for k, v in actual.items()
    }
