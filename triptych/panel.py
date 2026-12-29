"""Strict, calendar-preserving price and return import."""

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import numpy as np

DATA = Path(__file__).with_name("data")
INTERVALS = {"1m": 1, "5m": 5, "15m": 15}
MAX_BYTES = 32 * 1024**2


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


@dataclass(frozen=True)
class Input:
    raw: bytes
    units: str
    kind: str
    source: dict

    @classmethod
    def demo(cls):
        raw = (DATA / "h10.csv").read_bytes()
        source = json.loads((DATA / "h10.json").read_text(encoding="utf-8"))
        if digest(raw) != source["sha256"]:
            raise ValueError(
                "The bundled H.10 snapshot differs from its provenance record."
            )
        return cls(raw, "prices", "historical", source)

    @classmethod
    def local(cls, path, units, kind, source):
        with path.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
        return cls(
            raw,
            units,
            kind,
            {
                "title": path.name,
                "source": source.strip() or "Local CSV • provenance not supplied",
                "sha256": digest(raw),
            },
        )


@dataclass(frozen=True)
class Panel:
    times: list[str]
    names: list[str]
    values: np.ndarray

    @property
    def split(self) -> int:
        return len(self.times) // 2

    def block(self, *, later=False):
        part = slice(self.split, None) if later else slice(None, self.split)
        return self.times[part], self.names.copy(), self.values[part].copy()

    def summary(self):
        return dict(
            series=self.names,
            start=self.times[0],
            end=self.times[-1],
            search_end=self.times[self.split - 1],
            replay_start=self.times[self.split],
            split=self.split,
            rows=len(self.times),
            missing=np.isnan(self.values).sum(axis=0).tolist(),
            max_gap_days=max(
                (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days
                for a, b in zip(self.times, self.times[1:])
            ),
        )


def parse(data: Input, *, max_rows=50000) -> Panel:
    if data.units not in ("prices", "returns") or data.kind not in (
        "historical",
        "simulation",
    ):
        raise ValueError("Invalid input type.")
    if len(data.raw) > MAX_BYTES:
        raise ValueError("CSV exceeds the 32 MiB import limit.")
    reader = csv.reader(
        io.StringIO(data.raw.decode("utf-8-sig"), newline=""), strict=True
    )
    head = next(reader, [])
    if not head or head[0].strip().lower() != "date" or not 4 <= len(head) <= 16:
        raise ValueError("Expected a header 'date' followed by 3–15 series names.")
    names = [n.strip() for n in head[1:]]
    if len(set(names)) != len(names) or any(
        not re.fullmatch(r"[\w^][\w .^/:+-]{0,47}", name) for name in names
    ):
        raise ValueError(
            "Use unique series names up to 48 characters, e.g. EUR, BRK.B, ^GSPC."
        )
    interval = data.source.get("market", {}).get("interval", "1d")
    minutes = INTERVALS.get(interval)
    stamps = []
    if interval != "1d" and (not minutes or data.units != "prices"):
        raise ValueError("Invalid intraday price source.")
    times, rows = [], []
    for row in reader:
        line = reader.line_num
        if len(row) != len(head):
            raise ValueError(f"Line {line}: expected {len(head)} columns.")
        day = row[0].strip()
        try:
            if minutes:
                stamp = datetime.fromisoformat(day)
                if stamp.strftime("%Y-%m-%dT%H:%MZ") != day or stamp.minute % minutes:
                    raise ValueError
                stamps.append(stamp)
            elif date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            expected = (
                "UTC bar start YYYY-MM-DDThh:mmZ" if minutes else "a YYYY-MM-DD date"
            )
            raise ValueError(f"Line {line}: expected {expected}.") from None
        if times and day <= times[-1]:
            raise ValueError(f"Line {line}: dates must be unique and increasing.")
        values = []
        for name, field in zip(names, row[1:]):
            field = field.strip()
            if field.upper() in {"", "NA", "ND", "N/A", "NAN"}:
                values.append(math.nan)
                continue
            try:
                val = float(field)
                if (
                    not math.isfinite(val)
                    or "_" in field
                    or (data.units == "prices" and val <= 0)
                    or (data.units == "returns" and val < -1)
                ):
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"Line {line}, {name}: invalid {data.units} value. Use positive prices or finite fractional returns ≥ −1."
                ) from None
            values.append(val)
        times.append(day)
        rows.append(values)
        if len(times) > max_rows:
            raise ValueError(f"Use at most {max_rows:,} input rows.")
    if len(rows) < 4:
        raise ValueError("Too few observations to split. Supply a longer series.")
    arr = np.asarray(rows, dtype=np.float64)
    if data.units == "prices":
        times = times[1:]
        with np.errstate(over="raise", under="raise"):
            try:
                arr = arr[1:] / arr[:-1] - 1.0
            except FloatingPointError:
                raise ValueError("Price ratio outside floating-point range.") from None
    if minutes:
        step = timedelta(minutes=minutes)
        arr[[b - a != step for a, b in zip(stamps, stamps[1:])]] = np.nan
    if np.isnan(arr).all(axis=0).any():
        raise ValueError(
            "At least one series has no usable returns. Check dates and blanks."
        )
    return Panel(times, names, arr)
