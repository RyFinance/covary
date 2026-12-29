"""Replay the fixed eight historical allocations without modifying the research library."""

from contextlib import closing
from pathlib import Path
import json
from triptych import autonomy, links, reserve


def run(db):
    for i in (131, 135, 136, 138, 139, 140, 143, 146):
        row = links.evidence(db, i, True)
        f = links.frame(db, row)
        training = reserve.train(f, row["development"], True)
        mid = len(f.times) // 2
        result = reserve.evaluate(f.block(mid, None), training)
        yield dict(
            id=i,
            target=row["target"],
            start=f.times[mid + 63],
            end=f.times[-1],
            training=training["allocation"],
            report=result["allocation"],
        )


if __name__ == "__main__":
    with closing(autonomy.connect(read=True)) as db:
        entries = list(run(db))
    Path("experiments/allocation.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True, allow_nan=False) + "\n" for r in entries)
    )
