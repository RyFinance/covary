"""One fixed, optional offline comparison against Chronos-3 Base."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from discovery_engine import forecast as research
from verification import forecast as judge
from . import lab
from .chronos_worker import FILES, ROOT, REVISION
from .panel import digest
from .run import encode

PYTHON = Path(__file__).resolve().parents[1] / ".venv-chronos/bin/python"
VERSION = "chronos-1"
MODEL = "Chronos-3"


def windows(x):
    start = max(127, judge.start_at(len(x)))
    count = min(1024, len(x) - 1 - start)
    if count <= 0:
        raise ValueError("Need at least 129 later bars for Chronos-3.")
    t = np.linspace(start, len(x) - 2, count, dtype=int)
    return t, np.stack([x[i - 127 : i + 1].T for i in t]).astype("f")


def probabilities(q, job):
    # Each tail includes half a percentile beyond the last returned quantile.
    if job["goal"] == "direction":
        return ((q > 0).sum(axis=1) + 0.5) / 100
    return ((abs(q) > job["threshold"]).sum(axis=1) + 1) / 100


def score(plan, times, names, x, t, q):
    if plan["names"] != names or times[0] <= plan["train_end"]:
        raise ValueError("Inconsistent forecast boundary")
    if q.shape != (len(t), len(names), 99) or not np.isfinite(q).all():
        raise ValueError("Invalid Chronos quantiles")
    jobs = [j for j in plan["jobs"] if j["horizon"] == 1]
    columns, _, _ = research.design(times, names, x)
    results = []
    for job in jobs:
        r = {k: v for k, v in job.items() if k not in ("models", "folds")}
        results.append(r)
        if "skip" in job:
            r.update(status="insufficient", n=0)
            continue
        i = names.index(job["target"])
        dist = np.sort(q[:, i, :], axis=1)
        pred = {
            k: research.apply(job["models"][k], columns, t)
            for k in ("rate", "history", job["choice"])
        }
        forecasts = dict(
            rate=pred["rate"], history=pred["history"], selected=pred[job["choice"]]
        )
        forecasts[MODEL] = probabilities(dist, job)
        r.update(selected=r["choice"], choice=MODEL)
        r.update(judge.assess(r, times, x[:, i], t, forecasts, len(jobs) * 3))
        ok = np.isfinite(x[t, i]) & np.isfinite(x[t + 1, i])
        if ok.any():
            r["coverage80"] = float(
                ((dist[:, 9] <= x[t + 1, i]) & (x[t + 1, i] <= dist[:, 89]))[ok].mean()
            )
    return results


def paths(folder):
    return folder.parent / ".chronos" / folder.name


def read(folder):
    dest = paths(folder)
    if not (dest / "results.json").exists():
        return None
    r = lab.checked_results(dest)
    baseline = lab.read(folder)
    if (
        not baseline
        or r["run"] != folder.name
        or r["kind"] != baseline["kind"]
        or r["weights"] != FILES["model.safetensors"]
        or r["version"] != VERSION
        or r["revision"] != REVISION
        or r["input"] != baseline["input"]
        or r["plan"] != baseline["plan"]
        or digest((dest / "predictions.npz").read_bytes()) != r["forecasts"]
    ):
        raise ValueError("Saved comparison differs from its inputs")
    return r


def infer(context, dst, progress, steps=1):
    if not PYTHON.is_file() or not all((ROOT / name).is_file() for name in FILES):
        raise ValueError(
            "Install the optional Chronos environment and weights. See docs/FORECAST_LAB.md."
        )
    import fcntl

    with (ROOT / ".worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another Chronos test is active.") from exc
        np.save(dst / "context.npy", context)
        progress("Verifying weights and loading Chronos-3 Base locally…")
        with subprocess.Popen(
            [
                str(PYTHON),
                "-I",
                "-u",
                str(Path(__file__).with_name("chronos_worker.py")),
                str(dst / "context.npy"),
                str(dst / "predictions.npz"),
                str(steps),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env={
                k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR") if k in os.environ
            },
        ) as proc:
            last = "Worker stopped"
            for line in proc.stdout:
                last = line.strip()
                progress(last)
            if proc.wait():
                raise RuntimeError(last)
        (dst / "context.npy").unlink()


def report(folder, baseline, block, t, path):
    plan = json.loads((lab.paths(folder) / "plan.json").read_bytes())
    with np.load(path, allow_pickle=False) as f:
        jobs = score(plan, *block, t, f["q"])
        runtime = {k: str(f[k]) for k in ("device", "torch", "transformers", "chronos")}
    return dict(
        version=VERSION,
        run=folder.name,
        kind=baseline["kind"],
        input=baseline["input"],
        plan=baseline["plan"],
        revision=REVISION,
        weights=FILES["model.safetensors"],
        forecasts=digest(path.read_bytes()),
        runtime=runtime,
        context=128,
        origins=len(t),
        family=len(jobs) * 3,
        jobs=jobs,
        limitations=lab.LIMITS
        + [
            "One-step historical challenger. Quantile probabilities are approximate. Training overlap cannot be excluded."
        ],
    )


def compare(folder, progress=print):
    baseline = lab.analyze(folder, progress)
    _, panel = lab.source(folder)
    block = panel.block(later=True)
    t, context = windows(block[2])
    dest = paths(folder)
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    if dest.exists():
        cached = read(folder)
        if not cached:
            raise ValueError("Incomplete Chronos record")
        return cached
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "work"
        stage.mkdir(mode=0o700)
        infer(context, stage, progress)
        result = report(folder, baseline, block, t, stage / "predictions.npz")
        lab.save_results(stage, result)
        stage.rename(dest)
    return result


def reproduce(folder):
    r = read(folder)
    if not r:
        raise ValueError("No Chronos record to reproduce")
    lab.reproduce(folder)
    _, panel = lab.source(folder)
    block = panel.block(later=True)
    t, _ = windows(block[2])
    check = report(
        folder, lab.read(folder), block, t, paths(folder) / "predictions.npz"
    )
    if encode(check) != encode(r):
        raise ValueError("Recomputed comparison differs")
    return "Exact match for prefix fits and scores using saved Chronos quantiles."


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        print(reproduce(args.folder))
    else:
        r = compare(args.folder, lambda msg: print(msg, flush=True))
        print(f"Chronos-3 Base · {r['origins']:,} origins · saved")
