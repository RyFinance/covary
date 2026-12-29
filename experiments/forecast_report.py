"""Build an aggregate-only, complete fixed-panel scorecard from local bundles."""

import json
from collections import Counter
from pathlib import Path

from triptych import adaptive, challenge, lab
from triptych.run import encode

PANELS = (
    "crypto-5m-2026q4-through-dec24",
    "20261227-021205-855269",
    "20261227-021212-689555",
    "20261227-021220-189046",
    "instance-0295194aedd5-0001",
    "instance-507616c7f767-0001",
    "instance-556175df6bab-0001",
    "instance-5e02b7502aa1-0001",
    "instance-f675991e04f0-0001",
)


def summary(record, diagnostics):
    rows = []
    for job, extra in zip(record["jobs"], diagnostics, strict=True):
        row = {
            k: job[k]
            for k in (
                "target",
                "goal",
                "horizon",
                "choice",
                "selected",
                "threshold",
                "n",
                "status",
                "possible",
                "frequency",
                "coverage80",
                "group_n",
            )
            if k in job
        }
        row["brier"] = {k: v["brier"] for k, v in job.get("metrics", {}).items()}
        for k, v in extra.get("post_hoc_controls", {}).items():
            row.setdefault("post_hoc", {})[k] = dict(
                brier=v["brier"],
                positive=sum(g is not None and g > 0 for g in v["groups"]),
            )
        row["contrasts"] = {}
        for k, c in job.get("comparisons", {}).items():
            p = c["p_adjusted"]
            row["contrasts"][k] = dict(
                gain=c["mean"],
                positive=c["positive"],
                interval=c["interval"],
                within=p,
                nine_panels=None if p is None else min(1.0, len(PANELS) * p),
            )
        rows.append(row)
    return dict(
        version=record["version"],
        family=record["family"],
        counts=dict(Counter(j["status"] for j in rows)),
        rows=rows,
    )


def panel(key):
    folder = Path("runs") / key
    challenge.reproduce(folder)
    base = lab.read(folder)
    deep = challenge.read(folder)
    m = json.loads((folder / "manifest.json").read_bytes())
    return dict(
        run=key,
        source=m["source"]["market"],
        panel=m["panel"],
        input=base["input"],
        plan=base["plan"],
        attempted=base["attempted"],
        revision=deep["revision"],
        runtime=deep["runtime"],
        origins=deep["origins"],
        prefix=summary(base, adaptive.diagnostics(folder, base)),
        chronos=summary(deep, adaptive.diagnostics(folder, deep)),
    )


def main():
    reports = [panel(key) for key in PANELS]
    record = dict(
        kind="historical",
        notes="Overlapping panels. Nine-panel sensitivity and rolling controls are post hoc. No prospective confirmation.",
        panels=reports,
    )
    Path("experiments/forecast_results.json").write_bytes(encode(record))
    for model in ("prefix", "chronos"):
        print(model, Counter(j["status"] for r in reports for j in r[model]["rows"]))
    print("attempted", sum(r["attempted"] for r in reports))
    print("sampled origins", sum(r["origins"] for r in reports))
    for r in reports:
        print(r["run"], r["chronos"]["counts"])


if __name__ == "__main__":
    main()
