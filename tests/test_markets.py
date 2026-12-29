"""Deterministic daily provider and refresh checks, never use a real key."""

import csv
from datetime import date, datetime, timedelta, timezone
import io
import json
from urllib.error import HTTPError

import pytest

from triptych import feeds, markets

DAY = datetime(2026, 12, 27, 10, tzinfo=timezone.utc)
OPTIONS = {
    "provider": "massive",
    "asset": "crypto",
    "symbols": "BTC/USD, ETH/USD XRP/USD",
    "start": "2025-01-01",
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(markets, "now", lambda: DAY)
    monkeypatch.setattr(markets, "credential", lambda _: "private-value")
    monkeypatch.setattr(markets.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        markets, "build_opener", lambda *_: pytest.fail("Unexpected network request")
    )


def fake(provider, key, ticker, start, end):
    assert key == "private-value"
    first = date.fromisoformat(start)
    days = [
        first + timedelta(days=i)
        for i in range((date.fromisoformat(end) - first).days + 1)
    ]
    if provider == "lse":
        return [
            dict(symbol=ticker, ts=str(day) + " 00:00:00.000000", close=10 + i % 7)
            for i, day in enumerate(days)
        ]
    assert ticker in {"X:BTCUSD", "X:ETHUSD", "X:XRPUSD"}
    return dict(
        status="OK",
        ticker=ticker,
        results=[
            dict(t=(day - date(1970, 1, 1)).days * 86400000, c=100 + i % 13)
            for i, day in enumerate(days)
            if i != 55 or ticker != "X:ETHUSD"
        ],
    )


def test_daily_alignment_and_limits(monkeypatch):
    monkeypatch.setattr(markets, "request", fake)
    data = markets.fetch(OPTIONS)
    rows = list(csv.reader(io.StringIO(data.raw.decode())))
    assert rows[0] == ["date", "BTC/USD", "ETH/USD", "XRP/USD"]
    assert rows[-1][0] == "2026-12-26" and rows[56][2] == ""
    assert data.kind == "historical" and "private-value" not in str(data.source)
    lse = markets.fetch(
        dict(
            provider="lse", asset="stocks", symbols="AAPL IBM MSFT", start="2023-01-01"
        )
    )
    assert b"2023-01-01" not in lse.raw and b"2023-01-02" in lse.raw
    with pytest.raises(ValueError, match="641"):
        markets.fetch(
            dict(
                provider="lse",
                asset="stocks",
                symbols="AAPL IBM MSFT",
                start="2025-01-01",
            )
        )


@pytest.mark.parametrize(
    "symbols",
    [
        "BTC/USD ETH/USD",
        "BTC/USD BTC/USD XRP/USD",
        "../x BTC/USD XRP/USD",
        "X:BTCUSD X:ETHUSD X:SOLUSD",
    ],
)
def test_malformed_universe_rejected_before_io(symbols):
    with pytest.raises(ValueError):
        markets.fetch(dict(OPTIONS, symbols=symbols))


def test_invalid_rows_and_paging(monkeypatch):
    def paged(*args):
        data = fake(*args)
        if args[-2] == OPTIONS["start"]:
            data["results"] = data["results"][:100]
            data["next_url"] = "https://untrusted.example"
        return data

    monkeypatch.setattr(markets, "request", paged)
    assert len(markets.fetch(OPTIONS).raw.splitlines()) == 726

    def broken(*args):
        data = fake(*args)
        data["results"].append(data["results"][0])
        return data

    monkeypatch.setattr(markets, "request", broken)
    with pytest.raises(ValueError, match="duplicate"):
        markets.fetch(OPTIONS)


def test_credentials_are_header_only(monkeypatch):
    class Opener:
        def open(self, req, timeout):
            assert "private-value" not in req.full_url
            if req.host == "api.massive.com":
                assert req.get_header("Authorization") == "Bearer private-value"
            else:
                assert req.host == "api.londonstrategicedge.com"
                assert req.get_header("X-api-key") == "private-value"
            raise HTTPError(req.full_url, 403, "private-value", {}, None)

    monkeypatch.setattr(markets, "build_opener", lambda *_: Opener())
    for name in ("lse", "massive"):
        with pytest.raises(ValueError, match="access denied") as exc:
            markets.request(name, "private-value", "AAPL", "2020-01-01", "2026-01-01")
        assert "private-value" not in str(exc.value)


def test_auto_refresh_and_failure_retention(tmp_path, monkeypatch):
    monkeypatch.setattr(markets, "request", fake)
    first = feeds.refresh(tmp_path, OPTIONS, True)
    folder = tmp_path / first["key"]
    original = (folder / "input.csv").read_bytes()
    assert feeds.refresh(tmp_path, OPTIONS) == dict(first, unchanged=True)
    feeds.sync_due(tmp_path)
    assert len(list(tmp_path.glob("market-*"))) == 1
    monkeypatch.setattr(markets, "now", lambda: DAY + timedelta(days=1))
    feeds.sync_due(tmp_path)
    [latest] = feeds.load(tmp_path).values()
    assert latest["key"] != first["key"] and latest["daily"]
    assert latest["end"] == "2026-12-27"
    assert (folder / "input.csv").read_bytes() == original
    monkeypatch.setattr(markets, "now", lambda: DAY + timedelta(days=2))
    monkeypatch.setattr(markets, "credential", lambda _: None)
    feeds.sync_due(tmp_path)
    [failure] = feeds.load(tmp_path).values()
    assert failure["key"] == latest["key"] and "MASSIVE_API_KEY" in failure["error"]
    assert not feeds.remember(tmp_path, folder, False)["daily"]
    assert "private-value" not in json.dumps(feeds.load(tmp_path))
