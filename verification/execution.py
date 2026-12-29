"""Liquidity scenarios for paired, delayed orders. No fills are asserted."""

import numpy as np


def costs(tape, dollars):
    c, _, h, l, v, _, _, bid, ask = np.moveaxis(tape, -1, 0)
    rate = dollars / (c * v)
    observed = np.isfinite(ask) & np.isfinite(bid) & (ask >= bid) & (bid > 0)
    half = np.where(observed, (ask - bid) / (ask + bid), 0.0005)
    # A scenario scaled to this bar's fractional range and fraction of volume.
    return half + 0.0001 + 0.5 * (h - l) / c * np.sqrt(rate), rate, observed


def target_weights(frame, model, forecast):
    w = np.zeros_like(frame.raw)
    i, j = [frame.assets.index(s) for s in model["pair"]]
    # No use of execution-bar volume to decide how much to request.
    hurdle = np.full(len(w), model["round_trip"])
    if frame.tape is not None:
        tape = frame.tape[:, [i, j]]
        cost, _, _ = costs(tape, 5000.0)
        hurdle = np.maximum(hurdle, np.mean(cost, axis=1) * 2)
    # Enter only beyond round trip, retain an existing same-sign position
    # above a quarter of that threshold. Gaps force flat.
    direction = np.sign(forecast)
    firm = np.isfinite(forecast) & np.isfinite(hurdle) & (abs(forecast) > hurdle)
    weak = np.isfinite(forecast) & (abs(forecast) > hurdle * 0.25)
    reset = firm | ~weak | (direction != np.roll(direction, 1))
    reset[0] = True
    if len(frame.times[0]) > 10:
        days = np.array([t[:10] for t in frame.times])
        reset[1:] |= days[1:] != days[:-1]
    idx = np.maximum.accumulate(np.where(reset, np.arange(len(w)), 0))
    w[:, i] = np.where(firm[idx], direction[idx] * 0.5, 0.0)
    w[:, j] = -w[:, i]
    return w


def scenarios(frame, orders):
    """Decision t, rebalance at t+1 close, earn t+2 return. Exit at session close."""
    if frame.tape is None:
        return dict(status="no liquidity observations")
    n = len(orders)
    days = np.array([s[:10] for s in frame.times])
    closing = np.zeros(n, bool)
    if len(frame.times[0]) > 10:
        closing[:-1] = days[:-1] != days[1:]
    closing[-1] = True
    after = np.roll(orders, 1, axis=0)
    after[0] = 0
    after[closing] = 0
    if len(frame.times[0]) > 10:
        after[1:][closing[:-1]] = 0
    before = np.roll(after, 1, axis=0)
    before[0] = 0
    if np.any((before != 0) & ~np.isfinite(frame.raw)):
        return dict(status="missing exposed return")
    raw = np.where(before != 0, frame.raw, 0.0)
    gross = (before * raw).sum(axis=1)
    change = abs(after - before * (1 + raw))
    mask = change > 0
    if not mask.any():
        return dict(status="no trades")
    rows = []
    for capital in (10000, 100000, 1000000):
        cost, rate, observed = costs(frame.tape, capital * change)
        if not np.isfinite(cost[mask]).all():
            return dict(status="missing execution bar")
        friction = (change * np.where(mask, cost, 0)).sum(axis=1)
        availability = rate[mask]
        limited = int((availability > 0.01).sum())
        net = gross - friction
        result = float(np.prod(1 + net) - 1) if not limited and net.min() > -1 else None
        rows.append(
            dict(
                capital=capital,
                net=result,
                over_cap=limited,
                peak=float(availability.max()),
                mean_bp=float(friction.sum() / change.sum() * 10000),
            )
        )
    return dict(
        status="scenario",
        orders=int(mask.sum()),
        quoted=int(observed[mask].sum()),
        sizes=rows,
    )
