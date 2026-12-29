"""Precommitted synthetic tests. Run with python -m experiments.verification_bench."""

from collections import Counter
from datetime import date, timedelta
from itertools import combinations, product
import json
from math import sqrt
from pathlib import Path

import numpy as np
from discovery_engine import discover
from verification import evaluate, freeze
from verification.statistics import assess, effect, fit_proxy

N = 2000
NAMES = list("ABCDE")
DAYS = [(date(2000, 1, 1) + timedelta(days=i)).isoformat() for i in range(2 * N)]
WORLDS = [
    "iid",
    "persistent",
    "pair",
    "latent",
    "availability",
    "weak",
    "strong",
    "lagged",
    "disappears",
    "reverses",
    "gaussian",
]
OUT = Path(__file__).parent
REPS = 100


def simulate(world, seed):
    rng = np.random.default_rng([83719, WORLDS.index(world), seed])
    x = rng.normal(size=(2 * N, 5))
    if world == "persistent":
        # Independent stationary Gaussian AR(1) columns.
        for t in range(1, len(x)):
            x[t] = 0.85 * x[t - 1] + sqrt(1 - 0.85**2) * x[t]
    if world == "pair":
        x[:, 1] = 0.7 * x[:, 0] + sqrt(1 - 0.7**2) * x[:, 1]
    if world == "gaussian":
        x = 0.8 * rng.normal(size=(len(x), 1)) + 0.6 * x
    if world == "latent":
        state = rng.random((len(x), 1)) < 0.25
        signs = rng.random(x.shape) < np.where(state, 0.88, 0.25)
        x = np.abs(x) * np.where(signs, 1, -1)
    if world == "availability":
        suppress = (x[:, :3].prod(axis=1) < 0) & (rng.random(len(x)) < 0.55)
        x[suppress, 2] = np.nan
    if world in ("strong", "weak", "lagged", "disappears", "reverses"):
        context = np.sign(x[:, 2])
        if world == "lagged":
            context = np.r_[1, np.where(np.abs(x[:-1, 2]) > 0.67448975, 1, -1)]
        p = np.full(len(x), 0.56 if world == "weak" else 0.68)
        if world == "disappears":
            p[N:] = 0.5
        if world == "reverses":
            p[N:] = 0.32
        x[:, 1] = (
            np.abs(x[:, 1])
            * np.sign(x[:, 0])
            * context
            * np.where(rng.random(len(x)) < p, 1, -1)
        )
    return x * 0.01


def target(events, world):
    actual = {(e["series"], e["transform"], e["lag"]) for e in events}
    if world == "lagged":
        return actual == {("A", "return", 0), ("B", "return", 0), ("C", "absolute", 1)}
    if world in ("weak", "strong", "availability", "disappears", "reverses"):
        return actual == {(s, "return", 0) for s in "ABC"}
    return None


def pair_search(x):
    # A pair model can recover sign association, but cannot identify parity.
    pairs = list(combinations(range(5), 2))

    def phi(a, b):
        mask = np.isfinite(x[:, [a, b]]).all(axis=1)
        return float(np.corrcoef(x[mask, a] > 0, x[mask, b] > 0)[0, 1])

    best = max(pairs, key=lambda pair: abs(phi(*pair)))
    return "".join(NAMES[i] for i in best)


def naive(x):
    # Unrestricted, unfiltered highest |log interaction| / iid delta SE.
    # No significance is ascribed to that ranking.
    cuts = np.nanmedian(abs(x[: N // 4]), axis=0)
    features = np.stack((x > 0, np.abs(x) > cuts), axis=2).astype(int)
    features[~np.isfinite(x)] = -10
    best = -1
    for lag in (0, 1):
        triples = (
            combinations(range(5), 3)
            if not lag
            else ((*pair, k) for pair in combinations(range(5), 2) for k in range(5))
        )
        for i, j, k in triples:
            for a, b, c in product(range(2), repeat=3):
                code = (
                    4 * features[lag:, i, a]
                    + 2 * features[lag:, j, b]
                    + features[: N - lag, k, c]
                )
                counts = np.bincount(code[code >= 0], minlength=8)
                value = effect(counts)
                z = abs(value) / np.sqrt(np.sum(1 / (counts + 0.5)))
                if z > best:
                    best = z
                    events = [
                        dict(
                            series=NAMES[s],
                            transform=("return", "absolute")[t],
                            threshold=float(cuts[s]) if t else 0.0,
                            lag=offset,
                        )
                        for s, t, offset in ((i, a, 0), (j, b, 0), (k, c, lag))
                    ]
                    champion = dict(
                        id="unfiltered", spec=dict(events=events), effect=value
                    )
    champion["proxy_cutoff"] = fit_proxy(champion["spec"]["events"], NAMES, x)
    return champion


def trial(world, seed):
    x = simulate(world, seed)
    prefix = DAYS[:N], NAMES, x[:N].copy()
    search = discover(*prefix)
    plan = freeze(
        search, *prefix, provenance=dict(kind="simulation", source=f"{world}/{seed}")
    )
    candidate = naive(x[:N])
    pair = pair_search(x[:N])
    suffix = DAYS[N:], NAMES, x[N:]
    result = evaluate(plan, *suffix)
    baseline = assess(candidate, *suffix, 1, 0.05, False)

    def compact(item, verdict):
        events = item["spec"]["events"]
        return dict(
            events=[[e["series"], e["transform"], e["lag"]] for e in events],
            target=target(events, world),
            status=verdict["status"],
            effect=verdict["effect"],
            p=verdict["p_adjusted"],
            flags=verdict["flags"],
        )

    return dict(
        world=world,
        seed=seed,
        pair=pair,
        search={
            k: search[k]
            for k in (
                "attempted",
                "eligible",
                "stable",
                "binary_pass",
                "fit_failures",
                "qualifying",
            )
        },
        engine=[
            compact(item, v)
            for item, v in zip(plan["family"], result["verdicts"], strict=True)
        ],
        baseline=compact(candidate, baseline),
    )


def interval(k, n):
    z = 1.959963984540054
    mid = (k + z * z / 2) / (n + z * z)
    margin = z * sqrt(k * (1 - k / n) + z * z / 4) / (n + z * z)
    return [round(max(0, mid - margin), 5), round(min(1, mid + margin), 5)]


def summarize(rows):
    totals = Counter()
    outcomes = Counter()
    for row in rows:
        items = row["engine"]
        top = items[:1]
        base = [row["baseline"]]
        totals["engine_selected"] += bool(items)
        totals["pair_AB"] += row["pair"] == "AB"
        outcomes.update(item["status"] for item in items)
        for name, group in (("engine", items), ("first", top), ("baseline", base)):
            ok = [item for item in group if item["status"] == "consistent"]
            totals[name + "_agrees"] += bool(ok)
            if row["baseline"]["target"] is not None:
                totals[name + "_target"] += any(item["target"] for item in group)
                totals[name + "_target_agrees"] += any(item["target"] for item in ok)
    return dict(
        panels=len(rows),
        counts=dict(totals),
        engine_verdicts=dict(outcomes),
        wilson95={key: interval(k, len(rows)) for key, k in totals.items()},
    )


if __name__ == "__main__":
    summary = {}
    with (OUT / "verification_trials.jsonl").open("w") as log:
        for world in WORLDS:
            rows = []
            for seed in range(REPS):
                row = trial(world, seed)
                print(
                    json.dumps(row, allow_nan=False, separators=(",", ":")),
                    file=log,
                    flush=True,
                )
                rows.append(row)
            summary[world] = summarize(rows)
            print(world, summary[world]["counts"], flush=True)
    (OUT / "verification_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
