"""Replay every submitted French industry candidate on all post-2019 daily rows."""

import csv
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np

from verification import evaluate, freeze

ROOT = Path(__file__).parent


def run(archive):
    original = json.loads((ROOT / "engine_results.json").read_text())
    search = original["industry"]
    raw = archive.read_bytes()
    if hashlib.sha256(raw).hexdigest() != original["archive_sha256"]:
        raise ValueError("Use the identical vintage for this diagnostic.")
    with ZipFile(io.BytesIO(raw)) as source:
        [filename] = [
            name for name in source.namelist() if name.lower().endswith(".csv")
        ]
        lines = iter(source.read(filename).decode("latin-1").splitlines())
    next(line for line in lines if "Average Value Weighted Returns -- Daily" in line)
    reader = csv.reader(lines, skipinitialspace=True)
    names = [name.strip() for name in next(reader)[1:]]
    dates, rows = [], []
    start, end = search["dates"]
    plan = None
    for row in reader:
        if not row or not row[0].isdigit():
            break
        key = row[0]
        day = f"{key[:4]}-{key[4:6]}-{key[6:]}"
        if day < start:
            continue
        if day > end and plan is None:
            plan = freeze(
                search,
                dates,
                names,
                np.array(rows),
                provenance=dict(
                    kind="historical",
                    source="Kenneth French • 12 industry portfolios, daily value-weighted",
                    sha256=original["archive_sha256"],
                ),
            )
            dates, rows = [], []
        dates.append(day)
        rows.append(
            [np.nan if float(v) in (-99.99, -999) else float(v) / 100 for v in row[1:]]
        )
    if plan is None:
        raise ValueError("Archive has no later observations.")
    return evaluate(plan, dates, names, np.array(rows))


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    (ROOT / "verification_industry.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(result["start"], result["end"], result["embargo"])
    for v in result["verdicts"]:
        print(
            v["id"],
            v["status"],
            v["effect"],
            v["interval"],
            v["p_adjusted"],
            v["n_complete"],
            v["flags"],
        )
