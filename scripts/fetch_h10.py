"""Rebuild the public H.10 example from the Board's country tables."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

# Fixed before searching. Omit explicit USD/HKD and EUR/DKK pegs.
SERIES = dict(
    AUD="al",
    BRL="bz",
    CAD="ca",
    CHF="sz",
    EUR="eu",
    GBP="uk",
    JPY="ja",
    KRW="ko",
    MXN="mx",
    NOK="no",
    NZD="nz",
    SEK="sd",
    ZAR="sf",
)
DIRECT = {"AUD", "EUR", "GBP", "NZD"}
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def parse(raw, name):
    html = raw.decode("utf-8", errors="replace")
    unit = re.search(r'<span class="tableunit">\s*\(Rates in ([^)]+)\)', html)[1]
    direct = name in DIRECT
    if not (
        unit.startswith("U.S. dollars per ")
        if direct
        else unit.endswith(" per U.S. dollar")
    ):
        raise ValueError(f"Unexpected quote convention for {name}: {unit}")
    quotes = {}
    for d, m, y, v in re.findall(
        r"<th [^>]*>\s*(\d+)-([A-Z]+)-(\d\d)\s*</th>\s*<td [^>]*>\s*([^ <]+)\s*</td>",
        html,
    ):
        day = date(2000 + int(y), MONTHS.index(m) + 1, int(d)).isoformat()
        if day > "2025-12-31":
            continue
        if day in quotes:
            raise ValueError(f"Duplicate date {name} {day}")
        quotes[day] = (
            "" if v == "ND" else (v if direct else str(Decimal(1) / Decimal(v)))
        )
    if len(quotes) < 6700 or min(quotes) != "2000-01-03" or max(quotes) != "2025-12-31":
        raise ValueError(f"Incomplete source for {name}")
    return unit, quotes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New directory for CSV and provenance"
    )
    dest = parser.parse_args().output
    sources = {}
    quotes = {}
    for name, code in SERIES.items():
        url = f"https://www.federalreserve.gov/releases/h10/hist/dat00_{code}.htm"
        print(name, url, flush=True)
        raw = subprocess.check_output(
            [
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--retry",
                "2",
                "--max-time",
                "45",
                url,
            ]
        )
        unit, quotes[name] = parse(raw, name)
        if set(quotes[name]) != set(quotes["AUD"]):
            raise ValueError(f"Calendar mismatch for {name}")
        sources[name] = dict(
            url=url,
            unit=unit,
            inverted=name not in DIRECT,
            sha256=hashlib.sha256(raw).hexdigest(),
        )
        time.sleep(0.4)
    dest.mkdir(parents=True, exist_ok=False)
    path = dest / "h10.csv"
    with path.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["date", *SERIES])
        for day in sorted(quotes["AUD"]):
            values = [quotes[name][day] for name in SERIES]
            if any(values):
                writer.writerow([day, *values])
    provenance = dict(
        title="Federal Reserve H.10 · 13 currencies",
        source="Board of Governors of the Federal Reserve System • New York noon buying rates",
        url="https://www.federalreserve.gov/releases/h10/hist/",
        retrieved=datetime.now(timezone.utc).isoformat(),
        units="USD per currency unit, with reciprocal quotes converted using 28-digit decimal arithmetic.",
        calendar="2000–2025. Omit dates with no quotes across the panel. Individual ND entries remain missing.",
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        series=sources,
    )
    (dest / "h10.json").write_text(
        json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
