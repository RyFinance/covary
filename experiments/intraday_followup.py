"""Post hoc descriptive checks of one frozen, contemporaneous stock association.

Use the original later period and one disjoint calendar quarter. No refit,
search, trading simulation, or reuse of the prospective registry.
"""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from triptych import markets
from triptych.panel import Input, parse, digest
from triptych.run import encode
from verification.statistics import table, effect, cells

PLAN = "852399aba71782411aab840e6878ebb590fba790a1ab01c6498b9f017cd481b4"
EVENTS = [
    dict(series="GOOGL", lag=0, transform="return", threshold=0.0),
    dict(series="NVDA", lag=0, transform="return", threshold=0.0),
    dict(series="AMZN", lag=0, transform="absolute", threshold=0.0009862760733622133),
]
START = datetime.fromisoformat("2026-01-01T00:00Z")
END = datetime.fromisoformat("2026-04-01T00:00Z")


def sample(codes):
    counts = table(codes)
    # Match the search's binary definition. Zero belongs with negative returns.
    agreement = counts.reshape(4, 2)[[0, 3]].sum(axis=0)
    total = counts.reshape(4, 2).sum(axis=0)
    return dict(
        n=int(total.sum()),
        counts=counts.tolist(),
        log_contrast=effect(counts) if min(counts) >= 5 else None,
        agreement=[float(a / n) if n else None for a, n in zip(agreement, total)],
    )


def describe(times, names, values):
    ny = ZoneInfo("America/New_York")
    local = [datetime.fromisoformat(t).astimezone(ny) for t in times]
    clocks = np.array([t.hour * 60 + t.minute for t in local])
    dates = np.array([t.date() for t in local])
    codes = cells(EVENTS, names, values)
    # Fixed wall-clock cuts. Early closes stay in the observed bucket.
    strata = {
        "before_1030": clocks < 630,
        "1030_to_1500": (clocks >= 630) & (clocks < 900),
        "from_1500": clocks >= 900,
    }
    sessions = np.unique(dates[codes >= 0])
    leave_one = [sample(codes[dates != day])["log_contrast"] for day in sessions]
    return dict(
        start=times[0],
        end=times[-1],
        sessions=len(sessions),
        all=sample(codes),
        clock={k: sample(codes[mask]) for k, mask in strata.items()},
        leave_one_session_out_range=[min(leave_one), max(leave_one)]
        if leave_one and None not in leave_one
        else None,
    )


def quarter(root):
    folder = root / ".quarter-2026q1"
    if not folder.exists():
        opts = markets.spec(
            dict(
                provider="massive",
                asset="stocks",
                symbols=[e["series"] for e in EVENTS],
                interval="5m",
                days=90,
            )
        )
        key = markets.credential("massive")
        if not key:
            raise ValueError("Massive access required")
        step = timedelta(minutes=5)
        times = list(markets.slots("stocks", START, END, step))
        series = {}
        for name in opts["symbols"]:
            quotes = dict(markets.bars(opts, key, name, START, END, step))
            series[name] = {markets.stamp(t): quotes[t] for t in times if t in quotes}
            if len(series[name]) < 0.95 * len(times):
                raise ValueError(f"Incomplete quarter for {name}")
        data = markets.assemble(
            opts,
            series,
            [markets.stamp(t) for t in times],
            "5m adjusted=true, UTC bar start",
            "NYSE regular sessions",
            markets.stamp(END),
            requested_start=markets.stamp(START),
        )
        folder.mkdir(mode=0o700, parents=True)
        (folder / "input.csv").write_bytes(data.raw)
        (folder / "source.json").write_bytes(encode(data.source))
    return load(folder, json.loads((folder / "source.json").read_bytes()))


def load(folder, source):
    raw = (folder / "input.csv").read_bytes()
    if digest(raw) != source["sha256"]:
        raise ValueError("Input fingerprint mismatch")
    return parse(Input(raw, "prices", "historical", source))


def peer_control(panel, start):
    """Separate post hoc diagnostic. Retain the original AMZN condition."""
    ix = [panel.names.index(e["series"]) for e in EVENTS[:2]]
    peers = [
        j
        for j, n in enumerate(panel.names)
        if n not in {event["series"] for event in EVENTS}
    ]
    x = np.column_stack((np.ones(len(panel.times)), panel.values[:, peers]))
    y = panel.values[:, ix]
    valid = np.isfinite(x).all(axis=1) & np.isfinite(y).all(axis=1)
    valid[panel.split :] = False
    coef = np.linalg.lstsq(x[valid], y[valid], rcond=None)[0]
    later = panel.values[start:].copy()
    later[:, ix] -= x[start:] @ coef
    return sample(cells(EVENTS, panel.names, later))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("runs"))
    args = ap.parse_args()
    root = args.root
    results = dict(
        original_plan=PLAN, events=EVENTS, mode="post hoc historical sensitivity only"
    )
    original = root / "instance-5e02b7502aa1-0001"
    if original.exists():
        plan = json.loads((original / "plan.json").read_bytes())
        if plan["plan_id"] != PLAN or plan["family"][0]["spec"]["events"] != EVENTS:
            raise ValueError("Unexpected candidate")
        m = json.loads((original / "manifest.json").read_bytes())
        p = load(original, m["source"])
        e = json.loads((original / "evaluation.json").read_bytes())
        start = p.split + e["embargo"]
        result = describe(p.times[start:], p.names, p.values[start:])
        if result["all"]["counts"] != e["verdicts"][0]["counts"]:
            raise ValueError("Replay counts differ")
        results.update(
            original_later=result,
            original_input=m["source"]["sha256"],
            original_peers_residualized=peer_control(p, start),
        )
    q = quarter(root)
    if q.times[-1] >= "2026-04-01":
        raise ValueError("Unexpected window")
    results.update(
        massive_2026q1=describe(q.times, q.names, q.values),
        massive_input=digest((root / ".quarter-2026q1/input.csv").read_bytes()),
    )
    print(encode(results).decode(), end="")


if __name__ == "__main__":
    main()
