"""Read-only historical market sources. Credentials never enter a research record."""

from contextlib import contextmanager
from contextvars import ContextVar
import csv
from datetime import date, datetime, timedelta, timezone
import io
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import liquidity
from .panel import Input, digest, INTERVALS

PROVIDERS = {"lse": "London Strategic Edge", "massive": "Massive"}
KEYS = {"lse": "LSE_API_KEY", "massive": "MASSIVE_API_KEY"}
PRESETS = {
    "countries": (
        "International equity ETFs",
        "stocks",
        "EWJ EWG EWU EWC EWA EWZ EWT EWH",
    ),
    "rates": ("Rate and credit ETFs", "stocks", "SHY IEF LQD TIP MUB EMB BND AGG"),
    "industries": ("Industry ETFs", "stocks", "SMH XBI KRE XRT ITB XOP IYT IBB"),
    "styles": ("Equity style ETFs", "stocks", "VTV VUG IWD IWF MDY RSP USMV MTUM"),
    "resources": ("Resource ETFs", "stocks", "SLV GDX GDXJ DBC DBA UNG XME OIH"),
    "sectors": ("US sector ETFs", "stocks", "XLK XLF XLV XLE XLI XLY XLP XLU XLB"),
    "stocks": ("US equities", "stocks", "AAPL MSFT AMZN GOOGL NVDA JPM XOM WMT"),
    "macro": ("Cross-asset ETFs", "stocks", "SPY QQQ IWM TLT GLD USO EEM HYG"),
    "fx": (
        "FX majors",
        "fx",
        "EUR/USD GBP/USD AUD/USD NZD/USD USD/JPY USD/CHF USD/CAD",
    ),
    "crypto": ("Crypto USD", "crypto", "BTC/USD ETH/USD SOL/USD XRP/USD"),
}


def now():
    return datetime.now(timezone.utc)


def credential(provider):
    name = KEYS[provider]
    if os.environ.get(name):
        return os.environ[name].strip()
    location = os.environ.get("COVARY_KEY_FILE") or os.environ.get("TRIPTYCH_KEY_FILE")
    pointer = Path(".triptych-key-file")
    if not location and pointer.is_file():
        location = pointer.read_text().strip()
    path = Path(location or ".env").expanduser()
    if path.is_file():
        for line in path.read_text().splitlines():
            field, _, value = line.partition("=")
            if field.strip() == name:
                return value.strip().strip("'\"")
    return ""


def catalog():
    return {
        "providers": {
            k: {"name": v, "configured": bool(credential(k))}
            for k, v in PROVIDERS.items()
        },
        "presets": {
            k: {"label": title, "asset": asset, "symbols": symbols}
            for k, (title, asset, symbols) in PRESETS.items()
        },
    }


