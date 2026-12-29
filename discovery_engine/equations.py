"""Bounded symbolic regression on external returns. No replay access or dynamic code."""

from dataclasses import dataclass
import random
import numpy as np

from verification import economics, execution
from . import operators


@dataclass(frozen=True)
class Frame:
    times: list
    assets: list
    drivers: list
    raw: np.ndarray
    external: np.ndarray
    guard: int = 0
    tape: np.ndarray | None = None
    driver_tape: np.ndarray | None = None

    def block(self, start, stop):
        # Apply a clock guard *inside* each split, never borrowing a previous block.
        x = self.external[start:stop].copy()
        tape = self.tape[start:stop] if self.tape is not None else None
        extras = self.driver_tape[start:stop] if self.driver_tape is not None else None
        if self.guard:
            x = lag(x, self.guard)
            if extras is not None:
                extras = lag(extras, self.guard)
        return Frame(
            self.times[start:stop],
            self.assets,
            self.drivers,
            self.raw[start:stop],
            x,
            tape=tape,
            driver_tape=extras,
        )


def join(target, external, guard=0):
    """Preserve target grid. No as-of fills or row compression across gaps."""
    drivers = [s for s in external.names if s not in target.names]
    if len(drivers) < 2:
        raise ValueError("Need two distinct external instruments")
    lo = np.searchsorted(target.times, external.times[0])
    hi = np.searchsorted(target.times, external.times[-1], side="right")
    times = target.times[lo:hi]
    if len(times) < 640:
        raise ValueError("Insufficient matching history")
    loc = {t: i for i, t in enumerate(external.times)}
    rows = [loc.get(t, -1) for t in times]
    x = external.values[rows][:, [external.names.index(s) for s in drivers]]
    x[np.array(rows) < 0] = np.nan
    return Frame(times, target.names, drivers, target.values[lo:hi], x, guard)


def lag(x, k):
    out = np.full_like(x, np.nan)
    out[k:] = x[:-k]
    return out


def rolling(x, w):
    return np.lib.stride_tricks.sliding_window_view(
        np.pad(x, (w - 1, 0), constant_values=np.nan), w
    ).mean(axis=1)


def history(frame):
    # An explicit gap breaks all return windows at the start of each session.
    x = frame.external.copy()
    if len(frame.times[0]) > 10:
        dates = np.array([t[:10] for t in frame.times])
        x[np.r_[True, dates[:-1] != dates[1:]]] = np.nan
    env = {name: np.tanh(x[:, i] * 100) for i, name in enumerate(frame.drivers)}
    if frame.driver_tape is not None:
        mask = np.zeros(len(x), bool)
        if len(frame.times[0]) > 10:
            mask = np.r_[True, dates[:-1] != dates[1:]]
        env.update(operators.observables(frame.driver_tape, frame.drivers, mask))
    return env


def evaluate(tree, env):
    if isinstance(tree, str):
        return env[tree]
    op, left, arg = tree
    a = evaluate(left, env)
    if op in ("rank", "shock", "change", "decay"):
        return operators.transform(op, a, arg)
    if op == "mean":
        return rolling(a, arg)
    if op == "lag":
        # A delayed observation must belong to the same uninterrupted window.
        return np.where(np.isfinite(rolling(a, arg + 1)), lag(a, arg), np.nan)
    if op == "abs":
        return abs(a)
    b = evaluate(arg, env)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    return operators.binary(op, a, b)


def formula(tree):
    if isinstance(tree, str):
        return tree
    op, a, b = tree
    if op == "abs":
        return f"abs({formula(a)})"
    if op in ("correlation", "balance"):
        return f"{op}({formula(a)},{formula(b)})"
    if op in ("lag", "mean", "rank", "shock", "change", "decay"):
        return f"{op}{b}({formula(a)})"
    return f"({formula(a)} {op} {formula(b)})"


def spawn(rng, parent, drivers):
    op = rng.choice(["mean", "lag", "abs", "+", "-", "*", "*"])
    if op == "abs":
        return [op, parent, None]
    if op in ("mean", "lag"):
        return [op, parent, rng.choice([2, 3, 5, 8] if op == "mean" else [1, 2, 3])]
    other = rng.choice(drivers)
    if rng.random() < 0.3:
        other = ["mean", other, rng.choice([2, 4, 8])]
    return [op, parent, other]


def state(f):
    # Market activity observable by the signal close. The threshold is trained once.
    return rolling(abs(f.raw).mean(axis=1), 6)


def gate(z, threshold, region):
    valid = np.isfinite(z)
    if region == "active":
        return valid & (z > threshold)
    if region == "quiet":
        return valid & (z <= threshold)
    return valid


def spread(frame, pair):
    i, j = [frame.assets.index(s) for s in pair]
    return (frame.raw[:, i] - frame.raw[:, j]) / 2


