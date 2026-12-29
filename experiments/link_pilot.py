"""Export summaries only. No licensed bar histories or service credentials."""

from contextlib import closing
import json
from pathlib import Path
from collections import Counter
from triptych import autonomy as a, links


def export(db):
    rows = []
    for i in range(1, 73):
        rec = links.evidence(db, i)
        entry = {
            k: rec[k]
            for k in (
                "id",
                "target",
                "target_sha",
                "driver",
                "driver_sha",
                "phase",
                "attempts",
                "passed",
                "components",
                "verdict",
                "problem",
                "seed",
                "checksum",
                "parent",
            )
        }
        if rec["phase"] == "done":
            links.reproduce(db, i)
            check = rec["audit"]
            entry.update(
                signals=rec["signals"],
                forecasts=rec["forecasts"],
                reasons=check["reasons"],
                net=check.get("net"),
                members=check.get("members"),
            )
        rows.append(entry)
    return rows


if __name__ == "__main__":
    with closing(a.connect(read=True)) as db:
        rows = export(db)
    Path("experiments/link_pilot.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, allow_nan=False) + "\n" for r in rows)
    )
    print(
        Counter(r["verdict"] for r in rows),
        sum(r["attempts"] or 0 for r in rows),
        sum(r["passed"] or 0 for r in rows),
    )
    print(Counter(t for r in rows for t in r.get("reasons", [])))
