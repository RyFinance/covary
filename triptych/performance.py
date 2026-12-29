"""After-cost daily equity statistics, independent of the model selection process."""

import itertools
from datetime import date

import numpy as np

from . import model_tests as mt

SESSIONS = 252
MIN_SAMPLE = 63


def _stats(daily):
    nav = np.r_[1.0, np.cumprod(1 + daily)]
    total = float(nav[-1] - 1)
    dd = float(np.min(nav / np.maximum.accumulate(nav) - 1))
    vol = sharpe = sortino = None
    if len(daily) >= MIN_SAMPLE:
        annual = float(daily.mean() * SESSIONS)
        vol = float(daily.std(ddof=1) * np.sqrt(SESSIONS))
        downside = float(np.sqrt(np.mean(np.minimum(daily, 0) ** 2) * SESSIONS))
        if vol > 1e-12:
            sharpe = annual / vol
        if downside > 1e-12:
            sortino = annual / downside
    return {
        "total": total,
        "days": len(daily),
        "drawdown": dd,
        "vol": vol,
        "sharpe": sharpe,
        "sortino": sortino,
    }


def measure(dates, cumulative):
    """Input is close-to-close cumulative net return, including flat days."""
    equity = 1 + np.asarray(cumulative, dtype=float)
    if (
        not dates
        or len(dates) != len(equity)
        or not np.isfinite(equity).all()
        or np.any(equity <= 0)
    ):
        raise ValueError("Incomplete or depleted equity series")
    if any(a >= b for a, b in itertools.pairwise(dates)):
        raise ValueError("Expected unique trading dates in order")
    daily = equity / np.r_[1.0, equity[:-1]] - 1
    result = _stats(daily)
    start, end = map(date.fromisoformat, (dates[0], dates[-1]))
    span = (end - start).days
    cagr = None
    if span >= 365 and len(daily) >= MIN_SAMPLE:
        cagr = float(equity[-1] ** (365.2425 / span) - 1)
    dd = result["drawdown"]
    years = {}
    i = 0
    while i < len(dates):
        year = dates[i][:4]
        j = i + 1
        while j < len(dates) and dates[j][:4] == year:
            j += 1
        # The first and last calendar years may not cover every session.
        partial = (i == 0 and dates[i][5:] > "01-01") or (
            j == len(dates) and dates[j - 1][5:] < "12-31"
        )
        years[year] = dict(
            **_stats(daily[i:j]), start=dates[i], end=dates[j - 1], partial=partial
        )
        i = j
    return dict(
        **result,
        start=dates[0],
        end=dates[-1],
        years=years,
        cagr=cagr,
        calmar=cagr / abs(dd) if cagr is not None and dd < -1e-12 else None,
    )


def model(panel, plan, cost=5, delay=1, control=None):
    dates, paths = mt.paths(panel, plan, delay)
    result = measure(dates, mt.net(paths["model"], cost))
    if control:
        result["benchmark"] = measure(dates, mt.net(paths[control], cost))
    return result


def trial(data, cost=5, delay=1, control=None):
    from .brief import replay

    d = replay(data, cost, delay, control or "reversal")
    result = measure(d["dates"], d["rule"])
    if control:
        result["benchmark"] = measure(d["dates"], d["benchmark"])
    return result


def models(db, records, cache):
    from . import autonomy
    from .brief import DATA_ERRORS

    panels = {}
    for r in records:
        if not r["result"]:
            continue
        key = (r["sha"], r["version"], r["horizon"])
        try:
            if key not in cache:
                if r["sha"] not in panels:
                    panels[r["sha"]] = autonomy.source(db, r["sha"])
                stats = model(panels[r["sha"]], r["plan"])
                if not np.isclose(
                    stats["total"], r["result"]["model"], rtol=0, atol=1e-9
                ):
                    raise ValueError(
                        "Reconstructed return differs from the saved replay"
                    )
                cache[key] = stats
            r["stats"] = cache[key]
        except DATA_ERRORS as exc:
            r["metric_error"] = str(exc)
