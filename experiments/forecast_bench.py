"""Paired, seeded falsification experiments. No live provider or model download."""

from datetime import date, timedelta
from collections import Counter
import json
import numpy as np
from triptych.panel import Panel
from triptych.lab import freeze, evaluate

SCENARIOS = ("noise", "common", "lead", "xor", "spillover", "persistence", "reversal")
DAYS = [(date(2000, 1, 1) + timedelta(days=i)).isoformat() for i in range(3200)]


def fixture(seed, case):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(len(DAYS), 4))
    if case == "common":
        x += rng.normal(size=(len(x), 1))
    elif case == "lead":
        x[1:, 2] += 0.55 * x[:-1, 0]
    elif case == "xor":
        x[1:, 2] += 0.65 * np.sign(x[:-1, 0] * x[:-1, 1])
    elif case == "spillover":
        x[1:, 2] *= np.where(abs(x[:-1, 0]) > 0.67, 2.0, 0.5)
    elif case == "persistence":
        for i in range(1, len(x)):
            x[i, 2] *= 2.0 if abs(x[i - 1, 2]) > 0.67 else 0.5
    elif case == "reversal":
        x[1:, 2] += (
            0.55 * x[:-1, 0] * np.where(np.arange(1, len(x)) < len(x) // 2, 1.0, -1.0)
        )
    elif case != "noise":
        raise ValueError(case)
    return Panel(DAYS, list("ABCD"), x * 0.01)


def trial(seed, case):
    p = fixture(seed, case)
    results = evaluate(freeze(p, None), *p.block(later=True))
    goal = "magnitude" if case in ("spillover", "persistence") else "direction"
    row = next(
        j
        for j in results
        if j["target"] == "C" and j["horizon"] == 1 and j["goal"] == goal
    )
    gains = [
        f"{j['target']}/{j['goal']}/{j['horizon']}/{j['status']}"
        for j in results
        if j["status"] in ("incremental gain", "history gain")
    ]
    return dict(
        seed=seed,
        case=case,
        choice=row["choice"],
        status=row["status"],
        gains=gains,
        loss={m: s["brier"] for m, s in row["metrics"].items()},
    )


if __name__ == "__main__":
    import multiprocessing as mp

    trials = [(8000 + i, case) for case in SCENARIOS for i in range(100)]
    with mp.get_context("spawn").Pool(3) as pool:
        rows = pool.starmap(trial, trials)
    with open("experiments/forecast_trials.jsonl", "w") as f:
        for row in rows:
            print(json.dumps(row, sort_keys=True), file=f)
    for case in SCENARIOS:
        subset = [r for r in rows if r["case"] == case]
        print(
            case,
            dict(Counter(r["status"] for r in subset)),
            sum(bool(r["gains"]) for r in subset),
            dict(Counter(r["choice"] for r in subset)),
        )
