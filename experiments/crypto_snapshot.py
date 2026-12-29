"""Freeze a historical, real five-minute panel and OHLCV for an offline challenger."""

from datetime import datetime, timedelta
from pathlib import Path
import json
import math

from triptych import markets
from triptych.panel import digest
from triptych.run import run, encode

START = datetime.fromisoformat("2026-10-01T00:00Z")
END = datetime.fromisoformat("2026-12-25T00:00Z")
ROOT = Path("runs")
CACHE = ROOT / ".crypto-ohlcv-2026q4"
KEY = "crypto-5m-2026q4-through-dec24"


def download(name, key):
    cursor = START
    out = {}
    while cursor < END:
        bars = markets.request(
            "lse",
            key,
            name,
            cursor.strftime("%Y-%m-%dT%H:%M:%S"),
            END.strftime("%Y-%m-%dT%H:%M:%S"),
            "5m",
        )
        for bar in bars:
            t = datetime.fromisoformat(bar["ts"]).replace(tzinfo=START.tzinfo)
            vals = [float(bar[k]) for k in ("open", "high", "low", "close", "volume")]
            o, h, low, c, v = vals
            if (
                bar["symbol"] != name
                or not cursor <= t < END
                or (t - START) % timedelta(minutes=5)
                or not all(map(math.isfinite, vals))
                or not 0 < low <= min(o, c) <= max(o, c) <= h
                or v < 0
            ):
                raise ValueError(f"Invalid {name} observation at {t}")
            out[markets.stamp(t)] = vals
            cursor = t + timedelta(minutes=5)
        if len(bars) < 5000:
            break
    return out


def main():
    opts = markets.spec(
        dict(
            asset="crypto",
            provider="lse",
            interval="5m",
            days=(END - START).days,
            symbols=markets.PRESETS["crypto"][2],
        )
    )
    times = [
        markets.stamp(t)
        for t in markets.slots("crypto", START, END, timedelta(minutes=5))
    ]
    key = markets.credential("lse")
    CACHE.mkdir(mode=0o700, exist_ok=True, parents=True)
    series = {}
    for name in opts["symbols"]:
        f = CACHE / (name[:3] + ".json")
        if not f.exists():
            if not key:
                raise ValueError("London Strategic Edge access required")
            raw = encode(download(name, key))
            f.write_bytes(raw)
            f.with_suffix(".sha256").write_text(digest(raw))
        raw = f.read_bytes()
        if digest(raw) != f.with_suffix(".sha256").read_text():
            raise ValueError("Cache changed")
        quotes = json.loads(raw)
        print(name, len(quotes), "bars", flush=True)
        if len(quotes) < 0.95 * len(times) or not set(quotes) <= set(times):
            raise ValueError("Incomplete feed")
        series[name] = {t: v[3] for t, v in quotes.items()}
    data = markets.assemble(
        opts,
        series,
        times,
        "Native 5m closes labelled by UTC bar start. Fixed test window.",
        "24/7, no fills.",
        markets.stamp(END),
        requested_start=markets.stamp(START),
    )
    data.source["title"] = "Crypto USD · 5m · Oct 1 – Dec 24, 2026"
    # Preserve a fixed experiment as a non-refreshable snapshot.
    data.source["fixed_window"] = True
    if (ROOT / KEY).exists():
        if (ROOT / KEY / "input.csv").read_bytes() != data.raw:
            raise ValueError("Snapshot already exists with different bytes")
    else:
        run(data, ROOT / KEY)


if __name__ == "__main__":
    main()
