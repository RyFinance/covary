"""Offline forecast experiments, stored separately from immutable interaction runs."""

import argparse
import json
from pathlib import Path
import tempfile

import numpy as np

from discovery_engine import forecast as research
from verification import forecast as judge
from .panel import Input, digest, parse
from .run import encode
from .web import directory, contents

VERSION = "forecast-1"
LIMITS = [
    "Historical diagnostics only. Repeated panels and model revisions are outside the adjustment.",
    "Positive gain means lower Brier loss. Overlapping regimes or dependent time groups can invalidate intervals.",
    "A large move is absolute compounded return above the initial prefix median. Zero is nonpositive.",
    "No profit, trading costs, execution timing, causation or novelty is established.",
]


def source(folder):
    files = contents(directory(folder.parent, folder.name))
    m = json.loads(files["manifest.json"])
    panel = parse(Input(files["input.csv"], m["units"], m["kind"], m["source"]))
    if (
        m["panel"] != panel.summary()
        or digest(files["input.csv"]) != m["source"]["sha256"]
    ):
        raise ValueError("Panel mismatch")
    return m, panel


def paths(folder):
    return folder.parent / ".forecasts" / folder.name


def save_results(stage, result):
    raw = encode(result)
    (stage / "results.json").write_bytes(raw)
    (stage / "results.sha256").write_text(digest(raw) + "\n")


def checked_results(dest):
    if (
        dest.is_symlink()
        or dest.parent.is_symlink()
        or any(item.is_symlink() for item in dest.iterdir())
    ):
        raise ValueError("Forecast records must be local regular files")
    raw = (dest / "results.json").read_bytes()
    if digest(raw) != (dest / "results.sha256").read_text().strip():
        raise ValueError("Forecast result checksum differs")
    return json.loads(raw)


def read(folder):
    dest = paths(folder)
    path = dest / "results.json"
    if not path.exists():
        return None
    m = json.loads((folder / "manifest.json").read_bytes())
    record = checked_results(dest)
    if (
        record["input"] != m["sha256"]["input.csv"]
        or record["input"] != digest((folder / "input.csv").read_bytes())
        or record["run"] != folder.name
        or record["kind"] != m["kind"]
        or record["version"] != VERSION
        or record["plan"] != digest((dest / "plan.json").read_bytes())
    ):
        raise ValueError("Forecast record differs from its snapshot or plan")
    return record


def freeze(panel, progress):
    # Only hand the search engine independent copies of the chronological prefix.
    return research.train(*panel.block(), progress=progress)


def evaluate(plan, times, names, x, progress=None):
    if plan["names"] != names or times[0] <= plan["train_end"]:
        raise ValueError("Inconsistent forecast boundary")
    columns, _, _ = research.design(times, names, x)
    family = len(plan["jobs"]) * 2
    results = []
    for job in plan["jobs"]:
        target, h = job["target"], job["horizon"]
        report = {k: v for k, v in job.items() if k != "models"}
        results.append(report)
        if "skip" in job:
            report.update(status="insufficient", n=0)
            continue
        if progress:
            progress(f"Scoring {target} · {job['goal']} · next {h}")
        t = np.arange(judge.start_at(len(x)), len(x) - h, h)
        forecasts = {
            key: research.apply(model, columns, t)
            for key, model in job["models"].items()
        }
        report.update(
            judge.assess(job, times, x[:, names.index(target)], t, forecasts, family)
        )
        winner = job["models"][job["choice"]]
        terms = sorted(
            zip(winner["columns"], winner["beta"]),
            key=lambda z: abs(z[1]),
            reverse=True,
        )
        report["drivers"] = [dict(feature=c, weight=b) for c, b in terms[:4]]
    return results


def analyze(folder, progress=print):
    folder = folder.absolute()
    m, panel = source(folder)
    dest = paths(folder)
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    if dest.exists():
        old = read(folder)
        if old is None:
            raise ValueError("Incomplete forecast record")
        progress("Reusing the frozen forecast record.")
        return old
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "lab"
        stage.mkdir(mode=0o700)
        train = encode(freeze(panel, progress))
        (stage / "plan.json").write_bytes(train)
        plan = json.loads(train)
        progress("Frozen prefix models. Opening the later block.")
        jobs = evaluate(plan, *panel.block(later=True), progress=progress)
        n = len(jobs)
        result = dict(
            version=VERSION,
            run=folder.name,
            input=m["sha256"]["input.csv"],
            plan=digest(train),
            kind=m["kind"],
            train_end=plan["train_end"],
            embargo=judge.start_at(len(panel.times) - panel.split),
            attempted=sum(len(j.get("folds", {})) for j in jobs),
            family=n * 2,
            jobs=jobs,
            limitations=LIMITS,
        )
        save_results(stage, result)
        try:
            stage.rename(dest)
        except OSError:
            if not dest.exists():
                raise
            return read(folder)
    return result


def reproduce(folder):
    record = read(folder)
    if not record:
        raise ValueError("No forecast record to reproduce")
    _, panel = source(folder)
    plan = freeze(panel, None)
    if digest(encode(plan)) != record["plan"] or encode(
        evaluate(plan, *panel.block(later=True))
    ) != encode(record["jobs"]):
        raise ValueError("Forecast recomputation differs. Saved records preserved.")
    return "Exact match for prefix models and subsequent forecast scores."


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        print(reproduce(args.folder))
    else:
        result = analyze(args.folder, lambda s: print(s, flush=True))
        print(f"Saved {result['attempted']} model comparisons")


def cohort(root, kind):
    """Count saved prefix families, including those without optional comparisons."""
    for path in sorted((root / ".forecasts").glob("*/results.json")):
        folder = root / path.parent.name
        try:
            directory(root, folder.name)
            meta = json.loads((folder / "manifest.json").read_bytes())
            if meta["kind"] == kind:
                yield folder, meta
        except (ValueError, KeyError, OSError):
            # Keep damaged records in the denominator if their type is unknown.
            yield folder, None


def sensitivity(job, panels):
    """A post-hoc bound based on the weakest required comparison, never a promotion."""
    if job["status"] not in ("history gain", "incremental gain", "challenger gain"):
        return None
    comps = job["comparisons"]
    needed = [comps["rate"]] if job["choice"] == "history" else list(comps.values())
    worst = max(c["p_adjusted"] for c in needed)
    return dict(within=worst, panels=panels, across=min(1.0, worst * panels))
