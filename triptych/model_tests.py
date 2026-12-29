"""Daily panel forecasts. Chronological development, then a separate historical replay."""

import itertools

import numpy as np

from verification import economics

VERSION = 1
HORIZONS = (1, 5, 20)
MODELS = ("Ridge", "Interactions", "Boosted stumps")
FEATURES = (
    "return 1",
    "return 5",
    "return 20",
    "return 60",
    "vol 5",
    "vol 20",
    "vol 60",
    "drawdown 20",
    "market beta 20",
    "return / vol 20",
)
SCHEMA = """CREATE TABLE IF NOT EXISTS model_tests(
    feed TEXT, sha TEXT, version INTEGER, horizon INTEGER, created TEXT,
    plan BLOB, result BLOB, problem TEXT,
    PRIMARY KEY(feed,sha,version,horizon))"""
WARMUP = 60


def design(raw):
    """Each row includes returns only through the signal close. No cross-split history."""
    if (
        len(raw) < 210
        or raw.shape[1] < 3
        or not np.isfinite(raw).all()
        or np.any(raw <= -1)
    ):
        raise ValueError("Need 210 complete sessions and at least three instruments")
    logs = np.log1p(raw)
    windows = {
        k: np.lib.stride_tricks.sliding_window_view(logs, k, axis=0)[WARMUP - k :]
        for k in (1, 5, 20, 60)
    }
    rets = [w.sum(-1) for w in windows.values()]
    vols = [windows[k].std(-1) for k in (5, 20, 60)]
    w = windows[20]
    path = np.cumsum(w, axis=-1)
    dd = path[:, :, -1] - np.maximum(path.max(-1), 0)
    market = w.mean(1, keepdims=True)
    market -= market.mean(-1, keepdims=True)
    beta = (market * w).sum(-1) / np.maximum((market**2).sum(-1), 1e-10)
    factors = np.stack(
        [*rets, *vols, dd, beta, rets[2] / np.maximum(vols[1], 1e-6)], axis=-1
    )
    return (factors - factors.mean(1, keepdims=True)) / np.maximum(
        factors.std(1, keepdims=True), 1e-10
    )


def target(raw, h):
    # Trade one close after observing features, earn the following h returns.
    cum = np.vstack([np.zeros(raw.shape[1]), np.log1p(raw).cumsum(0)])
    y = cum[h + 2 :] - cum[2:-h]
    return y - y.mean(1, keepdims=True)


def expand(x):
    i, j = np.triu_indices(x.shape[-1])
    return np.concatenate([x, x[..., i] * x[..., j]], axis=-1)


def fit(x, y, name):
    if name == "Interactions":
        x = expand(x)
    x = x.reshape(-1, x.shape[-1])
    y = y.ravel()
    if name != "Boosted stumps":
        gram = x.T @ x / len(x)
        coef = np.linalg.solve(gram + 0.2 * np.eye(len(gram)), x.T @ y / len(x))
        return {"name": name, "coef": coef.tolist()}
    # Squared-error boosting over fixed cross-sectional z-score cuts.
    cuts = np.array([-1.0, -0.5, 0.0, 0.5, 1.0])
    mask = (x[:, :, None] > cuts).reshape(len(x), -1).astype(float)
    count = mask.sum(0)
    residual = y.copy()
    steps = []
    for _ in range(16):
        sums = mask.T @ residual
        high = sums / (count + 20)
        low = (residual.sum() - sums) / (len(x) - count + 20)
        gain = sums * high + (residual.sum() - sums) * low
        k = int(np.argmax(gain))
        feature, threshold = divmod(k, len(cuts))
        a, b = float(0.25 * low[k]), float(0.25 * high[k])
        residual -= np.where(mask[:, k], b, a)
        steps.append([feature, float(cuts[threshold]), a, b])
    return {"name": name, "steps": steps}


def predict(model, x):
    if "steps" in model:
        return sum(
            np.where(x[..., j] > cut, high, low) for j, cut, low, high in model["steps"]
        )
    if model["name"] == "Interactions":
        x = expand(x)
    return x @ np.array(model["coef"])


def weights(signal):
    center = signal - signal.mean(1, keepdims=True)
    return center / np.maximum(abs(center).sum(1, keepdims=True), 1e-12)


