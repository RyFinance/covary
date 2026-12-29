"""Local, append-only input vintages and reproducible long-horizon diagnostics."""

import argparse
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
import zlib
import numpy as np

from verification import allocation_audit, retirement
from discovery_engine import allocation
from . import long_history
from .instances import ROOT
from .panel import digest

RULE = dict(rule="reversal", interval=63, band=0.0)
SOURCE_NAMES = ["nyu.html", "cpi.csv"] + [
    s + "-" + kind + ".json" for s in long_history.SYMBOLS for kind in ("chart", "cash")
]


def encode(data):
    return json.dumps(
        data, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def atomic(path, data):
    tmp = path.with_name(str(uuid.uuid4()))
    tmp.write_bytes(data)
    tmp.replace(path)


def compare(frame, price):
    out = []
    for kind, f in [("price", replace(frame, raw=price)), ("total", frame)]:
        for label, lo, hi in [
            ("early", "2008-01-01", "2016-12-30"),
            ("matched", "2021-12-27", "2026-12-25"),
            ("full", "2008-01-01", "9999-01-01"),
        ]:
            part = f.block(np.searchsorted(f.times, lo), np.searchsorted(f.times, hi))
            if len(part.times) < 500:
                raise ValueError("Short comparison")
            result = allocation_audit.audit(part, RULE)
            result["timing"] = allocation_audit.timing_sensitivity(part, RULE)
            out.append(
                dict(
                    period=label,
                    kind=kind,
                    start=part.times[allocation.WARMUP],
                    end=part.times[-1],
                    **result,
                )
            )
    return out


def generate(folder, end):
    files = {name: (folder / name).read_bytes() for name in SOURCE_NAMES}
    rows, quarantine = long_history.annual(
        files["nyu.html"].decode(), files["cpi.csv"].decode()
    )
    if len(rows) < 97:
        raise ValueError("Annual source shrank or unreconciled")
    frame, price, info = long_history.basket(files.__getitem__, end)
    scenarios = retirement.sweep(rows)
    return dict(
        annual=dict(
            first=rows[0]["year"],
            last=rows[-1]["year"],
            years=len(rows),
            excluded=quarantine,
        ),
        etfs=info,
        comparisons=compare(frame, price),
        scenarios=scenarios,
        sources={name: digest(data) for name, data in files.items()},
        cutoff=end,
        method=digest(
            b"".join(
                Path(m.__file__).read_bytes()
                for m in (retirement, long_history, allocation_audit, allocation)
            )
            + Path(__file__).read_bytes()
        ),
    )


def publish(base, folder, end):
    result = generate(folder, end)
    data = zlib.compress(encode(result))
    with (folder / "result.z").open("xb") as f:
        f.write(data)
    pointer = dict(
        folder=folder.name,
        checksum=digest(data),
        created=datetime.now(timezone.utc).isoformat(),
    )
    atomic(base / "latest.json", encode(pointer))
    return result


def read(base, reproduce=False):
    pointer = json.loads((base / "latest.json").read_bytes())
    folder = base / pointer["folder"]
    if folder.resolve().parent != base.resolve():
        raise ValueError("Unexpected vintage path")
    data = (folder / "result.z").read_bytes()
    if digest(data) != pointer["checksum"]:
        raise ValueError("Report checksum mismatch")
    result = json.loads(zlib.decompress(data))
    if reproduce and result != generate(folder, result["cutoff"]):
        raise ValueError("Reproduction differs")
    return pointer, result


def overview(base):
    if not (base / "latest.json").exists():
        return dict(status="no report")
    try:
        ptr, r = read(base)
        out = dict(
            **ptr,
            annual=r["annual"],
            etfs=r["etfs"],
            count=len(r["scenarios"]),
            paths=sum(s["windows"] for s in r["scenarios"]),
            historical=True,
            live_authorized=False,
            status="historical",
        )
        if (base / "refresh.json").exists():
            out["refresh"] = json.loads((base / "refresh.json").read_bytes())
        return out
    except (OSError, ValueError, KeyError, zlib.error):
        return dict(status="report unavailable")


def refresh(base):
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    folder = base / now.strftime("%Y%m%dT%H%M%S%fZ")
    until = now.replace(hour=0, minute=0, second=0, microsecond=0)
    # Last fully completed trading session. Never assume the current close.
    cal = long_history.xc.get_calendar("XNYS")
    end = str(
        cal.date_to_session(
            (until - timedelta(days=1)).date(), direction="previous"
        ).date()
    )
    event = dict(at=now.isoformat(), folder=folder.name)
    try:
        long_history.fetch(folder, int(until.timestamp()))
        publish(base, folder, end)
        event.update(status="complete", next=time.time() + 30 * 86400)
    except Exception as exc:
        event.update(
            status="failed", error=type(exc).__name__, next=time.time() + 86400
        )
        raise
    finally:
        if folder.is_dir():
            atomic(folder / "attempt.json", encode(event))
        atomic(base / "refresh.json", encode(event))


def schedule(root, worker):
    """Called by the service. One isolated worker so the search and heartbeat continue."""
    if worker is not None and worker.poll() is None:
        return worker
    base = root / ".retirement"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = base / "refresh.json"
    if state.exists() and json.loads(state.read_bytes())["next"] > time.time():
        return None
    atomic(state, encode(dict(status="refreshing", next=time.time() + 3600)))
    return subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-B",
            "-m",
            "triptych.pension",
            "refresh",
            "--root",
            str(root),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("refresh", "verify", "status"))
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    base = args.root / ".retirement"
    if args.command == "refresh":
        refresh(base)
    if args.command == "verify":
        read(base, True)
        print("Exact match across the full historical sweep.")
    print(json.dumps(overview(base), indent=2))