def fit(x, y, z, threshold, region):
    # Projection of y[t+2] on self[t] and external expression[t].
    use = (
        gate(z, threshold, region)[:-2]
        & np.isfinite(x[:-2])
        & np.isfinite(y[:-2])
        & np.isfinite(y[1:-1])
        & np.isfinite(y[2:])
    )
    n = int(use.sum())
    if n < 32:
        return dict(n=n, reason="sparse")
    a, b, v = x[:-2][use], y[:-2][use], y[2:][use]
    if np.std(a) < 1e-10 or np.std(b) < 1e-10:
        return dict(n=n, reason="constant")
    a0, b0, v0 = [float(c.mean()) for c in (a, b, v)]
    a, b, v = a - a0, b - b0, v - v0
    base = float((b @ v) / (b @ b))
    exposure = float((b @ a) / (b @ b))
    residual = a - exposure * b
    null = v - base * b
    if residual @ residual < 1e-16 or null @ null < 1e-16:
        return dict(n=n, reason="collinear")
    slope = float((residual @ null) / (residual @ residual))
    gain = float(1 - np.sum((null - slope * residual) ** 2) / (null @ null))
    return dict(
        n=n,
        base=base,
        exposure=exposure,
        slope=slope,
        x0=a0,
        y0=b0,
        intercept=v0,
        gain=gain,
    )


def predict(model, frame, env, z, mode="full"):
    y = spread(frame, model["pair"])
    x = evaluate(model["tree"], env)
    b = y - model["y0"]
    pred = model["intercept"] + model["base"] * b
    if mode != "self":
        pred = pred + model["slope"] * (x - model["x0"] - model["exposure"] * b)
    valid = (
        gate(z, model["threshold"], model["region"]) & np.isfinite(x) & np.isfinite(y)
    )
    return np.where(valid, pred, np.nan)


def orders(frame, model, forecast):
    if model.get("liquid"):
        return execution.target_weights(frame, model, forecast)
    w = np.zeros_like(frame.raw)
    i, j = [frame.assets.index(s) for s in model["pair"]]
    active = np.isfinite(forecast) & (abs(forecast) > model.get("round_trip", 0))
    w[:, i] = np.where(active, np.sign(forecast) * 0.5, 0.0)
    w[:, j] = -w[:, i]
    return w


def improvement(frame, model, full, baseline):
    y = spread(frame, model["pair"])
    use = np.isfinite(full[:-2]) & np.isfinite(y[1:-1]) & np.isfinite(y[2:])
    diff = ((y[2:] - baseline[:-2]) ** 2 - (y[2:] - full[:-2]) ** 2)[use]
    return dict(rows=len(diff), mse_gain=float(diff.mean()) if len(diff) else None)


def daily(path, bp=5):
    g, c, idx, n = path
    net = g - c * bp / 10000
    if (net <= -1).any():
        raise ValueError("Depleted portfolio")
    return np.expm1(np.bincount(idx, weights=np.log1p(net), minlength=n))


