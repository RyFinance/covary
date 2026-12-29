"""Supplemental diagnostic calibration. Force five submissions even under the null."""

import json
from pathlib import Path

import numpy as np

from verification.statistics import assess

NAMES = list("ABCDE")
SIZE = 2000
FAMILY = ("ABC", "BCD", "CDE", "DEA", "EAB")


def trial(world, seed):
    rng = np.random.default_rng([8831, seed])
    x = rng.normal(size=(SIZE, 5))
    if world == "persistent":
        # Each independent sign process changes state with probability .075.
        signs = np.cumprod(np.where(rng.random(x.shape) < 0.075, -1, 1), axis=0)
        x = np.abs(x) * rng.choice([-1, 1], 5) * signs
    if world == "slow_switch":
        # Long-run marginal interaction zero, local conditional interaction nonzero.
        latent = rng.choice([-1, 1]) * np.cumprod(
            np.where(rng.random(SIZE) < 1 / SIZE, -1, 1)
        )
        x[:, 1] = (
            abs(x[:, 1])
            * np.sign(x[:, 0] * x[:, 2])
            * latent
            * np.where(rng.random(SIZE) < 0.65, 1, -1)
        )
    result = []
    for item in FAMILY:
        events = [
            dict(series=s, transform="return", lag=0, threshold=0.0) for s in item
        ]
        candidate = dict(
            spec=dict(events=events), id=item, effect=1.0, proxy_cutoff=0.00675
        )
        v = assess(
            candidate, list(range(SIZE)), NAMES, 0.01 * x, len(FAMILY), 0.05, False
        )
        result.append(
            (
                v["p_adjusted"] is not None and v["p_adjusted"] <= 0.05,
                v["status"] == "consistent",
                v["status"] == "insufficient",
            )
        )
    return np.any(result, axis=0).astype(int).tolist()


if __name__ == "__main__":
    output = {}
    for world in ("iid", "persistent", "slow_switch"):
        trials = [trial(world, seed) for seed in range(500)]
        counts = np.sum(trials, axis=0).tolist()
        print(world, counts, flush=True)
        output[world] = dict(
            columns=["any_two_sided", "any_consistent", "any_insufficient"],
            counts=counts,
            trials=trials,
        )
    Path(__file__).with_suffix(".json").write_text(
        json.dumps(output, separators=(",", ":")) + "\n"
    )
