"""Synthetic challenges for cross-market symbolic regression and matched raw controls."""

import json
import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from discovery_engine import equations as eq
from verification.equation_audit import audit
from experiments.autonomy_bench import DATES


def synthetic(case, seed):
    rng = np.random.default_rng(seed)
    n = len(DATES)
    x = rng.normal(size=(n, 3))
    raw = rng.normal(size=(n, 6))
    active = (np.arange(n) // 80) % 2
    if case == "shared":
        shock = rng.normal(size=(n, 1))
        raw += shock
        x += shock
    elif case in ("linear", "product", "regime", "break"):
        signal = np.tanh(x[:, 0])
        if case == "product":
            signal = signal * np.tanh(x[:, 1])
        if case == "regime":
            signal = signal * (2 * active - 1)
            raw += active[:, None] * rng.normal(size=(n, 1)) * 3
        effect = signal[1:-2] + 0.8 * signal[:-3]
        if case == "break":
            effect[n // 2 - 3 :] *= -1
        raw[3:] += effect[:, None] * np.linspace(-1.5, 1.5, 6)
    elif case != "noise":
        raise ValueError(case)
    return eq.Frame(DATES, list("ABCDEF"), list("XYZ"), raw * 0.01, x * 0.01)


def test(case, seed, simple, version=1):
    panel = synthetic(case, seed)
    plan = eq.search(
        panel.block(0, 1200),
        panel.block(1200, 1600),
        seed,
        simple=simple,
        version=version,
    )
    outcome = audit(plan, panel.block(1600, None), 1)
    return dict(
        scenario=case,
        seed=seed,
        arm="raw" if simple else "evolved",
        fits=plan["attempted"],
        development=plan["passed"],
        components=len(plan["selected"]),
        expressions=[
            eq.formula(plan["tests"][t["index"]]["tree"]) for t in plan["selected"]
        ],
        regions=[plan["tests"][t["index"]]["region"] for t in plan["selected"]],
        verdict=outcome["verdict"],
        reasons=outcome["reasons"],
        mean_bp=outcome.get("daily_mean_5bp", 0) * 10000 if "net" in outcome else None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cost-aware", action="store_true")
    v = 2 if parser.parse_args().cost_aware else 1
    start = 77000 if v == 2 else 76000
    rows = []
    for case in ("noise", "shared", "linear", "product", "regime", "break"):
        for seed in range(start, start + 32):
            for simple in (True, False):
                rows.append(test(case, seed, simple, v))
    Path(
        "experiments/cross_cost.jsonl" if v == 2 else "experiments/cross_market.jsonl"
    ).write_text(
        "".join(json.dumps(r, sort_keys=True, allow_nan=False) + "\n" for r in rows)
    )
    print(Counter((r["scenario"], r["arm"], r["verdict"]) for r in rows))
