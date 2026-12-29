"""Compare precommitted probabilities on paired, non-overlapping later outcomes."""

from math import isqrt, sqrt
import numpy as np
from .statistics import tail, critical

GROUPS = 8


def start_at(n):
    return isqrt(n)


def groups(times, indices):
    """Avoid splitting UTC days at group boundaries. Never re-balance on losses."""
    days = np.array([t[:10] for t in times])
    distinct, which = np.unique(days, return_inverse=True)
    return [
        np.flatnonzero(np.isin(which[indices], g))
        for g in np.array_split(np.arange(len(distinct)), GROUPS)
    ]


def gain(deltas, parts, family):
    means = [float(deltas[part].mean()) if len(part) else None for part in parts]
    stats = dict(
        groups=means,
        mean=None,
        interval=None,
        p_adjusted=None,
        positive=sum(v is not None and v > 0 for v in means),
    )
    if min(map(len, parts)) < 10:
        return stats
    center = float(np.mean(means))
    se = float(np.std(means, ddof=1) / sqrt(GROUPS))
    stats["mean"] = center
    if se <= 1e-14:
        return stats
    width = se * critical(0.05 / family)
    stats.update(
        interval=[center - width, center + width],
        p_adjusted=min(1.0, family * tail(center / se)),
    )
    return stats


def outcomes(job, times, returns, origins):
    """Origins are relative to the later block. Never compare different target rows."""
    h = job["horizon"]
    if (
        not len(origins)
        or origins[0] < start_at(len(times))
        or origins[-1] + h >= len(times)
        or (np.diff(origins) < h).any()
    ):
        raise ValueError("Unpurged, overlapping or invalid forecast windows")
    realized = np.ones(len(origins))
    for offset in range(1, h + 1):
        realized *= 1 + returns[origins + offset]
    realized -= 1
    ok = np.isfinite(returns[origins]) & np.isfinite(realized)
    y = (
        (realized > 0)
        if job["goal"] == "direction"
        else (abs(realized) > job["threshold"])
    )[ok].astype(float)
    return ok, y


def assess(job, times, returns, origins, predictions, family):
    h = job["horizon"]
    ok, y = outcomes(job, times, returns, origins)
    base = dict(
        n=len(y),
        possible=len(origins),
        status="insufficient",
        metrics={},
        comparisons={},
    )
    if not len(y):
        return base
    losses = {}
    for model, prob in predictions.items():
        if (
            prob.shape != origins.shape
            or not np.isfinite(prob).all()
            or (prob < 0).any()
            or (prob > 1).any()
        ):
            raise ValueError("Invalid forecast probabilities")
        p = prob[ok]
        losses[model] = (p - y) ** 2
        base["metrics"][model] = dict(
            brier=float(losses[model].mean()),
            accuracy=float(((p > 0.5) == y).mean()),
            mean_probability=float(p.mean()),
        )
    chosen = job["choice"]
    parts = groups(times, origins[ok])
    base.update(
        frequency=float(y.mean()),
        start=times[origins[ok][0] + 1],
        end=times[origins[ok][-1] + h],
        group_n=list(map(len, parts)),
    )
    controls = ["rate", "history"]
    if "selected" in predictions:
        controls.append("selected")
    for name in controls:
        base["comparisons"][name] = gain(losses[name] - losses[chosen], parts, family)
    if min(map(len, parts)) < 10 or y.min() == y.max():
        return base
    checks = [base["comparisons"]["rate"]]
    if chosen not in ("rate", "history"):
        checks.extend(base["comparisons"][k] for k in controls[1:])
    if chosen == "rate":
        base["status"] = "abstained"
    elif all(c["interval"] and c["interval"][0] > 0 for c in checks):
        base["status"] = {
            "history": "history gain",
            "Chronos-3": "challenger gain",
        }.get(chosen, "incremental gain")
    elif any(c["mean"] is not None and c["mean"] <= 0 for c in checks):
        base["status"] = "no gain"
    else:
        base["status"] = "uncertain"
    return base
