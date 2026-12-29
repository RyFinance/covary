"""A finite, single-look family. Only the sealed ledger can publish forward results."""

from math import isfinite
import numpy as np
from .statistics import tail

WIDTH = 32


def grouped(y):
    y = np.asarray(y, float)
    if y.ndim != 1 or len(y) < 80 or not np.isfinite(y).all():
        return dict(p=1.0, reason="insufficient complete days")
    means = np.array([block.mean() for block in np.array_split(y, 8)])
    se = means.std(ddof=1) / np.sqrt(8)
    if se < 1e-14:
        return dict(p=1.0, reason="no variation")
    t = float(means.mean() / se)
    return dict(
        t=t,
        p=tail(t),
        groups=means.tolist(),
        positive=bool(means[:4].sum() > 0 and means[4:].sum() > 0),
    )


def holm(ps):
    if len(ps) != WIDTH or any(not isfinite(x) or not 0 <= x <= 1 for x in ps):
        raise ValueError("Expected 32 valid probabilities including unused slots")
    order = np.argsort(ps, kind="stable")
    out = np.empty(WIDTH)
    out[order] = np.minimum(
        1, np.maximum.accumulate(np.asarray(ps)[order] * np.arange(WIDTH, 0, -1))
    )
    return out.tolist()


def assess(tests):
    adjusted = holm([r["p"] for r in tests])
    return [
        dict(**r, adjusted=p, screen=bool(p <= 0.05 and r.get("positive")))
        for r, p in zip(tests, adjusted)
    ]
