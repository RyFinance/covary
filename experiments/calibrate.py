"""Matched historical errors on the previously published cohort."""

from contextlib import closing
from pathlib import Path
import json
from triptych import autonomy, links
from discovery_engine import calibration


def run(db):
    rows = []
    for i in json.loads(Path("experiments/liquid_ids.json").read_text()):
        record = links.evidence(db, i, True)
        f = links.frame(db, record)
        mid = len(f.times) // 2
        calibrated = calibration.fit(f.block(mid * 3 // 4, mid), record["development"])
        comparisons = calibration.evaluate(f.block(mid, None), calibrated)
        for c, prior in zip(comparisons, record["forecasts"], strict=True):
            assert c["pair"] == prior["pair"] and abs(c["raw"] - prior["lift"]) < 1e-10
            rows.append(
                dict(id=i, target=record["target"], driver=record["driver"], **c)
            )
    return rows


if __name__ == "__main__":
    with closing(autonomy.connect(read=True)) as db:
        rows = run(db)
    Path("experiments/calibration.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in rows)
    )
