"""Input, event grammar and independent-of-search replay."""

import hashlib
import json
from datetime import date, datetime
from itertools import combinations, product

import numpy as np

from .model import interaction

TRANSFORMS = ("return", "absolute")


def panel(times, names, returns):
    times, names = list(times), list(names)
    x = np.asarray(returns, dtype=np.float64)
    if not times or not names or x.shape != (len(times), len(names)):
        raise ValueError("Expected a nonempty time by series matrix")
    if any(not isinstance(s, str) or not s.strip() for s in names) or len(
        set(names)
    ) != len(names):
        raise ValueError("Series names must be unique nonempty strings")
    if any(
        not isinstance(t, str)
        or (
            datetime.fromisoformat(t).strftime("%Y-%m-%dT%H:%MZ")
            if isinstance(times[0], str) and times[0].endswith("Z")
            else date.fromisoformat(t).isoformat()
        )
        != t
        for t in times
    ):
        raise ValueError("Expected ISO dates or UTC minute labels")
    if any(t >= u for t, u in zip(times, times[1:])):
        raise ValueError("Dates must increase strictly")
    if np.isinf(x).any():
        raise ValueError("Only finite returns and NaN are supported")
    return times, names, x


def digest(obj, extra=b""):
    header = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    h = hashlib.sha256(header.encode("ascii"))
    h.update(extra)
    return h.hexdigest()


def encode(x, end):
    """Encode all rows once, with a missing sentinel outside the state space."""
    cuts = []
    states = np.full_like(x.T, 64, dtype=np.int16, order="C")
    for i, column in enumerate(x.T):
        past = np.abs(column[:end])
        valid = past[np.isfinite(past)]
        cut = float(np.median(valid)) if valid.size else None
        cuts.append(cut)
        present = np.isfinite(column)
        values = column[present]
        states[i, present] = 2 * (values > 0) + (np.abs(values) > (cut or 0))
    lagged = np.full_like(states, 64)
    lagged[:, 1:] = states[:, :-1]
    return states, lagged, cuts


def groups(names):
    indices = sorted(range(len(names)), key=names.__getitem__)
    for triple in combinations(indices, 3):
        yield triple, 0
    for pair in combinations(indices, 2):
        for c in indices:
            yield (*pair, c), 1


def projections(lag):
    """Collapse each 64-cell cube to its eight possible binary descriptions."""
    states = np.indices((4, 4, 4)).reshape(3, -1)
    for bits in product((0, 1), repeat=3):
        order = (0, 1, 2)
        if not lag and len(set(bits)) > 1:
            order = tuple(sorted(order, key=lambda i: -bits.count(bits[i])))
        code = sum(
            ((states[i] >> (1 - bits[i])) & 1) << (2 - j) for j, i in enumerate(order)
        )
        yield order, bits, np.eye(8, dtype=np.int64)[code]


def specification(names, cuts, triple, lag, order, bits):
    events = []
    for i in order:
        s = triple[i]
        events.append(
            dict(
                series=names[s],
                transform=TRANSFORMS[bits[i]],
                threshold=cuts[s] if bits[i] else 0.0,
                lag=lag if i == 2 else 0,
            )
        )
    return {"events": events}


def replay(times, names, returns, spec):
    """Apply frozen events without refitting. Missing observations give no vote."""
    times, names, x = panel(times, names, returns)
    events = spec["events"]
    if len(events) != 3 or events[0]["series"] == events[1]["series"]:
        raise ValueError("Expected two distinct current events and one context")
    if not events[2]["lag"] and len({e["series"] for e in events}) < 3:
        raise ValueError("Current series must be distinct")
    code = np.zeros(len(times), dtype=np.int8)
    valid = np.ones(len(times), dtype=bool)
    for i, event in enumerate(events):
        values = x[:, names.index(event["series"])]
        lag, transform, cut = event["lag"], event["transform"], event["threshold"]
        if lag not in (0, 1) or (lag and i != 2) or transform not in TRANSFORMS:
            raise ValueError("Invalid event transform or lag")
        if not np.isfinite(cut) or cut < 0 or (transform == "return" and cut != 0):
            raise ValueError("Invalid event threshold")
        if lag:
            values = np.r_[np.nan, values[:-1]]
        if transform == "absolute":
            values = np.abs(values)
        valid &= np.isfinite(values)
        code = 2 * code + (values > cut)
    counts = np.bincount(code[valid], minlength=8)
    examples = []
    for cell in np.flatnonzero(counts):
        first = np.argmax(valid & (code == cell))
        examples.append({"date": times[first], "cell": format(cell, "03b")})
    return dict(
        counts=counts.tolist(),
        effect=float(interaction(counts)) if valid.any() else None,
        examples=examples,
    )
