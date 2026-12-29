"""Delayed, historical long/short experiments. No brokerage, forecasts or order entry."""

import numpy as np

COSTS = (0, 2, 5, 10)
HOLDS = (1, 4, 12)
POLICIES = ("follow", "fade", "dispersion", "agreement")
MIN_DAYS = 63


def positions(features, policy):
    """Sign votes avoid comparing magnitudes measured in incompatible units."""
    valid = np.isfinite(features).all(axis=1)
    sign = np.sign(np.where(np.isfinite(features), features, 0))
    center = sign.mean(axis=1, keepdims=True)
    votes = sign - center
    if policy == "fade":
        votes = -votes
    elif policy == "dispersion":
        votes *= np.where(center == 0, 1.0, -1.0)
    elif policy == "agreement":
        votes *= abs(center) > 0
    elif policy != "follow":
        raise ValueError("Unknown portfolio rule")
    votes[~valid] = 0
    return votes / np.maximum(abs(votes).sum(axis=1, keepdims=True), 1)


def path(times, raw, signals, hold, delay=1):
    """Signal at t, trade at close t+delay, first earns t+delay+1.
    Reset at the known session boundary. Never look ahead to discard a missing loss.
    """
    if delay < 1 or hold < 1 or raw.shape != signals.shape:
        raise ValueError("Invalid execution settings")
    n = len(times)
    days = np.array([t[:10] for t in times])
    unique, idx = np.unique(days, return_inverse=True)
    # Intraday stock sessions only. FX is restricted to daily in this experiment.
    start = (
        np.r_[0, np.flatnonzero(idx[1:] != idx[:-1]) + 1]
        if len(times[0]) > 10
        else np.array([0])
    )
    age = np.arange(n) - np.maximum.accumulate(
        np.where(np.isin(np.arange(n), start), np.arange(n), 0)
    )
    elapsed = age - delay - 1
    source = np.arange(n) - delay - 1 - np.maximum(elapsed, 0) % hold
    w = signals[np.maximum(source, 0)].copy()
    w[elapsed < 0] = 0
    if np.any((w != 0) & ~np.isfinite(raw)):
        raise ValueError("Missing return while exposed")
    x = np.where(np.isfinite(raw), raw, 0.0)
    gross = (x * w).sum(axis=1)
    # Constant target weights each bar, charge drift rebalancing as well as switches.
    drift = w * (1 + x)
    before = np.vstack((np.zeros((1, w.shape[1])), drift[:-1]))
    turnover = abs(w - before).sum(axis=1)
    turnover[-1] += abs(drift[-1]).sum()
    if len(start) > 1:
        # Book the prior exit on the day it occurs.
        exits = abs(before[start[1:]]).sum(axis=1)
        turnover[start[1:]] -= exits
        turnover[start[1:] - 1] += exits
    return gross, turnover, idx, len(unique)


def metrics(path):
    gross, turnover, idx, n = path

    def daily(bp):
        pnl = gross - turnover * bp / 10000
        if (pnl <= -1).any():
            raise ValueError("Portfolio depleted")
        return np.expm1(np.bincount(idx, weights=np.log1p(pnl), minlength=n))

    returns = {str(bp): float(np.prod(1 + daily(bp)) - 1) for bp in COSTS}
    y = daily(2)
    nav = np.r_[1.0, np.cumprod(1 + y)]
    dev = y - y.mean()
    lag = int(4 * (n / 100) ** (2 / 9))
    lrv = dev @ dev
    for k in range(1, min(n, lag + 1)):
        lrv += 2 * (1 - k / (lag + 1)) * (dev[k:] @ dev[:-k])
    vol = float(np.sqrt(max(0, lrv / n)))
    return dict(
        days=n,
        returns=returns,
        turnover=float(turnover.sum()),
        worst=float(y.min()),
        drawdown=float(np.min(nav / np.maximum.accumulate(nav) - 1)),
        positive_blocks=sum(int(v.sum() > 0) for v in np.array_split(y, 8)),
        mean=float(y.mean()),
        hac_lags=lag,
        sharpe=float(np.sqrt(252) * y.mean() / vol)
        if n >= MIN_DAYS and vol > 1e-10 and np.count_nonzero(y) >= 30
        else None,
    )


def fit(times, raw, features):
    attempts = []
    for policy in POLICIES:
        w = positions(features, policy)
        for hold in HOLDS:
            try:
                m = metrics(path(times, raw, w, hold))
                attempts.append(
                    dict(
                        policy=policy, hold=hold, mean=m["mean"], turnover=m["turnover"]
                    )
                )
            except ValueError as exc:
                attempts.append(dict(policy=policy, hold=hold, error=str(exc)))
    eligible = [a for a in attempts if a.get("turnover", 0) > 0]
    winner = max(eligible, key=lambda a: a["mean"]) if eligible else None
    return dict(attempts=attempts, winner=winner)


def evaluate(plan, times, raw, features):
    pick = plan["winner"]
    if not pick:
        return dict(status="unavailable", reason="No complete training path")
    try:
        w = positions(features, pick["policy"])
        hold = pick["hold"]
        m = metrics(path(times, raw, w, hold))
        control = metrics(path(times, raw, positions(raw, "fade"), hold))
        delayed = metrics(path(times, raw, w, hold, 2))
    except ValueError as exc:
        return dict(status="unavailable", reason=str(exc))
    if m["returns"]["2"] <= 0:
        status = "cost loss" if m["returns"]["0"] > 0 else "gross loss"
    elif m["mean"] <= control["mean"]:
        status = "control stronger"
    elif m["returns"]["5"] <= 0 or delayed["returns"]["2"] <= 0:
        status = "stress failure"
    elif m["sharpe"] is None:
        status = "short sample"
    else:
        status = "exploratory"
    return dict(status=status, net=m, control=control, delayed=delayed)
