"""Reconcile the historical v2, v3 and v4 pilot against its error decomposition."""

from contextlib import closing
from dataclasses import replace
from pathlib import Path
import json
import numpy as np
from triptych import autonomy, links
from discovery_engine import calibration


def decompose(db):
    results = []
    for case in map(json.loads, open("experiments/liquid_pilot.jsonl")):
        i = case["study"]
        record = links.evidence(db, i, True)
        f = links.frame(db, record)
        v = case["version"]
        if v == 2:
            f = replace(f, tape=None, driver_tape=None)
        plan = links.fit(f, case["seed"], [], v)
        n = len(f.times) // 2
        scales = calibration.fit(f.block(n * 3 // 4, n), plan)
        rows = calibration.evaluate(f.block(n, None), scales)
        for r, old in zip(rows, case["forecasts"], strict=True):
            assert (
                r["pair"] == old["pair"]
                and r["expression"] == old["expression"]
                and abs(r["raw"] - old["lift"]) < 1e-10
            )
            results.append(dict(id=i, version=v, **r))
    return results


if __name__ == "__main__":
    with closing(autonomy.connect(read=True)) as db:
        rows = decompose(db)
    for v in (2, 3, 4):
        entries = [r for r in rows if r["version"] == v]
        print(
            v,
            len(entries),
            {
                k: float(np.mean([r[k] for r in entries]))
                for k in ("train_gain", "alignment", "penalty", "raw", "lift")
            },
        )
    Path("experiments/decomposition.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, allow_nan=False) + "\n" for r in rows)
    )
