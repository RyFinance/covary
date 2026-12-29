"""Operator-initiated, pre-bar forecast receipts for continuous crypto panels."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile

import numpy as np

from . import adaptive, challenge, lab, markets
from .panel import digest
from .run import encode

BUFFER = timedelta(minutes=1)


def config(folder):
    m, _ = lab.source(folder)
    if "market" not in m["source"]:
        raise ValueError("Choose a saved intraday crypto panel")
    opts = markets.spec(m["source"]["market"])
    if (
        m["kind"] != "historical"
        or opts["asset"] != "crypto"
        or opts.get("interval") not in markets.INTERVALS
        or opts["symbols"] != m["panel"]["series"]
    ):
        raise ValueError("Choose a saved intraday crypto panel")
    return opts, timedelta(minutes=markets.INTERVALS[opts["interval"]])


def root(folder):
    return folder.parent / ".forward" / folder.name


def fetch(opts, start, end, step, progress):
    key = markets.credential(opts["provider"])
    if not key:
        raise ValueError("Provider key unavailable")
    columns = []
    slots = list(markets.slots("crypto", start, end, step))
    for symbol in opts["symbols"]:
        progress(f"Retrieving closed bars · {symbol}")
        series = dict(markets.bars(opts, key, symbol, start, end, step))
        if set(series) != set(slots):
            raise ValueError(f"{symbol} missing bars. Refusing partial panel.")
        columns.append([series[t] for t in slots])
    return np.array(columns, dtype=float)


def save(path, data):
    raw = encode(data)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        f = Path(tmp) / "record"
        f.write_bytes(raw)
        path.hardlink_to(f)
    return digest(raw)


def predictions(jobs, opts, q, x):
    rows = []
    for j in jobs:
        i = opts["symbols"].index(j["target"])
        probs = {challenge.MODEL: float(challenge.probabilities(q[:, i], j)[0])}
        probs.update(
            {k: float(v[0]) for k, v in adaptive.rolling(x[i : i + 1], j, 0.5)}
        )
        rows.append(
            dict(
                symbol=j["target"],
                goal=j["goal"],
                threshold=j["threshold"],
                probabilities=probs,
            )
        )
    return rows


def issue(folder, progress=print):
    opts, step = config(folder)
    baseline = lab.analyze(folder, progress)
    jobs = [j for j in baseline["jobs"] if j["horizon"] == 1]
    if any("skip" in j for j in jobs):
        raise ValueError("Every series needs a complete training plan")
    ready = markets.now() - BUFFER
    end = ready.replace(
        minute=ready.minute // (step.seconds // 60) * (step.seconds // 60),
        second=0,
        microsecond=0,
    )
    target = end + 2 * step
    if datetime.fromisoformat(baseline["train_end"]) >= end:
        raise ValueError("Training data must precede the forecast")
    d = root(folder) / target.strftime("%Y%m%dT%H%MZ")
    d.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        d.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError("A test already exists for this target bar.") from None
    try:
        save(
            d / "request.json",
            dict(
                at=markets.now().isoformat(),
                target=markets.stamp(target),
                end=markets.stamp(end),
                market=opts,
                plan=baseline["plan"],
                run=folder.name,
            ),
        )
        prices = fetch(opts, end - step * 129, end, step, progress)
        x = prices[:, 1:] / prices[:, :-1] - 1
        np.save(d / "closes.npy", prices)
        challenge.infer(x[None, :, :].astype("f"), d, progress, steps=3)
        with np.load(d / "predictions.npz", allow_pickle=False) as archive:
            q = archive["q"]
            if q.shape != (1, len(prices), 99) or not np.isfinite(q).all():
                raise ValueError("Invalid forecast")
        rows = predictions(jobs, opts, q, x)
        now = markets.now()
        if now >= target:
            raise ValueError("Missed target start. Excluded.")
        sha = save(
            d / "forecast.json",
            dict(
                issued=now.isoformat(),
                target=markets.stamp(target),
                due=markets.stamp(target + step + BUFFER),
                revision=challenge.REVISION,
                rows=rows,
                hashes={
                    k: digest((d / k).read_bytes())
                    for k in ("closes.npy", "predictions.npz", "request.json")
                },
            ),
        )
        written = markets.now()
        if written >= target:
            raise ValueError("Receipt written too late. Excluded.")
        save(d / "receipt.json", dict(written=written.isoformat(), sha256=sha))
        progress(
            f"Saved before {markets.stamp(target)}. Score after {markets.stamp(target + step + BUFFER)}."
        )
        return d
    except Exception as exc:
        save(d / "error.json", dict(at=markets.now().isoformat(), error=str(exc)))
        raise


def receipt(d):
    stamp = json.loads((d / "receipt.json").read_bytes())
    raw = (d / "forecast.json").read_bytes()
    data = json.loads(raw)
    if digest(raw) != stamp["sha256"] or not datetime.fromisoformat(
        data["issued"]
    ) <= datetime.fromisoformat(stamp["written"]) < datetime.fromisoformat(
        data["target"]
    ):
        raise ValueError("Invalid forecast or late receipt")
    for k in ("closes.npy", "predictions.npz", "request.json"):
        if digest((d / k).read_bytes()) != data["hashes"][k]:
            raise ValueError("Forward inputs changed")
    return data


def validate(d, folder, baseline, opts, step):
    rec = receipt(d)
    req = json.loads((d / "request.json").read_bytes())
    target = datetime.fromisoformat(rec["target"])
    end = target - 2 * step
    if (
        req["market"] != opts
        or req["target"] != rec["target"]
        or req["run"] != folder.name
        or req["plan"] != baseline["plan"]
        or datetime.fromisoformat(req["end"]) != end
        or not end + BUFFER
        <= datetime.fromisoformat(req["at"])
        <= datetime.fromisoformat(rec["issued"])
        or rec["due"] != markets.stamp(target + step + BUFFER)
        or rec["revision"] != challenge.REVISION
        or d.name != target.strftime("%Y%m%dT%H%MZ")
    ):
        raise ValueError("Receipt differs from the saved plan or timeline")
    prices = np.load(d / "closes.npy", allow_pickle=False)
    x = prices[:, 1:] / prices[:, :-1] - 1
    with np.load(d / "predictions.npz", allow_pickle=False) as archive:
        jobs = [j for j in baseline["jobs"] if j["horizon"] == 1]
        if predictions(jobs, opts, archive["q"], x) != rec["rows"]:
            raise ValueError("Forecast differs from saved quantiles")
    return rec


def scores(opts, prices, rec):
    if (
        prices.shape != (len(opts["symbols"]), 2)
        or not np.isfinite(prices).all()
        or (prices <= 0).any()
    ):
        raise ValueError("Invalid outcome panel")
    actual = prices[:, 1] / prices[:, 0] - 1
    rows = []
    for j in rec["rows"]:
        r = float(actual[opts["symbols"].index(j["symbol"])])
        y = int(r > 0 if j["goal"] == "direction" else abs(r) > j["threshold"])
        rows.append(
            dict(
                symbol=j["symbol"],
                goal=j["goal"],
                realized=r,
                event=y,
                loss={k: (p - y) ** 2 for k, p in j["probabilities"].items()},
            )
        )
    return rows


def outcome(d, opts, rec):
    out = json.loads((d / "outcome.json").read_bytes())
    if (
        out["forecast"] != digest((d / "forecast.json").read_bytes())
        or out["target"] != rec["target"]
        or datetime.fromisoformat(out["retrieved"]) < datetime.fromisoformat(rec["due"])
        or scores(opts, np.asarray(out["closes"]), rec) != out["rows"]
    ):
        raise ValueError("Outcome differs from saved evidence")
    return out


def settle(folder, d, progress=print):
    opts, step = config(folder)
    rec = validate(d, folder, lab.read(folder), opts, step)
    target = datetime.fromisoformat(rec["target"])
    if markets.now() < target + step + BUFFER:
        raise ValueError(f"Wait for finalized bar at {rec['due']}")
    dest = d / "outcome.json"
    if not dest.exists():
        prices = fetch(opts, target - step, target + step, step, progress)
        out = dict(
            retrieved=markets.now().isoformat(),
            target=rec["target"],
            closes=prices.tolist(),
            rows=scores(opts, prices, rec),
            forecast=digest((d / "forecast.json").read_bytes()),
        )
        save(dest, out)
    return outcome(d, opts, rec)


def history(folder, limit=None):
    """Read only. Never fetch a quote while inspecting receipts."""
    if not root(folder).exists():
        return []
    opts, step = config(folder)
    baseline = lab.read(folder)
    rows = []
    for d in sorted(root(folder).iterdir(), reverse=True)[:limit]:
        item = dict(id=d.name, status="incomplete")
        rows.append(item)
        try:
            if (d / "error.json").exists():
                item.update(
                    status="excluded",
                    error=json.loads((d / "error.json").read_bytes())["error"],
                )
            elif (d / "receipt.json").exists():
                rec = validate(d, folder, baseline, opts, step)
                due = datetime.fromisoformat(rec["due"])
                item.update(
                    issued=rec["issued"],
                    target=rec["target"],
                    due=rec["due"],
                    forecasts=rec["rows"],
                    status="due" if markets.now() >= due else "pending",
                )
                if (d / "outcome.json").exists():
                    result = outcome(d, opts, rec)
                    item.update(
                        status="scored",
                        observed=result["rows"],
                        retrieved=result["retrieved"],
                    )
        except (KeyError, ValueError, TypeError, OSError, IndexError) as exc:
            item.update(status="invalid", error=str(exc))
    return rows


def check(folder, progress=print):
    count = 0
    failures = []
    for path in sorted(root(folder).glob("*/receipt.json")):
        if (path.parent / "outcome.json").exists():
            continue
        try:
            rec = receipt(path.parent)
            if markets.now() >= datetime.fromisoformat(rec["due"]):
                settle(folder, path.parent, progress)
                count += 1
        except (ValueError, OSError, KeyError) as exc:
            failures.append(f"{path.parent.name} · {exc}")
    if failures:
        raise ValueError(f"{len(failures)} unresolved · {failures[0]}")
    progress(f"Scored {count} complete panels.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    (check if args.score else issue)(args.folder, lambda msg: print(msg, flush=True))