def spec(options):
    provider, asset = options["provider"], options["asset"]
    symbols = options["symbols"]
    if provider not in PROVIDERS or asset not in ("stocks", "crypto", "fx"):
        raise ValueError("Choose a market source and asset class.")
    if isinstance(symbols, str):
        symbols = re.split(r"[,\s]+", symbols.strip().upper())
    if (
        not isinstance(symbols, list)
        or not all(isinstance(s, str) for s in symbols)
        or not 3 <= len(symbols) <= 15
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("Supply 3–15 distinct symbols.")
    pattern = {
        "stocks": r"[A-Z][A-Z0-9.\-]{0,14}",
        "crypto": r"[A-Z0-9]{2,12}/USD",
        "fx": r"[A-Z]{3}/[A-Z]{3}",
    }[asset]
    if any(not re.fullmatch(pattern, s) for s in symbols):
        raise ValueError(
            "Use ticker symbols for equities and slash pairs for FX or crypto (e.g. BTC/USD)."
        )
    interval = options.get("interval", "1d")
    if interval != "1d":
        if not isinstance(interval, str) or interval not in INTERVALS:
            raise ValueError("Choose 1m, 5m, 15m or 1d.")
        minutes = INTERVALS[interval]
        days = options.get("days", (10 if asset == "stocks" else 4) * minutes)
        if type(days) is not int or not 1 <= days <= 30 * minutes:
            raise ValueError(f"Choose 1–{30 * minutes} calendar days for {interval}.")
        return dict(
            provider=provider,
            asset=asset,
            symbols=symbols,
            interval=interval,
            days=days,
        )
    start = date.fromisoformat(options["start"])
    if start < date(1990, 1, 1) or (now().date() - start).days < 642:
        raise ValueError(
            "Choose a start from 1990 onward with room for at least 641 completed observations."
        )
    return dict(
        provider=provider, asset=asset, symbols=symbols, start=start.isoformat()
    )


_meter = ContextVar("provider_meter", default=None)


@contextmanager
def traffic():
    """Count API attempts and body bytes read in this scope. Never store requests or keys."""
    stats = {"requests": 0, "body_bytes": 0}
    token = _meter.set(stats)
    try:
        yield stats
    finally:
        _meter.reset(token)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(provider, key, symbol, start, end, interval="1d"):
    headers = {"User-Agent": "Covary-research/1.0", "Accept": "application/json"}
    if provider == "lse":
        url = "https://api.londonstrategicedge.com/vault/candles?" + urlencode(
            dict(
                symbol=symbol,
                timeframe=interval,
                start=start,
                end=end,
                order="asc",
                limit=5000,
            )
        )
        headers["x-api-key"] = key
    elif interval == "quote":
        url = f"https://api.massive.com/v3/quotes/{symbol}?" + urlencode(
            {
                "timestamp.gte": start,
                "timestamp.lt": end,
                "limit": 1,
                "sort": "timestamp",
                "order": "desc",
            }
        )
        headers["Authorization"] = "Bearer " + key
    else:
        span = "1/day" if interval == "1d" else f"{INTERVALS[interval]}/minute"
        url = f"https://api.massive.com/v2/aggs/ticker/{symbol}/range/{span}/{start}/{end}?adjusted=true&sort=asc&limit=50000"
        headers["Authorization"] = "Bearer " + key
    label = f"{PROVIDERS[provider]} · {symbol}"
    for attempt in range(2):
        try:
            meter = _meter.get()
            if meter is not None:
                meter["requests"] += 1
            req = Request(url, headers=headers)
            with build_opener(NoRedirect()).open(req, timeout=30) as response:
                raw = response.read(12 * 1024**2)
                if meter is not None:
                    meter["body_bytes"] += len(raw)
            return json.loads(raw)
        except HTTPError as exc:
            if exc.code == 429:
                raise ValueError(
                    f"{label} reached a rate limit. Retry in a minute or request fewer symbols."
                ) from None
            if exc.code in (401, 403):
                raise ValueError(
                    f"{label} access denied. Check the API key and dataset entitlement."
                ) from None
            if attempt or exc.code not in (500, 502, 503, 504):
                raise ValueError(
                    f"{label} returned HTTP {exc.code}. Check the symbol and data access."
                ) from None
        except (OSError, ValueError):
            if attempt:
                raise ValueError(
                    f"{label} unavailable or returned an invalid response."
                ) from None
        time.sleep(1)


def instrument(options, symbol):
    provider = options["provider"]
    ticker = symbol
    if provider == "massive" and options["asset"] != "stocks":
        ticker = ("C:" if options["asset"] == "fx" else "X:") + symbol.replace("/", "")
    return ticker


def daily(options, key, symbol, end):
    provider = options["provider"]
    ticker = instrument(options, symbol)
    observations = {}
    start = options["start"]
    while start <= end:
        payload = request(provider, key, ticker, start, end)
        lse = provider == "lse"
        if not isinstance(payload, dict) and not (lse and isinstance(payload, list)):
            raise ValueError(f"Unexpected market response for {symbol}.")
        if lse:
            rows = payload if isinstance(payload, list) else payload.get("data")
        else:
            if payload.get("ticker") != ticker or payload.get("status") not in (
                "OK",
                "DELAYED",
            ):
                raise ValueError(
                    f"Unexpected Massive response for {symbol}. Check the ticker and entitlement."
                )
            rows = payload.get("results")
        if not isinstance(rows, list):
            raise ValueError(f"No usable daily bars for {symbol}.")
        for bar in rows:
            if not isinstance(bar, dict):
                raise ValueError(f"Unexpected market bar for {symbol}.")
            if lse:
                if bar["symbol"] != ticker:
                    raise ValueError(f"Unexpected instrument for {symbol}.")
                day = datetime.fromisoformat(bar["ts"]).date()
                close = bar["close"]
            else:
                day = datetime.fromtimestamp(bar["t"] / 1000, timezone.utc).date()
                close = bar["c"]
            d = day.isoformat()
            if (
                d < start
                or d > end
                or d in observations
                or type(close) not in (float, int)
                or not math.isfinite(close)
                or close <= 0
            ):
                raise ValueError(
                    f"Unexpected date, duplicate or invalid close for {symbol} on {d}."
                )
            liquidity.observe(symbol, d, bar, close, lse)
            observations[d] = float(close)
        if not (len(rows) == 5000 if lse else payload.get("next_url")):
            break
        if not rows:
            raise ValueError(f"Incomplete data for {symbol}.")
        # Rebuild each request against the same host, never forward keys to pagination URLs.
        start = (date.fromisoformat(max(observations)) + timedelta(days=1)).isoformat()
        time.sleep(0.4)
    if options["asset"] != "crypto":
        observations = {
            d: v for d, v in observations.items() if date.fromisoformat(d).weekday() < 5
        }
    if len(observations) < 641:
        raise ValueError(
            f"{PROVIDERS[provider]} supplied {len(observations)} daily prices for {symbol}. Need 641. Try a longer range, LSE for equities, or a longer-listed symbol."
        )
    return observations


def fetch(options, progress=None):
    opts = spec(options)
    provider = opts["provider"]
    key = credential(provider)
    if not key:
        raise ValueError(
            f"Set {KEYS[provider]} in the server environment or local key file."
        )
    if "interval" in opts:
        return intraday(opts, key, progress)
    today = now().date()
    # Leave an additional day for delayed US bars around midnight UTC.
    end = (
        today
        - timedelta(
            days=2 if provider == "massive" and opts["asset"] == "stocks" else 1
        )
    ).isoformat()
    by_symbol = {}
    for symbol in opts["symbols"]:
        if by_symbol:
            time.sleep(0.4)
        if progress:
            progress(f"Downloading {symbol} · 1d")
        by_symbol[symbol] = daily(opts, key, symbol, end)
    first = max(min(x) for x in by_symbol.values())
    last = min(max(x) for x in by_symbol.values())
    if (today - date.fromisoformat(last)).days > 10:
        raise ValueError(
            f"Common history ends on {last}. Check for inactive instruments or a stale feed."
        )
    days = sorted(
        {d for series in by_symbol.values() for d in series if first <= d <= last}
    )
    if any(sum(d in series for d in days) < 641 for series in by_symbol.values()):
        raise ValueError("Fewer than 641 prices for a symbol within the shared range.")
    convention = (
        "Vault daily closes by UTC date. Equity bars may include extended hours."
        if provider == "lse"
        else "Daily aggregate closes, adjusted=true, UTC date of provider bar start."
    )
    calendar = (
        "All quoted days" if opts["asset"] == "crypto" else "Quoted weekdays"
    ) + ", shared date range, no forward fills."
    return assemble(opts, by_symbol, days, convention, calendar, end)


def assemble(opts, by_symbol, days, convention, calendar, end, **extra):
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(["date", *by_symbol])
    for d in days:
        out.writerow([d, *(series.get(d, "") for series in by_symbol.values())])
    raw = buf.getvalue().encode()
    name = next(
        (
            title
            for title, asset, symbols in PRESETS.values()
            if asset == opts["asset"] and symbols.split() == opts["symbols"]
        ),
        f"{opts['symbols'][0]} + {len(by_symbol) - 1} more",
    )
    label = PROVIDERS[opts["provider"]]
    if "interval" in opts:
        name += " · " + opts["interval"]
    coverage = {
        s: dict(first=min(x), last=max(x), bars=len(x)) for s, x in by_symbol.items()
    }
    return Input(
        raw,
        "prices",
        "historical",
        dict(
            title=f"{label} · {name}",
            source=f"{label} · {convention}",
            calendar=calendar,
            market=opts,
            requested_end=end,
            **extra,
            retrieved=now().isoformat(),
            coverage=coverage,
            sha256=digest(raw),
        ),
    )


def slots(asset, start, end, step):
    """Expected UTC starts. Missing quotes never compress time."""
    if asset == "stocks":
        import exchange_calendars as xc

        schedule = xc.get_calendar("XNYS").schedule.loc[
            str(start.date()) : str(end.date())
        ]
        for row in schedule.itertuples():
            t = max(start, row.open.to_pydatetime())
            stop = min(end, row.close.to_pydatetime())
            while t < stop:
                yield t
                t += step
        return
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("America/New_York")
    t = start
    while t < end:
        local = t.astimezone(zone)
        if asset == "crypto" or (local - timedelta(hours=17)).weekday() in (
            6,
            0,
            1,
            2,
            3,
        ):
            yield t
        t += step


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def bars(opts, key, symbol, start, end, step):
    provider = opts["provider"]
    lse = provider == "lse"
    ticker = instrument(opts, symbol)
    cursor = start
    while cursor < end:
        if lse:
            a, b = (t.strftime("%Y-%m-%dT%H:%M:%S") for t in (cursor, end))
        else:
            a, b = int(cursor.timestamp() * 1000), int(end.timestamp() * 1000) - 1
        payload = request(provider, key, ticker, a, b, opts["interval"])
        if lse:
            rows = payload.get("data") if isinstance(payload, dict) else payload
        elif (
            isinstance(payload, dict)
            and payload.get("ticker") == ticker
            and payload.get("status") in ("OK", "DELAYED")
        ):
            rows = payload.get("results", [])
        else:
            raise ValueError(f"Unexpected response for {symbol}. Check dataset access.")
        if not isinstance(rows, list):
            raise ValueError(f"No usable bars for {symbol}.")
        last = None
        for bar in rows:
            try:
                if lse:
                    if bar["symbol"] != ticker:
                        raise ValueError
                    t = datetime.fromisoformat(bar["ts"])
                    t = (
                        t.astimezone(timezone.utc)
                        if t.tzinfo
                        else t.replace(tzinfo=timezone.utc)
                    )
                    close = bar["close"]
                else:
                    t = datetime.fromtimestamp(bar["t"] / 1000, timezone.utc)
                    close = bar["c"]
                if (
                    (t - start) % step
                    or type(close) not in (float, int)
                    or not math.isfinite(close)
                    or close <= 0
                ):
                    raise ValueError
            except (OverflowError, KeyError, TypeError, ValueError, OSError):
                raise ValueError(
                    f"Malformed or off-grid {opts['interval']} bar for {symbol}."
                ) from None
            if t >= end or t < start:
                continue
            if t < cursor or (last and t <= last):
                raise ValueError(f"Duplicate or unordered bars for {symbol}.")
            last = t
            liquidity.observe(symbol, stamp(t), bar, close, lse)
            yield t, float(close)
        if not (len(rows) == 5000 if lse else payload.get("next_url")):
            break
        if last is None:
            raise ValueError(f"Incomplete intraday history for {symbol}.")
        cursor = last + step
        time.sleep(0.4)


def intraday(opts, key, progress):
    minutes = INTERVALS[opts["interval"]]
    step = timedelta(minutes=minutes)
    current = now() - timedelta(minutes=1)
    end = current.replace(
        minute=current.minute // minutes * minutes, second=0, microsecond=0
    )
    start = end - timedelta(days=opts["days"])
    grid = dict.fromkeys(slots(opts["asset"], start, end, step))
    by_symbol = {}
    for symbol in opts["symbols"]:
        if progress:
            progress(f"Downloading {symbol} · {opts['interval']}")
        if by_symbol:
            time.sleep(0.4)
        series = {
            t: v for t, v in bars(opts, key, symbol, start, end, step) if t in grid
        }
        if not series:
            raise ValueError(
                f"No in-session {opts['interval']} prices for {symbol}. Check coverage or increase days."
            )
        by_symbol[symbol] = series
    first = max(min(s) for s in by_symbol.values())
    last = min(max(s) for s in by_symbol.values())
    if end - last > timedelta(days=7):
        raise ValueError(
            f"Shared intraday data ends at {stamp(last)}. Check feed freshness."
        )
    times = [t for t in grid if first <= t <= last]
    for symbol, series in by_symbol.items():
        n = sum(t in series and t - step in series and t - step >= first for t in times)
        if n < 640:
            raise ValueError(
                f"Only {n} adjacent returns for {symbol}. Need 640. Increase calendar days or choose more liquid instruments."
            )
    schedule = {
        "stocks": "NYSE regular sessions with early closes",
        "fx": "Sunday 17:00 to Friday 17:00 New York",
        "crypto": "24/7",
    }[opts["asset"]]
    data = {
        s: {stamp(t): v for t, v in series.items()} for s, series in by_symbol.items()
    }
    convention = f"Native {opts['interval']} closes labelled by UTC bar start. End exclusive with one minute finalization buffer."
    if opts["provider"] == "massive":
        convention += " adjusted=true."
    return assemble(
        opts,
        data,
        [stamp(t) for t in times],
        convention,
        schedule + ", shared range, no fills or returns across breaks.",
        stamp(end),
        requested_start=stamp(start),
    )
