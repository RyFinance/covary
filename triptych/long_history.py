"""Private, dated snapshots of public long-horizon data and provider cross-checks."""

from collections import defaultdict
import csv
from datetime import datetime, timezone
import html
import json
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener
import numpy as np
import exchange_calendars as xc
from . import markets
from discovery_engine.equations import Frame

NYU = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html"
CPI = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCNS"
SYMBOLS = "EWJ EWG EWU EWC EWA EWZ EWT EWH".split()
# Total Distribution, ex-date, USD per share. Recheck against both current feeds.
ISSUER = {
    ("EWA", "2024-12-17"): (0.416458, "https://www.ishares.com/us/products/239607/EWA"),
    ("EWH", "2023-12-20"): (0.429494, "https://www.ishares.com/us/products/239657/EWH"),
    ("EWH", "2024-12-17"): (0.344493, "https://www.ishares.com/us/products/239657/EWH"),
    ("EWT", "2021-12-13"): (
        1.760254,
        "https://www.ishares.com/us/products/239686/ishares-msci-taiwan-etf-ewt",
    ),
    ("EWZ", "2026-12-15"): (0.968988, "https://www.ishares.com/us/products/239612/"),
}


def annual(page, cpi):
    prices = {}
    for row in csv.DictReader(cpi.splitlines()):
        day = row["observation_date"]
        if day.endswith("-12-01"):
            year = int(day[:4])
            if year in prices:
                raise ValueError("Duplicate CPI")
            prices[year] = float(row["CPIAUCNS"])
    rows = []
    rejected = []
    prev = np.full(3, 100.0)
    expected = 1928
    valid = False
    for block in re.findall(r"<tr\b.*?</tr>", page, re.I | re.S):
        cells = [
            " ".join(html.unescape(re.sub("<[^>]*>", "", x)).split())
            for x in re.findall(r"<td\b.*?</td>", block, re.I | re.S)
        ]
        if not cells:
            continue
        if cells[0] == "Year":
            valid = all(
                word.lower() in cells[i].lower()
                for i, word in (
                    (1, "includes dividends"),
                    (3, "T.Bill"),
                    (4, "10-year"),
                    (8, "includes dividends"),
                    (10, "T.Bill"),
                    (11, "T. Bond"),
                )
            )
        if not re.fullmatch("[0-9]{4}", cells[0]):
            continue
        year = int(cells[0])
        if not valid or year != expected or len(cells) < 12:
            raise ValueError("Changed NYU schema or skipped year")
        expected += 1
        gains = np.array([float(cells[i].removesuffix("%")) / 100 for i in (1, 4, 3)])
        wealth = np.array([float(re.sub(r"[$,\s]", "", cells[i])) for i in (8, 11, 10)])
        if (
            not np.isfinite([gains, wealth]).all()
            or gains.min() <= -1
            or wealth.min() <= 0
        ):
            raise ValueError("Invalid wealth series")
        # Percentages rounded to .01 percentage point, both wealth values to cents.
        mismatch = abs(prev * (1 + gains) - wealth) > (
            prev * 0.00005 + 0.005 * (2 + abs(gains)) + 0.000001
        )
        if mismatch.any():
            rejected.append(
                dict(
                    year=year,
                    reason="wealth discrepancy",
                    reported=gains.tolist(),
                    implied=(wealth / prev - 1).tolist(),
                )
            )
        elif year not in prices or year - 1 not in prices:
            rejected.append(dict(year=year, reason="missing December CPI"))
        else:
            inflation = prices[year] / prices[year - 1] - 1
            if not np.isfinite(inflation) or inflation <= -1:
                raise ValueError("Invalid inflation")
            rows.append(dict(year=year, returns=gains.tolist(), inflation=inflation))
        prev = wealth
    if not rows:
        raise ValueError("No reconciled years")
    return rows, rejected


def day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat()


def reconcile(symbol, chart, cash, start, end):
    if chart["meta"]["symbol"] != symbol or chart["meta"]["currency"] != "USD":
        raise ValueError("Unexpected instrument")
    reported = defaultdict(float)
    primary = defaultdict(float)
    discrepancies = []
    for name in ("dividends", "capitalGains"):
        for r in chart["events"].get(name, {}).values():
            reported[day(r["date"])] += r["amount"]
    seen = set()
    for r in cash:
        if r["ticker"] != symbol or r["currency"] != "USD" or r["id"] in seen:
            raise ValueError("Invalid corporate action")
        seen.add(r["id"])
        primary[r["ex_dividend_date"]] += r["split_adjusted_cash_amount"]
    series = {}
    for d in sorted(set(primary) | set(reported)):
        if not start <= d <= end:
            continue
        a, b = primary[d], reported[d]
        # Yahoo rounds pre-split distributions to mills before split adjustment.
        factor = 1.0
        for split in chart["events"].get("splits", {}).values():
            if day(split["date"]) > d:
                factor *= split["denominator"] / split["numerator"]
        if min(a, b) <= 0 or not np.isfinite([a, b]).all():
            raise ValueError(f"Missing distribution {symbol} {d}")
        if abs(a - b) > 0.000501 * max(1.0, factor):
            if (symbol, d) not in ISSUER:
                raise ValueError(f"Unresolved payout {symbol} {d}")
            value, source = ISSUER[symbol, d]
            if min(abs(value - b), abs(value - a)) > 0.000501:
                raise ValueError("Issuer exception no longer matches")
            discrepancies.append(
                dict(
                    symbol=symbol,
                    day=d,
                    massive=a,
                    chart=b,
                    issuer=value,
                    source=source,
                )
            )
            a = value
        series[d] = a
    if not series:
        raise ValueError("No distributions")
    return series, reported, discrepancies


