"""Post hoc rolling controls. These never feed the original verdict."""

import json
import numpy as np
from discovery_engine import forecast as research
from . import lab, challenge
from verification.forecast import groups, outcomes, start_at


def rolling(context, job, fallback):
    event = (
        context > 0 if job["goal"] == "direction" else abs(context) > job["threshold"]
    )
    n = context.shape[1]
    for name, weights in [
        ("rolling 128", np.ones(n)),
        ("decay 12", 2.0 ** (np.arange(1 - n, 1) / 12)),
    ]:
        w = np.isfinite(context) * weights
        yield (
            name,
            np.divide(
                (event * w).sum(1),
                w.sum(1),
                out=np.full(len(w), float(fallback)),
                where=w.sum(1) > 0,
            ),
        )


def calibration(p, y):
    # Fixed deciles of probability, not bins learned from outcomes.
    which = np.minimum((p * 10).astype(int), 9)
    return [
        dict(
            bin=int(k),
            n=int((which == k).sum()),
            forecast=float(p[which == k].mean()),
            observed=float(y[which == k].mean()),
        )
        for k in np.unique(which)
    ]


def diagnostics(folder, record):
    """Rebuild paired predictions for display without altering saved scores."""
    _, panel = lab.source(folder)
    times, names, x = panel.block(later=True)
    deep = record["version"] == challenge.VERSION
    if deep:
        t, _ = challenge.windows(x)
        with np.load(
            challenge.paths(folder) / "predictions.npz", allow_pickle=False
        ) as f:
            q = f["q"]
    else:
        plan = json.loads((lab.paths(folder) / "plan.json").read_bytes())
        columns, _, _ = research.design(times, names, x)
    results = []
    for index, job in enumerate(record["jobs"]):
        row = {}
        results.append(row)
        if not job["n"]:
            continue
        i = names.index(job["target"])
        if deep:
            pred = challenge.probabilities(q[:, i], job)
        else:
            h = job["horizon"]
            t = np.arange(start_at(len(x)), len(x) - h, h)
            model = plan["jobs"][index]["models"][job["choice"]]
            pred = research.apply(model, columns, t)
        ok, y = outcomes(job, times, x[:, i], t)
        p = pred[ok]
        if len(y) != job["n"] or not np.isclose(
            ((p - y) ** 2).mean(),
            job["metrics"][job["choice"]]["brier"],
            rtol=0,
            atol=1e-12,
        ):
            raise ValueError("Forecast display does not match saved scores")
        row["calibration"] = calibration(p, y)
        if not deep:
            continue
        rate = job["metrics"]["rate"]["mean_probability"]
        parts = groups(times, t[ok])
        controls = row["post_hoc_controls"] = {}
        dates = np.array([times[j + 1][:10] for j in t[ok]])
        days, idx = np.unique(dates, return_inverse=True)
        # Same day draws across controls. No score or registered outcome changes.
        rng = np.random.default_rng(7312026)
        counts = np.bincount(idx)
        weights = (
            rng.multinomial(len(days), np.full(len(days), 1 / len(days)), size=2000)
            if len(days) >= 8
            else None
        )
        for name, forecast in rolling(x[t[:, None] + np.arange(-127, 1), i], job, rate):
            loss = (forecast[ok] - y) ** 2
            diff = loss - (p - y) ** 2
            interval = None
            if weights is not None:
                sims = (weights @ np.bincount(idx, weights=diff)) / (weights @ counts)
                interval = np.percentile(sims, [2.5, 97.5]).tolist()
            controls[name] = dict(
                day_interval=interval,
                days=len(days),
                advantage_supported=bool(interval and interval[0] > 0),
                brier=float(loss.mean()),
                groups=[float(diff[a].mean()) if len(a) else None for a in parts],
            )
    return results
