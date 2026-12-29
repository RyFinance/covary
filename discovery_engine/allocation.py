"""Long-only research policies on completed daily bars, with zero interest on idle cash."""

from itertools import product
import numpy as np

WARMUP = 63
CONTROL = dict(rule="equal", interval=63, band=0.0)
HOLD = dict(rule="hold", interval=0, band=0.0)


def targets(history, rule):
    if len(history) != WARMUP or not np.isfinite(history).all():
        raise ValueError("Need 63 complete daily returns")
    equal = np.full(history.shape[1], 1 / history.shape[1])
    if rule in ("equal", "hold"):
        return equal
    vol = np.maximum(history.std(0), 1e-6)
    trend = np.log1p(history).sum(0)
    if rule == "defensive":
        return equal * (trend > 0)
    if rule == "inverse volatility":
        tilt = 1 / vol
    elif rule in ("trend", "reversal"):
        direction = 1 if rule == "trend" else -1
        tilt = 1 + direction * np.tanh(trend / (vol * np.sqrt(WARMUP)))
    else:
        raise ValueError("Unknown policy")
    return 0.5 * equal + 0.5 * tilt / tilt.sum() if tilt.sum() > 0 else equal


def simulate(frame, policy, bp=None, delay=1, capital=100000):
    """Drift between trades. Calculate band on decision date, trade after delay.
    At the fill, solve for target fractions of *post*-cost wealth. Charge final exit.
    """
    x = frame.raw
    if (
        delay < 1
        or capital <= 0
        or (bp is not None and bp < 0)
        or len(frame.times[0]) != 10
    ):
        raise ValueError("Invalid daily simulation")
    if (
        len(x) < WARMUP + 82
        or not np.isfinite(x).all()
        or np.min(x) <= -1
        or frame.tape is None
    ):
        raise ValueError("Incomplete market history")
    if bp is None and not np.isfinite(frame.tape[:, :, [0, 2, 3, 4]]).all():
        raise ValueError("Incomplete aggregate bars")
    n, m = x.shape
    positions = np.zeros(m)
    cash = capital
    nav = np.full(n, float(capital))
    turnover = fees = peak = 0.0
    trades = 0
    last = WARMUP - 1
    interval = policy["interval"] or n
    for t in [*range(WARMUP - 1, n - 1 - delay, interval), n - 1]:
        exit_all = t == n - 1
        fill = t if exit_all else t + delay
        # Buy-and-hold path from the previous trade through today's execution close.
        path = positions * np.cumprod(1 + x[last + 1 : fill + 1], axis=0)
        nav[last + 1 : fill + 1] = path.sum(1) + cash
        if exit_all:
            target = np.zeros(m)
        else:
            target = targets(x[t + 1 - WARMUP : t + 1], policy["rule"])
            at_signal = positions if t == last else path[t - last - 1]
            if np.abs(at_signal / nav[t] - target).sum() <= policy["band"]:
                positions = path[-1]
                last = fill
                continue
        before = nav[fill]
        positions = path[-1]
        c, _, h, low, v, _, _, bid, ask = frame.tape[fill].T
        if not (np.isfinite(c * v).all() and np.min(c * v) > 0):
            raise ValueError("Missing volume")
        observed = np.isfinite(bid + ask) & (bid > 0) & (ask >= bid)
        spread = np.where(observed, (ask - bid) / (bid + ask), 0.0005)
        cost = 0.0
        for _ in range(20):
            delta = abs((before - cost) * target - positions)
            rate = delta / (c * v)
            unit = (
                bp / 10000
                if bp is not None
                else spread + 0.0001 + 0.5 * (h - low) / c * np.sqrt(rate)
            )
            updated = float((delta * unit).sum())
            if abs(cost - updated) <= before * 1e-12:
                break
            cost = updated
        else:
            raise ValueError("Cost solver failed")
        if not 0 <= cost < before:
            raise ValueError("Depleted portfolio")
        peak = max(peak, float(rate.max()))
        turnover += float(delta.sum() / before)
        fees += cost
        trades += int((delta > 0.01).sum())
        nav[fill] = before - cost
        positions = nav[fill] * target
        cash = nav[fill] * max(0.0, 1.0 - target.sum())
        last = fill
    if peak > 0.01:
        raise ValueError("Over 1% of bar volume")
    curve = nav[WARMUP - 1 :] / capital
    daily = np.diff(np.log(curve))
    days = len(daily)
    simple = np.expm1(daily)
    return daily, dict(
        days=days,
        net=float(curve[-1] - 1),
        annual=float(curve[-1] ** (252 / days) - 1),
        drawdown=float((curve / np.maximum.accumulate(curve)).min() - 1),
        worst=float(simple.min()),
        tail=float(np.sort(simple)[: int(np.ceil(0.05 * days))].mean()),
        turnover=turnover * 252 / days,
        fees=fees,
        peak=peak,
        trades=trades,
    )


def select(train):
    attempts = []
    best = None
    for rule, interval, band in product(
        ("trend", "reversal", "inverse volatility", "defensive"), (21, 63), (0.0, 0.05)
    ):
        recipe = dict(rule=rule, interval=interval, band=band)
        item = dict(policy=recipe)
        attempts.append(item)
        try:
            daily, stats = simulate(train, recipe)
        except ValueError as e:
            item["error"] = str(e)
            continue
        scores = [
            float(252 * (v.mean() - 2 * v.var())) for v in np.array_split(daily, 2)
        ]
        item.update(scores=scores, metrics=stats)
        if best is None or min(scores) > min(best["scores"]):
            best = item
    return dict(attempts=attempts, choice=best["policy"] if best else None)
