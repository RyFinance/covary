"""Predictive research on the prefix. No provider, holdout or verifier access."""

from datetime import datetime
from itertools import combinations
import numpy as np

HORIZONS = (1, 3)
GOALS = ("direction", "magnitude")
WINDOWS = (1, 3, 12)
PENALTY = 0.04


def origins(n, h):
    """Origin t is the last observed return. Its label covers t+1 through t+h."""
    return np.arange(0, n - h, h)


def outcomes(x, t, h):
    return np.prod(1 + x[t[:, None] + np.arange(1, h + 1)], axis=1) - 1


def design(times, names, x):
    """All columns are causal. A hole invalidates any trailing window containing it."""
    clocks = [datetime.fromisoformat(t) for t in times]
    weekday = np.array([d.weekday() for d in clocks]) * 2 * np.pi / 7
    intraday = np.array([d.hour * 60 + d.minute for d in clocks]) * 2 * np.pi / 1440
    columns = {"week sin": np.sin(weekday), "week cos": np.cos(weekday)}
    if len(times[0]) == 17:
        for harmonic in (1, 2):
            columns[f"clock sin {harmonic}"] = np.sin(intraday * harmonic)
            columns[f"clock cos {harmonic}"] = np.cos(intraday * harmonic)
    calendar = list(columns)
    features = {}
    for i, name in enumerate(names):
        features[name] = []
        for k in WINDOWS:
            a = np.lib.stride_tricks.sliding_window_view(
                np.pad(x[:, i], (k - 1, 0), constant_values=np.nan), k
            )
            for label, v in (
                ("return", a.mean(axis=1)),
                ("size", np.abs(a).mean(axis=1)),
            ):
                key = f"{name} {label} {k}"
                columns[key] = v
                features[name].append(key)
        # Sign captures a directional discontinuity without needing a learned cutoff.
        key = f"{name} sign"
        columns[key] = np.sign(x[:, i])
        features[name].append(key)
    for a, b in combinations(names, 2):
        columns[f"{a} × {b} signs"] = columns[f"{a} sign"] * columns[f"{b} sign"]
    return columns, calendar, features


def theories(names, target, calendar, features):
    own = calendar + features[target]
    peers = [n for n in names if n != target]
    yield "rate", []
    yield "history", own
    for name in peers:
        yield f"lead · {name}", own + features[name]
    yield "joint", own + [c for n in peers for c in features[n]]
    yield "interactions", own + [f"{a} × {b} signs" for a, b in combinations(names, 2)]


def standardize(raw):
    # Prefix-only means and scales. Unknown features receive the training mean.
    present = np.isfinite(raw)
    safe = np.where(present, raw, 0.0)
    n = present.sum(axis=0).clip(min=1)
    mean = safe.sum(axis=0) / n
    scale = np.sqrt((np.where(present, raw - mean, 0.0) ** 2).sum(axis=0) / n)
    return mean, np.where(scale > 1e-12, scale, 1.0)


def transform(x, mean, scale):
    return np.where(np.isfinite(x), (x - mean) / scale, 0.0).clip(-5, 5)


def model_fit(x, y):
    mean, scale = standardize(x)
    z = transform(x, mean, scale)
    center = z.mean(axis=0)
    z -= center
    beta = np.linalg.solve(
        z.T @ z + PENALTY * len(y) * np.eye(z.shape[1]), z.T @ (y - y.mean(axis=0))
    )
    return mean, scale, beta, y.mean(axis=0) - center @ beta


def predict(fit, x):
    mean, scale, beta, b = fit
    return (transform(x, mean, scale) @ beta + b).clip(0, 1)


def pack(fit, j, cols):
    mean, scale, beta, intercept = fit
    return dict(
        columns=cols,
        mean=mean.tolist(),
        scale=scale.tolist(),
        beta=beta[:, j].tolist(),
        intercept=float(intercept[j]),
    )


def apply(model, columns, t):
    if not model["columns"]:
        return np.full(len(t), model["intercept"])
    x = np.column_stack([columns[c][t] for c in model["columns"]])
    return predict(
        tuple(np.asarray(model[k]) for k in ("mean", "scale", "beta", "intercept")), x
    )


def train(times, names, returns, progress=None):
    """Freeze every challenger and the validation choice before opening later rows."""
    columns, calendar, features = design(times, names, returns)
    jobs = []
    for h in HORIZONS:
        t = origins(len(times), h)
        for j, target in enumerate(names):
            if progress:
                progress(f"Training {target} · next {h} · {len(names) + 3} models")
            values = outcomes(returns[:, j], t, h)
            ok = np.isfinite(values) & np.isfinite(returns[t, j])
            a, r = t[ok], values[ok]
            bounds = np.arange(1, 5) * len(times) // 4
            # Cutoffs and fits use only labels already realized at each fold boundary.
            initial = r[a + h < bounds[0]]
            folds = [
                (a + h < lo, (a >= lo) & (a + h < hi))
                for lo, hi in zip(bounds, bounds[1:])
            ]
            if len(initial) < 16 or any(test.sum() < 12 for _, test in folds):
                for goal in GOALS:
                    jobs.append(
                        dict(
                            target=target,
                            horizon=h,
                            goal=goal,
                            skip="Too few complete prefix windows",
                        )
                    )
                continue
            cut = float(np.median(abs(initial)))
            y = np.column_stack([r > 0, abs(r) > cut]).astype(float)
            records = []
            for name, cols in theories(names, target, calendar, features):
                x = (
                    np.column_stack([columns[c][a] for c in cols])
                    if cols
                    else np.empty((len(a), 0))
                )
                scores = []
                for fit, test in folds:
                    pred = predict(model_fit(x[fit], y[fit]), x[test])
                    scores.append(np.mean((pred - y[test]) ** 2, axis=0))
                records.append((name, cols, np.array(scores), model_fit(x, y)))
            for k, goal in enumerate(GOALS):
                scores = {name: loss[:, k].tolist() for name, _, loss, _ in records}
                winner = min(scores, key=lambda name: np.mean(scores[name]))
                kept = {
                    name: pack(model, k, cols)
                    for name, cols, _, model in records
                    if name in ("rate", "history", winner)
                }
                jobs.append(
                    dict(
                        target=target,
                        horizon=h,
                        goal=goal,
                        threshold=0.0 if not k else cut,
                        trained=len(a),
                        folds=scores,
                        choice=winner,
                        models=kept,
                    )
                )
    return dict(
        names=names, train_end=times[-1], rows=len(times), penalty=PENALTY, jobs=jobs
    )