def basket(read, end):
    start = "2008-01-02"
    cal = xc.get_calendar("XNYS", start="2007-01-01", end=end)
    days = [str(t.date()) for t in cal.sessions_in_range(start, end)]
    tape = np.full((len(days), len(SYMBOLS), 9), np.nan)
    payments = np.zeros(tape.shape[:2])
    issues = []
    worst = 0.0
    for j, s in enumerate(SYMBOLS):
        chart = json.loads(read(s + "-chart.json"))["chart"]["result"][0]
        cash = json.loads(read(s + "-cash.json"))
        if cash.get("next_url"):
            raise ValueError("Truncated cash actions")
        actual, shown, exceptions = reconcile(
            s, chart, cash["results"], start, days[-1]
        )
        issues.extend(exceptions)
        idx = {day(v): i for i, v in enumerate(chart["timestamp"])}
        if len(idx) != len(chart["timestamp"]) or not set(actual).issubset(days):
            raise ValueError("Invalid ETF dates")
        if not set(days).issubset(idx):
            raise ValueError("Incomplete ETF sessions for " + s)
        ix = [idx[t] for t in days]
        q = chart["indicators"]["quote"][0]
        for k, col in enumerate(("close", "open", "high", "low", "volume")):
            tape[:, j, k] = np.array(q[col], float)[ix]
        c = tape[:, j, 0]
        adj = np.array(chart["indicators"]["adjclose"][0]["adjclose"], float)[ix]
        ex = np.array([shown[t] for t in days])
        # Vendor adjusted series uses a backwards adjustment based on previous close.
        residual = abs(adj[1:] / adj[:-1] - c[1:] / (c[:-1] - ex[1:]))
        if not np.isfinite(residual).all() or residual.max() > 2e-5:
            raise ValueError("Adjusted path failed " + s)
        worst = max(worst, float(residual.max()))
        payments[:, j] = [actual.get(t, 0) for t in days]
    if not np.isfinite(tape[:, :, :5]).all() or tape[:, :, :5].min() <= 0:
        raise ValueError("Invalid OHLCV")
    close = tape[:, :, 0]
    price = close[1:] / close[:-1] - 1
    total = (close[1:] + payments[1:]) / close[:-1] - 1
    f = Frame(days[1:], SYMBOLS, [], total, np.empty((len(total), 0)), tape=tape[1:])
    return (
        f,
        price,
        dict(
            start=days[0],
            end=days[-1],
            sessions=len(days),
            payouts=int(np.count_nonzero(payments)),
            exceptions=issues,
            adjusted_max_residual=worst,
        ),
    )


def fetch(folder, until):
    """Refresh through the day before 'until' UTC. Never follow authenticated redirects."""
    folder.mkdir(parents=True, exist_ok=False, mode=0o700)

    def download(name, url, headers=None):
        req = Request(
            url,
            headers=headers
            or {"User-Agent": "Mozilla/5.0 (research data verification)"},
        )
        opener = build_opener(markets.NoRedirect())
        for attempt in range(2):
            try:
                with opener.open(req, timeout=35) as r:
                    data = r.read(12000001)
                break
            except HTTPError as exc:
                if attempt or exc.code not in (429, 502, 503, 504):
                    raise
                time.sleep(65)
        if len(data) > 12000000:
            raise ValueError("Excessive response")
        (folder / name).write_bytes(data)

    download("nyu.html", NYU)
    subprocess.run(
        [
            "curl",
            "--disable",
            "-fsSL",
            "--proto",
            "=https",
            "--http1.1",
            "--max-time",
            "45",
            "--retry",
            "1",
            "--max-filesize",
            "500000",
            "-o",
            str(folder / "cpi.csv"),
            CPI,
        ],
        check=True,
    )
    key = markets.credential("massive")
    if not key:
        raise ValueError("Missing Massive dividend access")
    for i, ticker in enumerate(SYMBOLS):
        if i:
            time.sleep(13)
        download(
            ticker + "-chart.json",
            f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1=0&period2={until}&interval=1d&events=div%2Csplits%2CcapitalGains",
        )
        download(
            ticker + "-cash.json",
            f"https://api.massive.com/stocks/v1/dividends?ticker={ticker}&limit=1000",
            {"Authorization": "Bearer " + key},
        )
