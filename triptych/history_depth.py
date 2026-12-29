"""Deepen exchange-session histories with bounded, overlapping provider requests."""

import csv
from datetime import datetime, timedelta
import io
import time
from . import markets
from .panel import INTERVALS, digest

# Calendar days, automatic research feeds only. One older slice per daily refresh.
DEPTH = {"1m": 260, "5m": 600, "15m": 1200}
CHUNK = {"1m": 12, "5m": 55, "15m": 150}


def quotes(data):
    reader = csv.reader(io.StringIO(data.raw.decode("utf-8-sig")))
    names = next(reader)[1:]
    result = {n: {} for n in names}
    for t, *fields in reader:
        for name, value in zip(names, fields, strict=True):
            if value:
                result[name][t] = float(value)
    return result


def combine(previous, current):
    """Keep the newest overlapping snapshot, reject disconnected or rebased prices."""
    opts = current.source["market"]
    if any(
        previous.source["market"].get(k) != opts[k]
        for k in ("asset", "interval", "symbols", "provider")
    ):
        raise ValueError("History sources differ")
    old = quotes(previous)
    new = quotes(current)
    for symbol in opts["symbols"]:
        a, b = old[symbol], new[symbol]
        common = sorted(a.keys() & b.keys())
        if len(common) < 3:
            raise ValueError(f"{symbol} lacks overlapping bars")
        if any(abs(a[t] / b[t] - 1) > 1e-6 for t in common):
            raise ValueError(f"{symbol} prices revised in overlap")
        # Never recover a missing new value from an older vintage.
        cut = min(b)
        new[symbol] = {t: v for t, v in a.items() if t < cut} | b
    step = timedelta(minutes=INTERVALS[opts["interval"]])
    end = datetime.fromisoformat(min(max(v) for v in new.values())) + step
    start = max(
        datetime.fromisoformat(max(min(v) for v in new.values())),
        end - timedelta(days=DEPTH[opts["interval"]]),
    )
    times = [markets.stamp(t) for t in markets.slots("stocks", start, end, step)]
    if not times or len(times) > 100000:
        raise ValueError("Invalid history depth")
    for name, values in new.items():
        new[name] = {t: values[t] for t in times if t in values}
    return markets.assemble(
        opts,
        new,
        times,
        "Joined native closes · UTC bar starts",
        "XNYS regular sessions · gaps retained",
        markets.stamp(end),
        requested_start=times[0],
        parents=[digest(previous.raw), digest(current.raw)],
    )


def extend(data, progress):
    """Return a single older slice, ending inside the existing snapshot."""
    opts = data.source["market"]
    iv = opts["interval"]
    if iv not in DEPTH or opts["asset"] != "stocks":
        raise ValueError("Only US intraday feeds support depth")
    first = datetime.fromisoformat(data.raw.split(b"\n", 2)[1].split(b",")[0].decode())
    last = datetime.fromisoformat(
        data.raw.rstrip().rsplit(b"\n", 1)[-1].split(b",")[0].decode()
    )
    if (last - first).days >= DEPTH[iv] - 5:
        return None
    key = markets.credential(opts["provider"])
    if not key:
        raise ValueError("Provider key unavailable")
    step = timedelta(minutes=INTERVALS[iv])
    start = first - timedelta(days=CHUNK[iv])
    end = first + timedelta(days=4)
    grid = list(markets.slots("stocks", start, end, step))
    allowed = set(grid)
    series = {}
    for symbol in opts["symbols"]:
        if series:
            time.sleep(0.45)
        progress(f"Backfill {symbol} · {iv} · {start.date()}")
        q = {
            markets.stamp(t): v
            for t, v in markets.bars(opts, key, symbol, start, end, step)
            if t in allowed
        }
        if not q or min(q) >= markets.stamp(first):
            raise ValueError(f"No earlier history for {symbol}")
        series[symbol] = q
    lo = max(min(q) for q in series.values())
    hi = min(max(q) for q in series.values())
    if lo >= markets.stamp(first) or hi <= markets.stamp(first):
        raise ValueError("No usable shared history overlap")
    return markets.assemble(
        opts,
        series,
        [markets.stamp(t) for t in grid if lo <= markets.stamp(t) <= hi],
        "Backfill · native closes · UTC bar starts",
        "XNYS regular sessions · gaps retained",
        markets.stamp(end),
        requested_start=markets.stamp(start),
    )
