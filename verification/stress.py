"""Post hoc portfolio and association checks. No feedback into proposal selection."""

from functools import lru_cache
from math import sqrt
import numpy as np

from . import economics
from .statistics import critical, tail, cells, effect, table


@lru_cache(maxsize=256)
def cutoff(index):
    if type(index) is not int or index < 1:
        raise ValueError("Expected a positive trial number")
    return critical(0.05 / (2 * index * (index + 1)))


def contrast(daily, index):
    parts = np.array_split(daily, 8)
    if min(map(len, parts)) < 10:
        return dict(status="too few days")
    means = [float(p.mean()) for p in parts]
    center = float(np.mean(means))
    se = float(np.std(means, ddof=1) / sqrt(8))
    if se < 1e-14:
        return dict(status="constant", groups=means)
    bound = center - cutoff(index) * se
    passed = bound > 0 and sum(means[:4]) > 0 and sum(means[4:]) > 0
    return dict(
        status="positive" if passed else "inconclusive",
        groups=means,
        mean=center,
        lower=bound,
        p_sensitivity=min(1.0, tail(center / se) * 2 * index * (index + 1)),
    )


def portfolio(index, times, raw, features, plan, screen):
    if not plan["winner"] or "net" not in screen:
        return dict(status="unavailable")
    pick = plan["winner"]

    def daily(policy, signals):
        g, c, dates, n = economics.path(
            times, raw, economics.positions(signals, policy), pick["hold"]
        )
        return np.expm1(
            np.bincount(dates, weights=np.log1p(g - 0.0005 * c), minlength=n)
        )

    y = daily(pick["policy"], features)
    benchmark = daily("fade", raw)
    cash = contrast(y, index)
    relative = contrast(y - benchmark, index)
    ok = (
        screen["status"] == "exploratory"
        and cash["status"] == relative["status"] == "positive"
    )
    return dict(
        status="research lead" if ok else "unproven", cash=cash, reversal=relative
    )


def residual_effect(events, labels, x):
    counts = table(cells(events, labels, x))
    return float(effect(counts)) if counts.min() >= 5 else None


def association(index, panel, frozen, replay, compile_panel):
    r = frozen["recipe"]
    targets = [panel.names.index(term[0]) for term in r["terms"]]
    other = sorted(set(range(len(panel.names))) - set(targets))
    audit = []
    for v in replay["verdicts"]:
        p = v["p_adjusted"]
        audit.append(
            dict(
                id=v["id"],
                p_sensitivity=min(1.0, p * index * (index + 1))
                if p is not None
                else None,
                residual=None,
                raw=None,
                peers=[panel.names[i] for i in other],
            )
        )
    if not audit or not other:
        return audit
    cut = frozen["plan"]["train_rows"]
    x = panel.values
    factor = x[:, other].mean(axis=1)
    residual = x[panel.split :].copy()
    for i in targets:
        valid = np.isfinite(factor[:cut]) & np.isfinite(x[:cut, i])
        if valid.sum() < 100 or np.std(factor[:cut][valid]) < 1e-12:
            return audit
        beta, offset = np.polyfit(factor[:cut][valid], x[:cut, i][valid], 1)
        residual[:, i] -= offset + factor[panel.split :] * beta
    times, names, later = panel.block(later=True)
    _, labels, orig = compile_panel(r, times, names, later)
    _, _, clean = compile_panel(r, times, names, residual)
    valid = np.isfinite(orig) & np.isfinite(clean)
    skip = replay["embargo"]
    specs = {
        a["id"]: a["spec"]["events"] for a in frozen["plan"]["report"]["candidates"]
    }
    for row in audit:
        for k, z in (("raw", orig), ("residual", clean)):
            row[k] = residual_effect(
                specs[row["id"]], labels, np.where(valid, z, np.nan)[skip:]
            )
    return audit
