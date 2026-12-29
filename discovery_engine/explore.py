"""Adaptive search over causal panel expressions. Only development rows enter here."""

from math import isqrt

import numpy as np

from .model import conditional, interaction, surprise_bits
from .panel import digest, replay
from .search import discover

FAMILIES = ("surprise", "volatility", "alignment", "drift", "range", "mixed")
WINDOWS = (2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24)
WIDTH = 4
VERSION = 1
FORMULAS = {
    "raw": "bar return",
    "surprise": "return minus prior mean",
    "volatility": "absolute return minus prior mean absolute return",
    "alignment": "return signed by the direction of the prior mean",
    "drift": "mean return over the trailing window ending now",
    "range": "distance from prior return midpoint, scaled by prior range",
}


def propose(names, seed, memory, parents, seen):
    """Thompson sampling with uniform control draws and local mutations."""
    rng = np.random.default_rng(seed)
    for _ in range(100):
        arm = "uniform" if rng.random() < 0.25 else "adaptive"
        if arm == "uniform":
            family = str(rng.choice(FAMILIES))
        else:

            def draw(k):
                wins, losses = memory.get(k, (0, 0))
                return rng.beta(1 + wins, 1 + losses)

            family = max(FAMILIES, key=draw)

        def term(name):
            op = str(rng.choice(FAMILIES[:-1])) if family == "mixed" else family
            return [name, op, int(rng.choice(WINDOWS))]

        parent = None
        candidates = parents.get(family, [])
        if arm == "adaptive" and candidates and rng.random() < 0.5:
            parent, original = candidates[int(rng.integers(len(candidates)))]
            terms = [t.copy() for t in original]
            i = int(rng.integers(WIDTH))
            free = sorted(set(names) - {t[0] for t in terms})
            symbol = (
                str(rng.choice(free)) if free and rng.random() < 0.5 else terms[i][0]
            )
            terms[i] = term(symbol)
            arm = "mutation"
        else:
            terms = [term(str(n)) for n in rng.choice(names, WIDTH, replace=False)]
        terms.sort()
        key = digest(terms)
        if not seen(key):
            return dict(
                version=VERSION,
                key=key,
                terms=terms,
                family=family,
                arm=arm,
                parent=parent,
                prior=list(memory.get(family, (0, 0))),
            )
    raise ValueError("No untested expression found in this draw")


def expression(x, op, w):
    """One series, one transform. No imputation, backfills or cross-block history."""
    if op == "raw":
        return x.copy()
    if op not in FORMULAS or w not in WINDOWS:
        raise ValueError("Unknown feature")
    past = np.lib.stride_tricks.sliding_window_view(
        np.pad(x, (w, 0), constant_values=np.nan), w + 1
    )[:, :-1]
    if op == "surprise":
        z = x - past.mean(axis=1)
    elif op == "volatility":
        z = np.abs(x) - np.abs(past).mean(axis=1)
    elif op == "alignment":
        z = x * np.sign(past.mean(axis=1))
    elif op == "drift":
        z = (x + past[:, 1:].sum(axis=1)) / w
    else:
        high, low = past.max(axis=1), past.min(axis=1)
        z = (x - (high + low) / 2) / np.where(high > low, high - low, np.nan)
    # Compress to a bounded signed scale for the existing event verifier.
    return np.tanh(z)


def compile_panel(recipe, times, names, x):
    if recipe["version"] != VERSION or digest(recipe["terms"]) != recipe["key"]:
        raise ValueError("Invalid expression record")
    labels = [f"{n} {op}({w})" for n, op, w in recipe["terms"]]
    if len(set(t[0] for t in recipe["terms"])) != WIDTH:
        raise ValueError("Distinct source series required")
    return (
        times,
        labels,
        np.column_stack(
            [expression(x[:, names.index(n)], op, w) for n, op, w in recipe["terms"]]
        ),
    )


def learn(report, probe):
    """Score the first development choice (including a near miss) on later development data."""
    choices = report["candidates"] or report["near_misses"]
    if not choices:
        return dict(
            win=False,
            reason="sparse" if not report["eligible"] else "unstable",
            bits=None,
        )
    first = choices[0]
    times, names, x = probe
    gap = isqrt(len(x))
    counts = np.asarray(replay(times[gap:], names, x[gap:], first["spec"])["counts"])
    base = dict(title=first["title"], candidate=first["id"], counts=counts.tolist())
    if counts.min() < 5:
        return dict(base, win=False, reason="thin cells", bits=None)
    fiber = conditional(
        counts, np.r_[0.0, np.cumsum(np.log(np.arange(1, counts.sum() + 1)))]
    )
    gain = surprise_bits(fiber, 0) - surprise_bits(fiber, first["effect"])
    if interaction(counts) * first["effect"] <= 0:
        reason = "sign reversed"
    elif gain <= 0:
        reason = "no score gain"
    else:
        reason = "score gain"
    return dict(base, win=reason == "score gain", reason=reason, bits=float(gain))


def develop(recipe, times, names, x):
    """Search the first three quarters of the prefix. Reserve its last quarter for learning."""
    cut = 3 * len(times) // 4
    train = compile_panel(recipe, times[:cut], names, x[:cut])
    report = discover(*train)
    probe = compile_panel(recipe, times[cut:], names, x[cut:])
    return train, report, learn(report, probe)
