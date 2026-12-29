"""Post hoc diagnostic. Preserve every offset and every omission, never select on them."""

import json
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import numpy as np
from discovery_engine.allocation import simulate, CONTROL, HOLD
from triptych import links, autonomy


def compare(f, policy):
    rows = {}
    for name, rule in [("chosen", policy), ("equal", CONTROL), ("hold", HOLD)]:
        daily, r = simulate(f, rule)

        # Withdraw a fixed amount every 21 sessions. Same net return path,
        # ignores trading caused by withdrawals and changes to scale.
        def cashflow(path):
            nav = 1.0
            for i, x in enumerate(path):
                nav = max(0.0, nav * np.exp(x) - (0.04 / 12 if i % 21 == 20 else 0.0))
            return float(nav)

        rows[name] = dict(
            annual=r["annual"],
            drawdown=r["drawdown"],
            terminal=cashflow(daily),
            reverse_order=cashflow(daily[::-1]),
        )
    return rows


def run(db):
    for row in map(json.loads, open("experiments/allocation.jsonl")):
        if row["report"]["status"] != "stress survivor":
            continue
        frame = links.frame(db, links.evidence(db, row["id"]))
        f = frame.block(len(frame.times) // 2, None)
        choice = row["training"]["choice"]
        for shift in range(choice["interval"]):
            yield dict(
                id=row["id"], offset=shift, **compare(f.block(shift, None), choice)
            )
        for i, name in enumerate(f.assets):
            keep = [j for j in range(len(f.assets)) if j != i]
            sub = replace(
                f,
                assets=[f.assets[j] for j in keep],
                raw=f.raw[:, keep],
                tape=f.tape[:, keep],
            )
            yield dict(id=row["id"], omit=name, **compare(sub, choice))


if __name__ == "__main__":
    with closing(autonomy.connect(read=True)) as db:
        entries = list(run(db))
    Path("experiments/fragility.jsonl").write_text(
        "".join(json.dumps(x, sort_keys=True, allow_nan=False) + "\n" for x in entries)
    )
    print(entries[0])
    for key in ["offset", "omit"]:
        diffs = [
            e["chosen"]["annual"] - max(e["equal"]["annual"], e["hold"]["annual"])
            for e in entries
            if key in e
        ]
        print(
            key,
            len(diffs),
            sum(d > 0 for d in diffs),
            min(diffs),
            np.median(diffs),
            max(diffs),
        )
