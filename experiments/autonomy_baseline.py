"""Exploratory paired economic benchmark. Does complexity beat a fixed rule?"""

from collections import defaultdict
from multiprocessing import get_context
from pathlib import Path
import json

import numpy as np

from discovery_engine import explore
from experiments.autonomy_bench import DATES, STEPS
from triptych import autonomy
from triptych.panel import Panel
from verification import economics

STRENGTHS = (0.0, 0.08, 0.52)


def generate(seed, strength):
    x = np.random.default_rng(seed).normal(size=(len(DATES), 4))
    for i in range(2, len(x)):
        x[i] += strength * x[i - 2]
    return Panel(DATES, list("ABCD"), x * 0.01)


def paired(panel, recipe):
    # Freeze adaptive training choices before touching either replay score.
    frozen, feedback = autonomy.develop(panel, recipe, "economics", "simulation")
    times, names, x = panel.block(later=True)
    features = explore.compile_panel(recipe, times, names, x)[2]
    raw = autonomy.inputs(recipe, names, x)
    winner = frozen["strategy"]["winner"]

    def score(series, policy, hold):
        positions = economics.positions(series, policy)
        gross, turnover, _, _ = economics.path(times, raw, positions, hold)
        return float(np.mean(gross * 10000 - 5 * turnover))

    return dict(
        winner=winner,
        learn=score(features, winner["policy"], winner["hold"]),
        simple=score(raw, "follow", 1),
        feedback=feedback["win"],
    )


def sequence(args):
    strength, repeat = args
    memory = defaultdict(lambda: [0, 0])
    parents = defaultdict(list)
    rows = []
    for i in range(STEPS):
        seed = 3000000 + repeat * 1000 + i
        panel = generate(seed, strength)
        recipe = explore.propose(
            panel.names, seed + 40000, memory, parents, lambda _: False
        )
        row = paired(panel, recipe)
        memory[recipe["family"]][int(not row["feedback"])] += 1
        if row["feedback"]:
            parents[recipe["family"]].append((seed, recipe["terms"]))
        rows.append(dict(strength=strength, seed=seed, terms=recipe["terms"], **row))
    return rows


if __name__ == "__main__":
    with get_context("spawn").Pool(3) as pool:
        batches = pool.map(sequence, [(s, r) for s in STRENGTHS for r in range(4)])
    rows = [row for batch in batches for row in batch]
    Path("experiments/autonomy_baseline.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in rows)
    )
    for s in STRENGTHS:
        data = [r for r in rows if r["strength"] == s]
        print(
            s,
            len(data),
            "mean daily bp (adaptive, simple)",
            *(
                round(float(np.mean([r[k] for r in data])), 3)
                for k in ("learn", "simple")
            ),
            "adaptive higher",
            sum(r["learn"] > r["simple"] for r in data),
        )
