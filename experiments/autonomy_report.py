"""Rebuild a fixed early cohort from local snapshots. Never publish prices or keys."""

from contextlib import closing
from pathlib import Path
import json
from collections import Counter
from triptych import autonomy as a, research_records as records


def build(db, last=52):
    rows = []
    for k in range(1, last + 1):
        rec = records.evidence(db, k)
        row = {
            key: rec[key]
            for key in (
                "id",
                "created",
                "feed",
                "sha",
                "recipe",
                "objective",
                "phase",
                "lesson",
                "attempted",
                "submitted",
                "problem",
            )
        }
        rows.append(row)
        if rec["phase"] != "done":
            continue
        a.reproduce(db, k)
        e = rec["economics"]
        row.update(
            plan_id=rec["plan_id"],
            policy=rec["strategy"]["winner"],
            verdicts=[
                dict(id=v["id"], status=v["status"], within=v["p_adjusted"])
                for v in rec["association"]["verdicts"]
            ],
            risk=e["status"],
            net=e.get("net"),
            simple_control=rec.get("simple_control"),
            stress=rec["sensitivity"],
        )
    return rows


if __name__ == "__main__":
    with closing(a.connect(read=True)) as db:
        rows = build(db)
    Path("experiments/autonomy_pilot.jsonl").write_text(
        "".join(json.dumps(j, sort_keys=True, allow_nan=False) + "\n" for j in rows)
    )
    print(Counter(r.get("risk") for r in rows))
    print(Counter(r["stress"]["portfolio"]["status"] for r in rows))
    print(Counter(v["status"] for r in rows for v in r["verdicts"]))
    print(Counter(r["recipe"]["arm"] for r in rows))
