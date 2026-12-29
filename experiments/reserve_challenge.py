"""Controlled forecast families and correlated-null stress. No provider access."""

import json
from pathlib import Path
import numpy as np
from discovery_engine import calibration
from verification import family, stress
from triptych import links
from experiments.liquid_stress import clustered
from experiments.liquid_challenge import world


def simulate(rho):
    rng = np.random.default_rng(98123)
    rejected = 0
    for _ in range(20):
        x = rng.normal(size=(100, 240, 32)) + rng.normal(size=(100, 240, 1))
        for j in range(1, 240):
            x[:, j] += rho * x[:, j - 1]
        means = x.reshape(100, 8, 30, 32).mean(2)
        t = means.mean(1) * np.sqrt(8) / means.std(1, ddof=1)
        positive = (means[:, :4].sum(1) > 0) & (means[:, 4:].sum(1) > 0)
        for row, signs in zip(t, positive):
            p = family.holm([family.tail(v) for v in row])
            rejected += int(np.any((np.array(p) <= 0.05) & signs))
    return dict(rho=rho, total=2000, positive_families=rejected)


def challenge(case, start):
    rows = []
    tests = []
    for seed in range(start, start + 8):
        f = clustered(seed) if case == "clustered" else world(case, seed)
        plan = links.fit(f, seed, [], 4)
        mid = len(f.times) // 2
        models = calibration.fit(f.block(mid * 3 // 4, mid), plan)
        checks = calibration.evaluate(f.block(mid, None), models)
        if len(checks) > 3:
            raise ValueError("Too many forecasts")
        tests.extend([c["test"] for c in checks] + [dict(p=1.0)] * (4 - len(checks)))
        rows.append(
            dict(case=case, seed=seed, attempts=plan["attempted"], forecasts=checks)
        )
    results = family.assess(tests)
    for i, r in enumerate(rows):
        slots = results[i * 4 : i * 4 + 3]
        r["holm"] = any(s["screen"] for s in slots)
        r["legacy"] = any(
            s.get("positive") and s.get("t", 0) > stress.cutoff(496 + j)
            for j, s in enumerate(slots)
        )
        r["adjusted"] = [s["adjusted"] for s in slots]
    return rows


if __name__ == "__main__":
    rows = []
    for case in ("clustered", "linear", "product", "regime", "volume", "break"):
        subset = []
        for i in range(8 if case == "clustered" else 2):
            subset.extend(challenge(case, 98000 + 8 * i))
        print(
            case,
            sum(r["legacy"] for r in subset),
            sum(r["holm"] for r in subset),
            flush=True,
        )
        rows.extend(subset)
    out = dict(rows=rows, null=[simulate(rho) for rho in [0.0, 0.85]])
    print(out["null"])
    Path("experiments/reserve_challenge.json").write_text(
        json.dumps(out, allow_nan=False, sort_keys=True, indent=2) + "\n"
    )