def path(times, raw, signal, h, delay=1):
    # End at the last complete holding period. Match the benchmarks' execution.
    n = ((len(times) - delay - 1) // h) * h + delay + 1
    g, c, _, _ = economics.path(times[:n], raw[:n], weights(signal[:n]), h, delay)
    return g, c


def net(p, cost=5):
    pnl = p[0] - p[1] * cost / 10000
    if not np.isfinite(pnl).all() or np.any(pnl <= -1):
        raise ValueError("Invalid portfolio path")
    return np.cumprod(1 + pnl) - 1


def prepare(panel, h):
    if h not in HORIZONS:
        raise ValueError("Unsupported forecast horizon")
    times, names, raw = panel.block()
    x = design(raw)
    times, raw = times[WARMUP - 1 :], raw[WARMUP - 1 :]
    y = target(raw, h)
    cuts = np.linspace(len(x) // 2, len(x), 4, dtype=int)
    scores = {m: [] for m in MODELS}
    for start, end in itertools.pairwise(cuts):
        # Exclude training labels that reach the validation window.
        stop = start - h - 1
        if stop < 30 or end - start < h + 2:
            raise ValueError("Insufficient fold history")
        for m in MODELS:
            model = fit(x[:stop], y[:stop], m)
            p = path(times[start:end], raw[start:end], predict(model, x[start:end]), h)
            scores[m].append(float(net(p)[-1]))
    choice = max(MODELS, key=lambda m: np.median(scores[m]))
    return {
        "horizon": h,
        "names": names,
        "train_end": times[-1],
        "folds": scores,
        "model": fit(x[: len(y)], y, choice),
        "version": VERSION,
    }


def signals(panel, plan):
    times, names, raw = panel.block(later=True)
    if (
        plan["version"] != VERSION
        or names != plan["names"]
        or times[0] <= plan["train_end"]
    ):
        raise ValueError("Panel no longer matches the training contract")
    x = design(raw)
    times, raw = times[WARMUP - 1 :], raw[WARMUP - 1 :]
    pred = predict(plan["model"], x)
    signals = {"model": pred, "reversal": -x[:, :, 1], "momentum": x[:, :, 1]}
    return times, raw, signals


def starts(panel, plan):
    """Shift execution without retraining or recomputing feature history."""
    times, raw, values = signals(panel, plan)
    h = plan["horizon"]
    rows = []
    for i in range(h):
        row = {"offset": i}
        for name, sig in values.items():
            p = path(times[i:], raw[i:], sig[i:], h)
            row[name] = float(net(p)[-1])
            if name == "model":
                for bp in (10, 20):
                    row[str(bp)] = float(net(p, bp)[-1])
        rows.append(row)
    return rows


def paths(panel, plan, delay=1):
    times, raw, values = signals(panel, plan)
    paths = {
        k: path(times, raw, sig, plan["horizon"], delay) for k, sig in values.items()
    }
    return times[: len(paths["model"][0])], paths


def evaluate(panel, plan):
    times, series = paths(panel, plan)
    out = {m: float(net(p)[-1]) for m, p in series.items()}
    p = series["model"]
    equity = np.r_[1.0, 1 + net(p)]
    pieces = np.array_split(np.diff(np.log(equity)), 4)
    out.update(
        start=times[0],
        end=times[-1],
        periods=(len(times) - 2) // plan["horizon"],
        blocks=[float(np.expm1(part.sum())) for part in pieces],
        delayed=float(net(paths(panel, plan, 2)[1]["model"])[-1]),
        drawdown=float((equity / np.maximum.accumulate(equity) - 1).min()),
        costs={str(bp): float(net(p, bp)[-1]) for bp in (0, 5, 10, 20)},
    )
    return out


def next_job(db):
    return db.execute(
        """SELECT f.name,f.sha,h FROM feeds f
      CROSS JOIN (select 1 h union all select 5 union all select 20)
      LEFT JOIN model_tests m ON m.feed=f.name AND m.sha=f.sha AND m.horizon=h AND m.version=?
      WHERE f.name LIKE '% 1d' AND f.sha IS NOT NULL AND m.result IS NULL AND m.problem IS NULL
      ORDER BY h,f.name LIMIT 1""",
        (VERSION,),
    ).fetchone()


def run_one(db):
    from . import autonomy as a

    job = next_job(db)
    if not job:
        return False
    feed, sha, h = job
    key = (feed, sha, VERSION, h)
    db.execute(
        "INSERT OR IGNORE INTO model_tests VALUES(?,?,?,?,?,NULL,NULL,NULL)",
        (*key, a.utc()),
    )
    where = " WHERE feed=? AND sha=? AND version=? AND horizon=?"
    try:
        panel = a.source(db, sha)
        frozen = db.execute("SELECT plan FROM model_tests" + where, key).fetchone()[0]
        if not frozen:
            frozen = a.pack(prepare(panel, h))
            db.execute("UPDATE model_tests SET plan=?" + where, (frozen, *key))
        result = evaluate(panel, a.unpack(frozen))
        db.execute("UPDATE model_tests SET result=?" + where, (a.pack(result), *key))
    except (ValueError, np.linalg.LinAlgError) as exc:
        db.execute("UPDATE model_tests SET problem=?" + where, (str(exc), *key))
    return True


def records(db):
    from . import autonomy as a

    if not db.execute(
        "select 1 from sqlite_master where name='model_tests'"
    ).fetchone():
        return []
    rows = []
    for r in db.execute(
        """SELECT m.* FROM model_tests m JOIN feeds f ON f.name=m.feed AND f.sha=m.sha
        WHERE version=? ORDER BY horizon,feed""",
        (VERSION,),
    ):
        entry = dict(r)
        for k in ("plan", "result"):
            entry[k] = a.unpack(r[k]) if r[k] else {}
        rows.append(entry)
    return rows


def forecast_check(panel, plan):
    """Score nonoverlapping forecast dates against a zero relative-return forecast."""
    _, raw, forecasts = signals(panel, plan)
    h = plan["horizon"]
    actual = target(raw, h)[::h]
    pred = forecasts["model"][: len(raw) - h - 1 : h]
    pred = pred - pred.mean(axis=1, keepdims=True)
    base = np.mean(actual**2)
    gain = float(1 - np.mean((actual - pred) ** 2) / base) if base > 0 else None
    spread = np.linalg.norm(pred, axis=1) * np.linalg.norm(actual, axis=1)
    use = spread > 1e-12
    ic = (
        float(np.mean((actual * pred).sum(1)[use] / spread[use])) if use.any() else None
    )
    return {"periods": len(actual), "ic": ic, "mse_gain": gain}
