"""Run from repository root with python -m experiments.engine_bench.

No holdout or network access. Optional industry argument takes the unmodified
French library daily 12-industry ZIP. Timing is printed separately on stderr.
"""

import argparse
import csv
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import sys
import time
import zipfile

import numpy as np

from discovery_engine import discover, replay
from discovery_engine.model import interaction
from discovery_engine.panel import encode, groups, projections


def dates(n):
    return (np.datetime64("2000-01-01") + np.arange(n)).astype(str).tolist()


def simulate(kind, seed, n=2400):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, 5))
    if kind == "one_factor":
        x = 0.75 * rng.normal(size=(n, 1)) + 0.65 * x
    elif kind == "coarsening":
        # Given signed size of C, A and B signs are conditionally independent.
        for i in (0, 1):
            copy = (np.abs(x[:, 2]) > 0.67449) & (rng.random(n) < 0.82)
            x[copy, i] = np.copysign(np.abs(x[copy, i]), x[copy, 2])
    elif kind in ("lagged", "weak", "burst"):
        # C's *previous* magnitude gates a sign reversal. No edge in
        # expected individual sign or unconditional A/B concordance.
        gate = np.abs(x[:-1, 2]) > 0.67449
        prob = {"lagged": 0.75, "weak": 0.56, "burst": 0.95}[kind]
        active = np.ones(n - 1, dtype=bool)
        if kind == "burst":
            active = (np.arange(1, n) >= n // 4) & (np.arange(1, n) < n // 2)
        agree = gate == (rng.random(n - 1) < prob)
        sign = np.sign(x[1:, 0]) * np.where(agree, 1, -1)
        x[1:, 1] = np.where(active, np.abs(x[1:, 1]) * sign, x[1:, 1])
    elif kind != "iid":
        raise ValueError(kind)
    return dates(n), list("ABCDE"), x * 0.01


def pooled_baseline(names, x):
    """Simple pooled squared Wald score. Same cuts and search charge; no time check."""
    states, past, _ = encode(x, len(x) // 4)
    maps = [np.stack([m for _, _, m in projections(lag)]) for lag in [0, 1]]
    top = 0
    for (a, b, c), lag in groups(names):
        code = 16 * states[a] + 4 * states[b] + (past if lag else states)[c]
        tables = np.bincount(code, minlength=64)[:64] @ maps[lag]
        wald = interaction(tables) ** 2 / np.sum(1 / (tables + 0.5), axis=1)
        top = max(top, wald.max())
    p = len(names)
    attempts = 8 * (math.comb(p, 3) + p * math.comb(p, 2))
    return bool(top / (2 * math.log(2)) - math.log2(attempts) >= 2)


def controls(repeats):
    out = {}
    for kind in ["iid", "lagged", "weak", "burst", "coarsening", "one_factor"]:
        pooled = binary = selected = target = 0
        for seed in range(repeats):
            times, names, x = simulate(kind, seed)
            pooled += pooled_baseline(names, x)
            report = discover(times, names, x)
            binary += report["binary_pass"] > 0
            selected += bool(report["candidates"])
            for candidate in report["candidates"]:
                events = candidate["spec"]["events"]
                key = [(e["series"], e["transform"], e["lag"]) for e in events]
                if (
                    key
                    == [("A", "return", 0), ("B", "return", 0), ("C", "absolute", 1)]
                    and candidate["effect"] > 0
                ):
                    target += 1
                    break
        out[kind] = dict(
            pooled=pooled, binary=binary, selected=selected, recovered_lag=target
        )
    return out


def h10():
    # Stop streaming at the agreed discovery boundary. Never load later values.
    with Path("triptych/data/h10.csv").open() as f:
        reader = csv.reader(f)
        names = next(reader)[1:]
        rows = list(itertools.islice(reader, 3259))
    values = np.array([[float(v) if v else np.nan for v in row[1:]] for row in rows])
    return [row[0] for row in rows[1:]], names, values[1:] / values[:-1] - 1


def industry(path):
    with zipfile.ZipFile(path) as archive:
        [name] = [s for s in archive.namelist() if s.lower().endswith(".csv")]
        text = archive.read(name).decode("latin-1")
    lines = iter(io.StringIO(text))
    next(line for line in lines if "Average Value Weighted Returns -- Daily" in line)
    reader = csv.reader(lines, skipinitialspace=True)
    names = [s.strip() for s in next(reader)[1:]]
    times, rows = [], []
    for row in reader:
        if not row or not row[0].isdigit():
            break
        d = row[0]
        if "19600101" <= d <= "20191231":
            times.append(f"{d[:4]}-{d[4:6]}-{d[6:]}")
            rows.append(
                [
                    np.nan if float(v) in (-99.99, -999) else float(v) / 100
                    for v in row[1:]
                ]
            )
    if len(names) != 12 or len(rows) < 14000:
        raise ValueError("Unexpected source format or coverage")
    return times, names, np.array(rows)


def normal_reference(times, names, x, candidate):
    """Descriptive check, conditional on selection. No search on simulated draws."""
    events = candidate["spec"]["events"]
    if any(e["lag"] for e in events):
        return None
    cols = [e["series"] for e in events]
    y = x[:, [names.index(s) for s in cols]]
    mask = np.isfinite(y).all(axis=1)
    y = y[mask]
    rng = np.random.default_rng(2701)
    # A joint Gaussian is fully specified by means and covariances. An
    # apparent binary triple can emerge despite zero extra parameters.
    mean, cov = y.mean(axis=0), np.cov(y.T)
    draws = (rng.multivariate_normal(mean, cov, size=len(y)) for _ in range(128))
    days = np.array(times)[mask].tolist()
    effects = [replay(days, cols, z, candidate["spec"])["effect"] for z in draws]
    return np.quantile(effects, [0.1, 0.5, 0.9]).tolist()


def numeraires(times, names, x, candidate):
    """Same dates and thresholds, different units. Exploratory sensitivity only."""
    spec = candidate["spec"]
    if any(e["lag"] for e in spec["events"]):
        return None
    cols = [e["series"] for e in spec["events"]]
    keep = np.isfinite(x).all(axis=1)
    days = np.array(times)[keep].tolist()
    gross = 1 + x[keep]
    untouched = {s: gross[:, i] for i, s in enumerate(names) if s not in cols}
    basket = np.exp(np.mean(np.log(list(untouched.values())), axis=0))
    refs = {"USD": np.ones(len(days)), "basket": basket, **untouched}
    result = {}
    original = x[keep][:, [names.index(s) for s in cols]]
    for symbol, denominator in refs.items():
        relative = gross[:, [names.index(s) for s in cols]] / denominator[:, None] - 1
        # Keep original exact values at thresholds for the unmodified quote.
        if symbol == "USD":
            relative = original
        record = replay(days, cols, relative, spec)
        pair_only = np.column_stack([relative[:, :2], original[:, 2]])
        context_only = np.column_stack([original[:, :2], relative[:, 2]])
        result[symbol] = dict(
            counts=record["counts"],
            effect=record["effect"],
            pair_only=replay(days, cols, pair_only, spec)["effect"],
            context_only=replay(days, cols, context_only, spec)["effect"],
        )
    return result


def historical(panel):
    start = time.perf_counter()
    result = discover(*panel)
    print(
        f"{len(panel[0])} x {len(panel[1])} search {time.perf_counter() - start:.3f}s",
        file=sys.stderr,
    )
    result["dates"] = [panel[0][0], panel[0][-1]]
    result["gaussian_effect_deciles"] = {
        c["id"]: normal_reference(*panel, c) for c in result["candidates"]
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--industry", type=Path)
    parser.add_argument("--repeats", type=int, default=32)
    args = parser.parse_args()
    fx = h10()
    output = dict(
        repeats=args.repeats, controls=controls(args.repeats), h10=historical(fx)
    )
    output["numeraires"] = {
        c["id"]: numeraires(*fx, c) for c in output["h10"]["candidates"]
    }
    if args.industry:
        output.update(
            industry=historical(industry(args.industry)),
            archive_sha256=hashlib.sha256(args.industry.read_bytes()).hexdigest(),
        )
    print(json.dumps(output, allow_nan=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
