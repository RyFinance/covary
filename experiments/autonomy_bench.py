"""Paired policy comparison on new synthetic panels. No quotes or real holdout."""

from collections import defaultdict, Counter
from datetime import date, timedelta
from pathlib import Path
import json
from multiprocessing import get_context

import numpy as np

from discovery_engine import explore
from triptych import autonomy
from verification import stress
import argparse
from triptych.panel import Panel

DATES = [(date(2001, 1, 1) + timedelta(days=i)).isoformat() for i in range(3200)]
WORLDS = ("noise", "common", "lead", "interaction", "reversal")
STEPS = 32


def world(case, seed):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(len(DATES), 4))
    if case == "common":
        x += rng.normal(size=(len(x), 1))
    elif case == "interaction":
        x[:, 2] += 1.4 * np.sign(x[:, 0] * x[:, 1])
    elif case in ("lead", "reversal"):
        for i in range(2, len(x)):
            strength = -0.52 if case == "reversal" and i >= len(x) // 2 else 0.52
            x[i] += strength * x[i - 2]
    elif case != "noise":
        raise ValueError(case)
    return Panel(DATES, list("ABCD"), x * 0.01)


def experiment(args):
    case, repeat, fresh = args
    memory = defaultdict(lambda: [0, 0])
    parents = defaultdict(list)
    rows = []
    for i in range(STEPS):
        seed = 100000 + 900000 * int(fresh) + repeat * 1000 + i
        panel = world(case, seed)
        objective = "structure" if case == "interaction" else "economics"
        for policy in ("learn", "random"):
            if policy == "learn":
                recipe = explore.propose(
                    panel.names, seed + 40000, memory, parents, lambda _: False
                )
            else:
                # Independent uniform draws from the same grammar.
                k = seed + 70000
                while True:
                    recipe = explore.propose(panel.names, k, {}, {}, lambda _: False)
                    if recipe["arm"] == "uniform":
                        break
                    k += 1000000
            f, c = autonomy.develop(panel, recipe, objective, "simulation")
            if policy == "learn":
                memory[recipe["family"]][int(not c["win"])] += 1
                if c["win"]:
                    parents[recipe["family"]].append((seed, recipe["terms"]))
            result = autonomy.judge(panel, f)
            econ = result["economics"]
            ev = result["association"]
            extra = {}
            if fresh:
                times, names, x = panel.block(later=True)
                features = explore.compile_panel(recipe, times, names, x)[2]
                extra["stress"] = stress.portfolio(
                    i + 1,
                    times,
                    autonomy.inputs(recipe, names, x),
                    features,
                    f["strategy"],
                    econ,
                )["status"]
                extra["association_sensitivity"] = sum(
                    v["status"] == "consistent"
                    and v["p_adjusted"] * (i + 1) * (i + 2) <= 0.05
                    for v in ev["verdicts"]
                )
            rows.append(
                dict(
                    **extra,
                    case=case,
                    seed=seed,
                    step=i,
                    policy=policy,
                    family=recipe["family"],
                    draw=recipe["arm"],
                    development=c["reason"],
                    risk=econ["status"],
                    net=econ.get("net", {}).get("returns", {}).get("2"),
                    consistent=sum(v["status"] == "consistent" for v in ev["verdicts"]),
                    submitted=ev["n_submitted"],
                )
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true")
    fresh = parser.parse_args().fresh
    with get_context("spawn").Pool(3) as pool:
        batches = pool.map(
            experiment, [(case, r, fresh) for case in WORLDS for r in range(4)]
        )
    rows = [j for batch in batches for j in batch]
    Path(
        "experiments/autonomy_stress.jsonl"
        if fresh
        else "experiments/autonomy_trials.jsonl"
    ).write_text("".join(json.dumps(j, sort_keys=True) + "\n" for j in rows))
    for case in WORLDS:
        for policy in ("learn", "random"):
            data = [r for r in rows if r["case"] == case and r["policy"] == policy]
            print(
                case,
                policy,
                len(data),
                sum(r["consistent"] > 0 for r in data),
                dict(Counter(r["risk"] for r in data)),
                sum(r.get("stress") == "research lead" for r in data),
                sum(r.get("association_sensitivity", 0) > 0 for r in data),
            )
