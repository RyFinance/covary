"""Paired synthetic and provider-backed experiments. No prices in reports."""

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import numpy as np

from discovery_engine import equations as eq
from experiments.cross_market import synthetic
from triptych import links
from verification import execution
from verification.equation_audit import forecast_checks


def world(case, seed):
    panel = synthetic("noise" if case == "volume" else case, seed)
    rng = np.random.default_rng(seed + 300000)
    driver_volume = rng.lognormal(14, 0.6, panel.external.shape)
    if case == "volume":
        signal = np.tanh((np.log(driver_volume[:, 0]) - 14) / 0.6)
        panel.raw[3:] += (signal[1:-2] + 0.8 * signal[:-3])[:, None] * np.linspace(
            -0.015, 0.015, 6
        )

    def bars(x, v):
        prices = 100 * np.cumprod(1 + x, axis=0)
        o = prices / (1 + x)
        missing = np.full_like(x, np.nan)
        return np.stack(
            [
                prices,
                o,
                np.maximum(prices, o) * 1.001,
                np.minimum(prices, o) * 0.999,
                v,
                missing,
                missing,
                missing,
                missing,
            ],
            axis=-1,
        )

    return replace(
        panel,
        tape=bars(panel.raw, rng.lognormal(14, 0.6, panel.raw.shape)),
        driver_tape=bars(panel.external, driver_volume),
    )


def evaluate(frame, seed, version, ident=1):
    block = frame if version >= 3 else replace(frame, tape=None, driver_tape=None)
    p = links.fit(block, seed, [], version)
    audit = links.replay(block, p, ident)
    later = frame.block(len(frame.times) // 2, None)
    comp = forecast_checks(p, later, ident)
    w = np.zeros_like(later.raw)
    for c in p["selected"]:
        m = p["tests"][c["index"]]
        pred = eq.predict(m, later, eq.history(later), eq.state(later))
        w += c["weight"] * eq.orders(later, m, pred)
    scenarios = execution.scenarios(later, w)
    return dict(
        seed=seed,
        version=version,
        attempts=p["attempted"],
        development=p["passed"],
        verdict=audit["verdict"],
        reasons=audit["reasons"],
        forecasts=comp,
        fixed=audit.get("net", {}).get("returns", {}).get("5"),
        execution=scenarios,
    )


def save(rows, name):
    Path("experiments/" + name + ".jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, allow_nan=False) + "\n" for r in rows)
    )
    print(
        Counter(
            (r["case"], r["version"]) for r in rows if r["verdict"] == "research lead"
        )
    )


if __name__ == "__main__":
    rows = []
    for case in ("noise", "shared", "linear", "product", "regime", "break", "volume"):
        for seed in range(94000, 94016):
            p = world(case, seed)
            for v in (2, 3):
                rows.append(dict(case=case, **evaluate(p, seed, v)))
    save(rows, "liquid_challenge")
