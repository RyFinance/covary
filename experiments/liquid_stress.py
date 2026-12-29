"""Test false leads in clustered markets and power at the deployed search index."""

import numpy as np

from experiments.liquid_challenge import evaluate, save, world


def clustered(seed):
    f = world("noise", seed)
    rng = np.random.default_rng(seed + 500000)
    n = len(f.times)
    activity = np.empty((n, 1))
    activity[0] = 0
    for i in range(1, n):
        activity[i] = 0.97 * activity[i - 1] + rng.normal(0, 0.12)
    volatility = np.exp(np.clip(activity, -1.5, 1.5))
    market = rng.standard_t(5, (n, 1))
    for x, t in ((f.raw, f.tape), (f.external, f.driver_tape)):
        shock = market + rng.standard_t(5, x.shape)
        # Symmetric clipping keeps prices positive without changing zero conditional mean.
        x[:] = np.clip(0.005 * volatility * shock, -0.4, 0.4)
        c = 100 * np.cumprod(1 + x, axis=0)
        o = c / (1 + x)
        t[:, :, 0] = c
        t[:, :, 1] = o
        t[:, :, 2] = np.maximum(o, c) * 1.001
        t[:, :, 3] = np.minimum(o, c) * 0.999
        t[:, :, 4] *= volatility * (1 + 30 * abs(x))
    return f


if __name__ == "__main__":
    rows = []
    for case in ("noise", "shared", "linear", "product", "regime", "break", "volume"):
        for seed in range(96000, 96016):
            rows.append(
                dict(case=case, index=166, **evaluate(world(case, seed), seed, 4, 166))
            )
    for seed in range(97000, 97064):
        rows.append(
            dict(case="clustered", index=1, **evaluate(clustered(seed), seed, 4))
        )
    save(rows, "liquid_stress")
