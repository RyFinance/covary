"""Isolated daemon, policy and economic tests. Never use real provider credentials."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json

import numpy as np
import pytest

from discovery_engine import explore
from experiments.autonomy_bench import world
from triptych import (
    autonomy as a,
    markets,
    mcp_server,
    paper,
    research_records as records,
)
from triptych.panel import parse
from verification import economics as econ, stress


def test_timed_search_delay(tmp_path, monkeypatch):
    monkeypatch.setattr(a.time, "time", lambda: 100)
    flag = tmp_path / ".fast-until"
    assert a.search_delay(tmp_path, 49) == a.PERIOD
    flag.write_text("101")
    assert a.search_delay(tmp_path, 49) == 0
    assert a.search_delay(tmp_path, None) == a.PERIOD
    flag.write_text("100")
    assert a.search_delay(tmp_path, 49) == a.PERIOD
    assert a.search_delay(tmp_path, 48) == 3
    flag.write_text("bad")
    assert a.search_delay(tmp_path, 49) == a.PERIOD


def quote(feed):
    p = world("noise", 400)
    opts = a.FEEDS[feed]
    n = 1800
    series = {
        s: dict(zip(p.times[:n], 100 * np.cumprod(1 + p.values[:n, i % 4])))
        for i, s in enumerate(opts["symbols"])
    }
    return markets.assemble(
        opts, series, p.times[:n], "test", "fixture", p.times[n - 1]
    )


@pytest.fixture
def db(tmp_path):
    with closing(a.connect(tmp_path)) as con:
        a.store_panel(con, "fx 1d", quote("fx 1d"))
        yield con


def test_service_replay_learning_and_no_feedback(db, tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    first = a.cycle(db, 33)
    second = a.cycle(db, 34)
    assert first == 1 and second == 2
    assert "Exact match" in a.reproduce(db, first)
    assert (
        records.evidence(db, first)["recipe"]["key"]
        != records.evidence(db, second)["recipe"]["key"]
    )
    stats = mcp_server.discovery_status()
    assert stats["counts"]["interactions"] == 448
    assert stats["counts"]["portfolios"] == 24
    assert len(stats["stress"]) > 0
    assert len(mcp_server.theory_log(search="FX economics")) == 1
    assert len(mcp_server.theory_log(before=2)) == 1
    assert mcp_server.theory_evidence(2)["objective"] == "economics"
    before = a.propose(db, "fx 1d", "structure", 100)
    db.execute(
        "UPDATE replays SET verdict='consistent',risk='pretend',record=?", (a.pack({}),)
    )
    db.execute("UPDATE checks SET grade='pretend'")
    assert a.propose(db, "fx 1d", "structure", 100) == before
    with pytest.raises(ValueError, match="differs"):
        a.reproduce(db, first)


def test_crypto_excluded_and_monotone(db):
    assert all(
        o["asset"] != "crypto" and "BTC/USD" not in o["symbols"]
        for o in a.FEEDS.values()
    )
    d = quote("fx 1d")
    assert not a.store_panel(db, "fx 1d", d)
    d.source["market"] = dict(d.source["market"], asset="crypto")
    with pytest.raises(ValueError, match="unapproved|Unapproved"):
        a.store_panel(db, "fx 1d", d)


def test_missing_quotes_preserved_on_open_days():
    days = ["2026-12-23", "2026-12-24", "2026-12-25", "2026-12-29", "2026-12-30"]
    q = {s: dict(zip(days, [100, 101, 1000, 103, 104])) for s in ("A", "B", "C")}
    raw = markets.assemble(
        dict(provider="lse", asset="stocks", symbols=list(q)),
        q,
        days,
        "text",
        "test",
        days[-1],
    )
    fixed = a.sessions(raw)
    assert fixed.source["excluded_dates"] == ["2026-12-25"]
    assert fixed.source["missing_dates"] == ["2026-12-28"]
    p = parse(fixed)
    assert np.isnan(p.values[1:3]).all()
    assert p.values[0, 0] == pytest.approx(0.01)
    assert p.values[-1, 0] == pytest.approx(104 / 103 - 1)


def test_future_poison_cannot_change_coaching_or_model():
    p = world("lead", 57)
    r = explore.propose(p.names, 513, {}, {}, lambda _: False)
    before = a.develop(p, r, "economics", "demo")
    p.values[p.split :] = -0.99
    assert a.develop(p, r, "economics", "demo") == before
    for op in explore.FAMILIES[:-1]:
        y = p.values[:, 0].copy()
        old = explore.expression(y, op, 10)
        y[1000:] = np.nan
        np.testing.assert_array_equal(old[:1000], explore.expression(y, op, 10)[:1000])


def test_adaptation_and_uniform_exploration():
    memory = {k: ([500, 0] if k == "range" else [0, 500]) for k in explore.FAMILIES}
    rows = [
        explore.propose(list("ABCD"), i, memory, {}, lambda _: False) for i in range(60)
    ]
    assert all(r["family"] == "range" for r in rows if r["arm"] == "adaptive")
    assert any(r["family"] != "range" and r["arm"] == "uniform" for r in rows)
    assert len(set(r["key"] for r in rows)) > 50


def test_execution_delay_no_missing_pnl_and_costs():
    times = world("noise", 42).times[:8]
    x = np.zeros((8, 4))
    x[1, 0] = 0.5
    x[2, 0] = 0.02
    signals = np.zeros_like(x)
    signals[0, :2] = [0.5, -0.5]
    path = econ.path(times, x, signals, 1)
    gross, turn, _, _ = path
    assert gross.tolist() == [0, 0, 0.01, 0, 0, 0, 0, 0]
    assert turn.sum() == pytest.approx(2.01)
    r = econ.metrics(path)
    assert r["returns"]["10"] < r["returns"]["2"] < r["returns"]["0"]
    assert r["sharpe"] is None
    x[2, 0] = np.nan
    with pytest.raises(ValueError, match="exposed"):
        econ.path(times, x, signals, 1)
    with pytest.raises(ValueError):
        econ.path(times, x, signals, 1, 0)


def test_cross_sectional_gross_and_session_exits():
    x = np.array([[2.0, 3.0, -1.0, -2.0], [1.0, -2.0, -1.0, np.nan]])
    for policy in econ.POLICIES:
        w = econ.positions(x, policy)
        assert (
            np.allclose(w.sum(1), 0) and (abs(w).sum(1) <= 1).all() and not w[1].any()
        )
    t = [f"2026-10-0{day}T15:0{i}Z" for day in [1, 2] for i in range(6)]
    w = np.tile([0.5, -0.5], (12, 1))
    x = np.zeros_like(w)
    x[6] = np.nan
    x[[6, 7], 0] = 0.5
    g, c, idx, n = econ.path(t, x, w, 4)
    assert n == 2 and not g.any()
    np.testing.assert_allclose(np.bincount(idx, weights=c), [2, 2])


def test_stress_refuses_lucky_short_constant_or_reversal():
    assert stress.contrast(np.ones(79), 1)["status"] == "too few days"
    assert stress.contrast(np.ones(80), 1)["status"] == "constant"
    assert (
        stress.contrast(np.repeat([-0.1] * 4 + [2] * 4, 80), 1)["status"]
        == "inconclusive"
    )
    assert stress.cutoff(100) > stress.cutoff(1)
    assert stress.contrast(np.linspace(0.99, 1, 800), 100)["status"] == "positive"


def test_failure_preserves_prefix(db, monkeypatch):
    def fail(*_):
        raise ValueError("replay failed")

    monkeypatch.setattr(a, "judge", fail)
    k = a.cycle(db, 33)
    r = records.evidence(db, k)
    assert r["phase"] == "failed" and r["coaching"] and r["plan_id"]
    assert "association" not in r


def test_refresh_throttle_and_failure(db, monkeypatch):
    fetches = []

    def offline(opts, progress):
        fetches.append(opts)
        raise ValueError("provider unavailable")

    monkeypatch.setattr(markets, "fetch", offline)
    a.refresh(db)
    a.refresh(db)
    assert len(fetches) == 1 and "crypto" not in str(fetches)
    assert any(f["error"] for f in records.status(db)["feeds"])


def test_forward_window_closed_once_and_changes_blocked(db):
    now = datetime(2001, 1, 1, tzinfo=timezone.utc)
    frozen = dict(
        recipe=explore.propose(
            a.FEEDS["fx 1d"]["symbols"], 34, {}, {}, lambda _: False
        ),
        strategy=dict(winner=dict(policy="fade", hold=4)),
    )
    for i in [1, 2]:
        paper.register(db, i, "fx 1d", frozen, dict(win=True), now)
    assert len(records.status(db)["paper"]) == 1
    paper.settle(db, now + timedelta(days=170), lambda *_: pytest.fail("too early"))
    assert records.status(db)["paper"][0]["status"] == "locked"
    paper.settle(db, now + timedelta(days=220), a.source)
    assert records.status(db)["paper"][0]["status"] == "closed"
    paper.settle(db, now + timedelta(days=225), lambda *_: pytest.fail("second read"))
    paper.register(db, 3, "fx 1d", frozen, dict(win=True), now + timedelta(days=230))
    db.execute("UPDATE paper SET checksum='changed' WHERE trial=3")
    paper.settle(db, now + timedelta(days=500), lambda *_: pytest.fail("changed plan"))
    assert (
        json.loads(records.status(db)["paper"][0]["result"])["status"] == "unavailable"
    )


def test_simple_control_is_fixed_delayed_and_separate(db):
    from experiments.autonomy_baseline import generate, paired

    panel = generate(4001, 0.52)
    recipe = explore.propose(panel.names, 5001, {}, {}, lambda _: False)
    control = records.follow_control(panel, recipe)
    assert control["status"] == "post hoc"
    assert control["net"]["returns"]["5"] > 0
    changed = dict(recipe, terms=[[s, "volatility", 24] for s, _, _ in recipe["terms"]])
    assert records.follow_control(panel, changed) == control
    assert paired(panel, recipe)["simple"] > 0
    panel.values[panel.split + 10] = np.nan
    panel.values[panel.split + 8] = [0.01, 0.01, -0.01, -0.01]
    assert records.follow_control(panel, recipe)["status"] == "unavailable"
    ident = a.cycle(db, 50)
    rec = records.evidence(db, ident)
    assert rec["simple_control"]["hold"] == 1
    assert "simple_control" not in rec["coaching"]
    assert "Exact match" in a.reproduce(db, ident)
