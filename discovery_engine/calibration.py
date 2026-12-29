"""Fit signal magnitudes on feedback only. Never fit to historical replay."""

import numpy as np
from . import equations as eq
from verification import family


def errors(frame, model, env, z):
    full = eq.predict(model, frame, env, z)
    base = eq.predict(model, frame, env, z, "self")
    y = eq.spread(frame, model["pair"])
    valid = np.isfinite(full[:-2]) & np.isfinite(y[1:-1]) & np.isfinite(y[2:])
    return valid, (y[2:] - base[:-2])[valid], (full - base)[:-2][valid]


def fit(feedback, plan):
    env, z = eq.history(feedback), eq.state(feedback)
    models = []
    for r in plan["feedback"]:
        m = plan["tests"][r["index"]]
        _, err, dx = errors(feedback, m, env, z)
        energy = dx @ dx
        scale = 0.0
        if len(dx) >= 32 and energy > 1e-16:
            coef = (dx @ err) / energy
            se = np.linalg.norm(dx * (err - coef * dx)) / energy
            scale = float(np.clip(coef - se, 0, 1))
        models.append(dict(scale=scale, feedback_rows=len(dx), model=m))
    return models


def evaluate(frame, models):
    env, z = eq.history(frame), eq.state(frame)
    _, idx = np.unique([t[:10] for t in frame.times], return_inverse=True)
    rows = []
    for entry in models:
        model = entry["model"]
        k = entry["scale"]
        valid, err, dx = errors(frame, model, env, z)
        den = err @ err
        alignment = penalty = lift = raw = None
        if den > 0:
            alignment = float(2 * (err @ dx) / den)
            penalty = float((dx @ dx) / den)
            raw = alignment - penalty
            lift = k * alignment - k * k * penalty
        delta = k * dx * (2 * err - k * dx)
        daily = np.bincount(idx[2:][valid], weights=delta, minlength=int(idx[-1]) + 1)
        test = family.grouped(daily)
        rows.append(
            dict(
                pair=model["pair"],
                expression=eq.formula(model["tree"]),
                region=model["region"],
                n=len(dx),
                train_gain=model["gain"],
                scale=k,
                alignment=alignment,
                penalty=penalty,
                raw=raw,
                lift=lift,
                test=test,
            )
        )
    return rows
