"""Preserve OHLCV and optional microstructure fields without changing legacy CSVs."""

from contextlib import contextmanager
from contextvars import ContextVar
import math
import json
import zlib
import numpy as np

from .panel import digest

# Each stored record belongs to a specific price grid. No credentials or raw responses.
DDL = """
CREATE TABLE IF NOT EXISTS quote_access(id INTEGER PRIMARY KEY,at TEXT,state TEXT,next TEXT);
CREATE TABLE IF NOT EXISTS tape(
 key TEXT PRIMARY KEY, feed TEXT, sha TEXT, created TEXT, record BLOB,
 bars INTEGER, counts INTEGER, vwap INTEGER, quotes INTEGER);
CREATE INDEX IF NOT EXISTS tape_by_feed ON tape(feed,sha);
CREATE TABLE IF NOT EXISTS link_inputs(id INTEGER PRIMARY KEY,target_key TEXT,driver_key TEXT);
"""
_buffer = ContextVar("market_fields", default=None)


@contextmanager
def capture():
    bars = {}
    token = _buffer.set(bars)
    try:
        yield bars
    finally:
        _buffer.reset(token)


def positive(v):
    return type(v) in (float, int) and math.isfinite(v) and v > 0


def observe(symbol, time, bar, close, lse):
    out = _buffer.get()
    if out is None:
        return
    o, h, low, v = [
        bar.get(k)
        for k in (("open", "high", "low", "volume") if lse else ("o", "h", "l", "v"))
    ]
    if (
        not all(map(positive, (o, h, low, close, v)))
        or not low <= min(o, close) <= max(o, close) <= h
    ):
        return
    count, vwap = bar.get("n"), bar.get("vw")
    out.setdefault(symbol, {})[time] = [
        close,
        o,
        h,
        low,
        v,
        count if positive(count) else None,
        vwap if positive(vwap) else None,
        None,
        None,
    ]


def read(db, key):
    if key is None:
        return {}
    row = db.execute("SELECT record FROM tape WHERE key=?", (key,)).fetchone()
    if not row or digest(row[0]) != key:
        raise ValueError("Liquidity input checksum mismatch")
    return json.loads(zlib.decompress(row[0]))


def latest(db, feed, sha=None):
    sql = "SELECT key FROM tape WHERE feed=?"
    args = [feed]
    if sha is not None:
        sql += " AND sha=?"
        args.append(sha)
    row = db.execute(sql + " ORDER BY rowid DESC LIMIT 1", args).fetchone()
    return row[0] if row else None


def store(db, feed, bars):
    from . import autonomy as a
    from .history_depth import quotes

    sha = db.execute("SELECT sha FROM feeds WHERE name=?", (feed,)).fetchone()[0]
    if not sha or not bars:
        return
    prices = quotes(a.snapshot(db, sha))
    old = read(db, latest(db, feed))
    grid = {}
    totals = [0, 0, 0, 0]
    for s, history in prices.items():
        grid[s] = {}
        for t, c in history.items():
            previous = old.get(s, {}).get(t)
            row = bars.get(s, {}).get(t) or previous
            if previous and row and previous[:7] == row[:7] and row[7] is None:
                row = previous
            if not row or row[0] != c:
                continue
            grid[s][t] = row
            totals[0] += 1
            for i in (1, 2, 3):
                totals[i] += int(row[i + 4] is not None)
    if not totals[0]:
        return
    blob = a.pack(grid)
    key = digest(blob)
    db.execute(
        "INSERT OR IGNORE INTO tape VALUES(?,?,?,?,?,?,?,?,?)",
        (key, feed, sha, a.utc(), blob, *totals),
    )
    return key


def summary(db):
    return [
        dict(r)
        for r in db.execute("""SELECT t.feed,t.bars,t.counts,t.vwap,t.quotes,t.created FROM tape t
        JOIN feeds f ON f.name=t.feed AND f.sha=t.sha WHERE t.rowid=(
           SELECT max(b.rowid) FROM tape b WHERE b.feed=t.feed AND b.sha=t.sha) ORDER BY t.feed""")
    ]


def matrix(grid, names, times):
    missing = [None] * 9
    return np.array(
        [[grid.get(s, {}).get(t, missing) for t in times] for s in names], dtype=float
    ).transpose(1, 0, 2)


def sample_quotes(db, name, bars):
    """Bounded optional NBBO sample for the Massive regular-session basket."""
    from . import markets
    from datetime import datetime, timedelta

    if name != "index 5m" or not bars:
        return
    now = markets.now()
    if db.execute(
        "SELECT 1 FROM quote_access WHERE next>?", (now.isoformat(),)
    ).fetchone():
        return
    days = 1
    status = "no matching quotes"
    count = 0
    try:
        for symbol in ("SPY", "IWM", "QQQ", "DIA"):
            series = bars.get(symbol, {})
            if not series:
                continue
            end = max(series)
            stop = (
                int((datetime.fromisoformat(end) + timedelta(minutes=5)).timestamp())
                * 10**9
            )
            data = markets.request(
                "massive",
                markets.credential("massive"),
                symbol,
                stop - 60 * 10**9,
                stop,
                "quote",
            )
            if not isinstance(data, dict) or not data.get("results"):
                continue
            tick = data["results"][0]
            bid, ask, ts = (
                tick.get(k) for k in ("bid_price", "ask_price", "sip_timestamp")
            )
            if not (
                positive(bid)
                and positive(ask)
                and bid <= ask
                and type(ts) is int
                and stop - 60 * 10**9 <= ts < stop
            ):
                continue
            if abs((bid + ask) / 2 / series[end][0] - 1) > 0.02:
                continue
            series[end][7:9] = [bid, ask]
            count += 1
        if count:
            status = f"{count} closing quote samples"
    except ValueError as exc:
        if "access denied" in str(exc):
            days = 30
            status = "quote access denied"
        else:
            status = "sample unavailable"
    db.execute(
        "INSERT OR REPLACE INTO quote_access VALUES(1,?,?,?)",
        (now.isoformat(), status, (now + timedelta(days=days)).isoformat()),
    )
