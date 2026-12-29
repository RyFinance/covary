"""The clock, provider and model here are simulated. No live observations."""

from datetime import datetime, timedelta
import json
import numpy as np
import pytest

from triptych import forward as fw, lab, markets, challenge, mcp_server
from triptych.run import run


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = [datetime.fromisoformat("2026-10-21T00:03:10Z")]
    monkeypatch.setattr(markets, "now", lambda: clock[0])
    monkeypatch.setattr(markets, "credential", lambda k: "fixture")
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    calls = []

    def bars(opts, key, symbol, start, end, step):
        calls.append((start, end))
        assert end <= clock[0] - fw.BUFFER
        for i, t in enumerate(markets.slots("crypto", start, end, step)):
            yield t, float(10 + i)

    monkeypatch.setattr(markets, "bars", bars)

    def infer(context, d, progress, steps):
        assert context.shape == (1, 3, 128) and steps == 3
        np.savez(d / "predictions.npz", q=np.ones((1, 3, 99)) * 0.01)

    monkeypatch.setattr(challenge, "infer", infer)
    opts = markets.spec(
        dict(
            asset="crypto",
            interval="5m",
            days=3,
            provider="lse",
            symbols="BTC/USD ETH/USD SOL/USD",
        )
    )
    t = [
        markets.stamp(clock[0].replace(minute=0, second=0) - timedelta(minutes=5 * i))
        for i in range(900, 0, -1)
    ]
    rng = np.random.default_rng(80)
    quotes = {
        sym: dict(zip(t, 100 + rng.normal(size=len(t)))) for sym in opts["symbols"]
    }
    folder = tmp_path / "fixture"
    run(
        markets.assemble(opts, quotes, t, "offline fixture", "synthetic", t[-1]),
        folder,
        lambda _: None,
    )
    lab.analyze(folder, lambda _: None)
    return folder, clock, calls


def test_receipts_earliest_settlement_and_reuse(setup):
    folder, clock, calls = setup
    d = fw.issue(folder)
    r = fw.receipt(d)
    assert r["target"] == "2026-10-21T00:10Z" and r["due"] == "2026-10-21T00:16Z"
    assert len(r["rows"]) == 6
    assert (calls[0][1] - calls[0][0]) == timedelta(minutes=5 * 129)
    assert calls[0][1].minute == 0
    with pytest.raises(ValueError, match="already exists"):
        fw.issue(folder)
    clock[0] = datetime.fromisoformat(r["due"]) - timedelta(microseconds=1)
    with pytest.raises(ValueError, match="finalized"):
        fw.settle(folder, d)
    fw.check(folder)
    assert mcp_server.forward_tests(folder.name)["tests"][0]["status"] == "pending"
    assert len(calls) == 3
    clock[0] += timedelta(microseconds=1)
    assert fw.history(folder)[0]["status"] == "due"
    assert len(calls) == 3
    fw.check(folder)
    assert len(calls) == 6
    result = fw.settle(folder, d)
    assert len(calls) == 6 and len(result["rows"]) == 6
    assert result["rows"][0]["event"] == 1
    assert result["rows"][0]["loss"][challenge.MODEL] == pytest.approx(0.005**2)
    assert fw.history(folder)[0]["status"] == "scored"
    result["rows"][0]["event"] = 0
    (d / "outcome.json").write_text(json.dumps(result))
    assert fw.history(folder)[0]["status"] == "invalid"
    with pytest.raises(ValueError, match="Outcome differs"):
        fw.settle(folder, d)
    assert len(calls) == 6


@pytest.mark.parametrize(
    "file", ["closes.npy", "predictions.npz", "forecast.json", "request.json"]
)
def test_prevent_forecast_edits(setup, file):
    folder, clock, calls = setup
    d = fw.issue(folder)
    with (d / file).open("ab") as f:
        f.write(b" ")
    clock[0] += timedelta(hours=1)
    assert fw.history(folder)[0]["status"] == "invalid"
    with pytest.raises(ValueError):
        fw.settle(folder, d)
    assert len(calls) == 3


def test_incomplete_and_late_experiments_are_preserved(setup, monkeypatch):
    folder, clock, calls = setup
    with monkeypatch.context() as m:
        m.setattr(markets, "bars", lambda *args: iter([]))
        with pytest.raises(ValueError, match="partial panel"):
            fw.issue(folder)
    clock[0] += timedelta(hours=1)
    original = challenge.infer

    def slow(*args, **kw):
        original(*args, **kw)
        clock[0] += timedelta(minutes=8)

    monkeypatch.setattr(challenge, "infer", slow)
    with pytest.raises(ValueError, match="Missed"):
        fw.issue(folder)
    records = fw.history(folder)
    assert [j["status"] for j in records] == ["excluded", "excluded"]
    assert not list(fw.root(folder).glob("*/receipt.json"))