def search(train, check, seed, parents=(), *, simple=False, version=1):
    rng = random.Random(seed)
    assets = train.assets.copy()
    rng.shuffle(assets)
    pairs = [assets[i : i + 2] for i in range(0, min(6, len(assets) - 1), 2)]
    env = history(train)
    z = state(train)
    if not np.isfinite(z).any():
        raise ValueError("No complete activity windows")
    modern = version >= 3
    threshold = float(np.nanmedian(z[: len(z) // 2] if modern else z))
    if not np.isfinite(threshold):
        raise ValueError("No calibration activity")
    leaves = (
        [s for s, v in env.items() if np.isfinite(v).sum() >= 32]
        if modern
        else train.drivers
    )
    if not leaves:
        raise ValueError("No external data in training")
    tests = []
    finalists = []
    # Keep the simpler grammar as an independent proposal source.
    # Its training finalists must still pass the same inner checks as new trees.
    challenger = None
    if version == 4:
        from dataclasses import replace

        plain = replace(train, tape=None, driver_tape=None)
        challenger = search(
            plain, replace(check, tape=None, driver_tape=None), seed, version=2
        )
    for pair in pairs:
        y = spread(train, pair)
        ranked = []
        seen = set()

        def test(tree):
            key = formula(tree)
            if key in seen or key.count("(") > 6:
                return
            seen.add(key)
            x = evaluate(tree, env)
            for region in ("all", "quiet", "active"):
                params = fit(x, y, z, threshold, region)
                model = dict(
                    pair=pair, tree=tree, region=region, threshold=threshold, **params
                )
                if version >= 2:
                    model["round_trip"] = 0.001
                if modern:
                    model["liquid"] = True
                tests.append(model)
                if "gain" in params:
                    score = params["gain"] * params["n"]
                    if modern:
                        inner = validation(x, y, z, threshold, region)
                        model["inner"] = inner
                        if inner is None:
                            continue
                        score = min(inner) + 0.25 * sum(inner) - 0.0005 * key.count("(")
                    ranked.append((score, len(tests) - 1))

        for name in train.drivers if simple else leaves:
            test(name)
        if challenger:
            for f in challenger["feedback"]:
                old = challenger["tests"][f["index"]]
                if old["pair"] == pair:
                    test(old["tree"])
        for tree in () if simple else parents:
            test(tree)
            test(spawn(rng, tree, train.drivers))
        if modern and not simple:
            for _ in range(12):
                test(operators.mutate(rng, rng.choice(leaves), leaves, []))
        for _ in range(0 if simple else 12):
            test(spawn(rng, rng.choice(train.drivers), train.drivers))
        for _ in range(0 if simple else 2):
            elite = sorted(ranked, reverse=True)[:6]
            if not elite:
                break
            for _ in range(8):
                parent = tests[rng.choice(elite)[1]]["tree"]
                if modern and rng.random() < 0.75:
                    test(
                        operators.mutate(
                            rng, parent, leaves, [tests[i]["tree"] for _, i in elite]
                        )
                    )
                else:
                    test(spawn(rng, parent, train.drivers))
        if ranked:
            finalists.append(max(ranked)[1])

    env = history(check)
    z = state(check)
    diagnostics = []
    usable = []
    for idx in finalists:
        m = tests[idx]
        full = predict(m, check, env, z)
        base = predict(m, check, env, z, "self")
        row = dict(index=idx, **improvement(check, m, full, base))
        diagnostics.append(row)
        try:
            profits = daily(
                economics.path(check.times, check.raw, orders(check, m, full), 1)
            )
            control = daily(
                economics.path(check.times, check.raw, orders(check, m, base), 1)
            )
        except ValueError as exc:
            row.update(reason=str(exc))
            continue
        vol = float(profits.std())
        row.update(mean=float(profits.mean()), self_mean=float(control.mean()), vol=vol)
        if vol < 1e-10 or row["rows"] < 12:
            row.update(reason="insufficient variation")
            continue
        if modern:
            trade = execution.scenarios(check, orders(check, m, full))
            row["execution"] = trade
        row["passed"] = bool(
            row["mse_gain"] > 0 and row["mean"] > max(0, row["self_mean"])
        )
        if modern:
            small = trade.get("sizes", [{}])[0].get("net")
            row["passed"] = (
                row["passed"]
                and min(m["inner"]) > 0
                and small is not None
                and small > 0
            )
        usable.append((idx, profits, row))
    # Build a diagnostic basket even when development rejects it. No promotion on replay.
    usable.sort(
        key=lambda t: (t[2]["passed"], t[2]["mean"] / t[2]["vol"]), reverse=True
    )
    chosen = []
    correlations = []
    for idx, pnl, row in usable:
        if chosen and chosen[0][2]["passed"] and not row["passed"]:
            continue
        corr = [float(np.corrcoef(pnl, t[1])[0, 1]) for t in chosen]
        correlations.append(dict(index=idx, against=[t[0] for t in chosen], r=corr))
        if all(abs(v) < 0.7 for v in corr):
            chosen.append((idx, pnl, row))
    weights = np.array([1 / t[2]["vol"] for t in chosen])
    if chosen:
        weights = 0.5 / len(chosen) + 0.5 * weights / weights.sum()
    extra = {}
    if challenger:
        extra["challenger"] = challenger
    return dict(
        **extra,
        seed=seed,
        attempted=len(tests) + (challenger["attempted"] if challenger else 0),
        tests=tests,
        feedback=diagnostics,
        correlations=correlations,
        selected=[dict(index=t[0], weight=float(w)) for t, w in zip(chosen, weights)],
        passed=bool(chosen and chosen[0][2]["passed"]),
        train_end=train.times[-1],
        feedback_end=check.times[-1],
    )


def validation(x, y, z, threshold, region):
    """Two expanding training folds. Drop boundary labels, compare held-out squared error."""
    gains = []
    for lo, hi in ((len(x) // 2, 3 * len(x) // 4), (3 * len(x) // 4, len(x))):
        m = fit(x[:lo], y[:lo], z[:lo], threshold, region)
        if "gain" not in m:
            return None
        a = x[lo : hi - 2]
        b = y[lo : hi - 2]
        v = y[lo + 2 : hi]
        keep = gate(z[lo : hi - 2], threshold, region) & np.isfinite(
            a + b + v + y[lo + 1 : hi - 1]
        )
        if keep.sum() < 12:
            return None
        null = v[keep] - m["intercept"] - m["base"] * (b[keep] - m["y0"])
        full = null - m["slope"] * (
            a[keep] - m["x0"] - m["exposure"] * (b[keep] - m["y0"])
        )
        if null @ null < 1e-16:
            return None
        gains.append(float(1 - full @ full / (null @ null)))
    return gains
