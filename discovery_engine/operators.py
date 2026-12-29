"""Nonlinear trailing-window grammar. Formulas are data, never executable text."""

import numpy as np


def windows(x, n):
    return np.lib.stride_tricks.sliding_window_view(
        np.pad(x, (n - 1, 0), constant_values=np.nan), n
    )


def transform(op, a, n):
    w = windows(a, n)
    if op == "rank":
        return np.where(
            np.isfinite(w).all(1), (np.sign(a[:, None] - w)).mean(1), np.nan
        )
    if op == "shock":
        return np.tanh((a - w.mean(1)) / (1e-8 + w.std(1)))
    if op == "change":
        return np.where(np.isfinite(w).all(1), a - w[:, 0], np.nan)
    if op == "decay":
        weights = np.arange(1, n + 1)
        return w @ weights / weights.sum()
    raise ValueError("Unknown trailing transform")


def mutate(rng, parent, features, elite):
    op = rng.choice(
        [
            "rank",
            "shock",
            "decay",
            "change",
            "balance",
            "*",
            "*",
            "-",
            "+",
            "correlation",
        ]
    )
    if op in ("rank", "shock", "change", "decay"):
        return [op, parent, rng.choice([3, 5, 8, 12])]
    other = rng.choice(elite) if elite and rng.random() < 0.4 else rng.choice(features)
    return [op, parent, other]


def binary(op, a, b):
    if op == "balance":
        return (a - b) / (1e-6 + abs(a) + abs(b))
    if op == "correlation":
        x = windows(a, 8)
        y = windows(b, 8)
        x = x - x.mean(1, keepdims=True)
        y = y - y.mean(1, keepdims=True)
        return (x * y).sum(1) / np.maximum(
            1e-12, np.sqrt((x * x).sum(1) * (y * y).sum(1))
        )
    raise ValueError("Unknown binary operator")


def observables(tape, drivers, mask):
    # A driver leaf with missing fields remains unavailable, never filled with zero.
    result = {}
    for i, name in enumerate(drivers):
        c, o, h, l, v, n, vw, bid, ask = tape[:, i, :].T.copy()
        for a in (c, o, h, l, v, n, vw, bid, ask):
            a[mask] = np.nan
        result[name + ".pressure"] = (2 * c - h - l) / np.where(h > l, h - l, np.nan)
        result[name + ".range"] = np.tanh(100 * (h - l) / c)
        result[name + ".body"] = np.tanh(100 * (c / o - 1))
        result[name + ".volume"] = transform("shock", np.log(v), 8)
        result[name + ".trades"] = transform("shock", np.log(n), 8)
        result[name + ".vwap"] = np.tanh(100 * (c / vw - 1))
        result[name + ".spread"] = np.tanh(1000 * (ask - bid) / (0.5 * (bid + ask)))
    return result
