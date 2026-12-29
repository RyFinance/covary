"""Causal boundaries, versioning, failed trials and exchange grid coverage."""

from contextlib import closing
from datetime import datetime, timedelta

import numpy as np
import pytest

from discovery_engine import equations as eq
from experiments.cross_market import synthetic
from triptych import autonomy as a, links, history_depth as depth, markets, mcp_server
from triptych.panel import Panel, parse
from verification.equation_audit import forecast_checks


def test_future_poison_and_regime():
    panel = synthetic("regime", 77001)
    plan = links.fit(panel, 77001, [])
    assert set(m["region"] for m in plan["tests"]) == {"quiet", "active", "all"}
    assert any(isinstance(m["tree"], list) for m in plan["tests"])
    assert len(plan["selected"]) >= 2
    assert sum(m["weight"] for m in plan["selected"]) == pytest.approx(1)
    assert all(
        abs(v) < 0.7
        for r in plan["correlations"]
        if r["index"] in [m["index"] for m in plan["selected"]]
        for v in r["r"]
    )
    panel.raw[1600:] = np.nan
    panel.external[1600:] = np.nan
    assert links.fit(panel, 77001, []) == plan


def test_expression_is_causal_and_stops_across_sessions():
    t = synthetic("product", 77002)
    tree = ["-", ["lag", "X", 2], ["mean", ["*", "X", "Y"], 5]]
    old = eq.evaluate(tree, eq.history(t))
    t.external[500:] = 100
    np.testing.assert_array_equal(eq.evaluate(tree, eq.history(t))[:500], old[:500])
    t.external[23] = np.nan
    assert np.isnan(eq.evaluate(tree, eq.history(t))[24])
    with pytest.raises(ValueError):
        eq.evaluate(["arbitrary", "X", "Z"], eq.history(t))


def test_grid_keeps_missing_dates_excludes_shared_tickers_and_lags_fx():
    p = synthetic("noise", 97)
    target = Panel(p.times, p.assets, p.raw)
    drivers = Panel(
        p.times[:20] + p.times[21:], ["X", "A", "Y"], np.delete(p.external, 20, axis=0)
    )
    frame = eq.join(target, drivers, 1)
    assert frame.drivers == ["X", "Y"]
    f = frame.block(12, 500)
    assert np.isnan(f.external[0]).all() and np.isnan(f.external[9]).all()
    np.testing.assert_array_equal(f.external[1], p.external[12, [0, 2]])
    with pytest.raises(ValueError, match="distinct"):
        eq.join(target, target)


def test_cost_threshold_and_sign_neutrality():
    p = synthetic("noise", 80).block(0, 5)
    model = dict(pair=["A", "D"], round_trip=0.001)
    w = eq.orders(p, model, np.array([np.nan, -0.0002, 0.001, 0.002, -0.01]))
    assert not w[:3].any()
    np.testing.assert_array_equal(w[:, 0], [0, 0, 0, 0.5, -0.5])
    assert np.allclose(w.sum(axis=1), 0) and (abs(w).sum(axis=1) <= 1).all()


@pytest.mark.parametrize("case", ["linear", "noise", "shared", "break"])
def test_adversarial_replay(case):
    p = synthetic(case, 77003)
    plan = links.fit(p, 77003, [])
    out = links.replay(p, plan, 1)
    assert (out["verdict"] == "research lead") == (case == "linear")
    assert len(forecast_checks(plan, p.block(1600, None), 1)) == 3
    if case == "linear":
        assert len(out["placebo_means"]) == 19
        assert out["placebo_at_least"] == 0
    a.pack(out)


def fixture_input(feed):
    opts = a.FEEDS[feed]
    times = [
        markets.stamp(
            datetime.fromisoformat("2026-11-12T14:30Z") + timedelta(minutes=i)
        )
        for i in range(1250)
    ]
    rng = np.random.default_rng(len(opts["symbols"]))
    prices = {
        s: dict(zip(times, 100 * np.cumprod(1 + rng.normal(0, 0.01, len(times)))))
        for s in opts["symbols"]
    }
    return markets.assemble(opts, prices, times, "fixture", "fixture", times[-1])


def test_persistence_and_mcp(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    with closing(a.connect(tmp_path)) as db:
        for feed in ("index 1m", "stocks 1m"):
            a.store_panel(db, feed, fixture_input(feed))
        k = links.cycle(db, "stocks 1m", seed=77004)
        assert "Exact match" in links.reproduce(db, k)
        assert links.total(db)["errors"] == 0
        assert len(links.coverage(db)) == 2
        assert links.log(db, search="stocks C1")[0]["id"] == k
        assert mcp_server.cross_market_log(before=1) == []
        assert mcp_server.cross_market_evidence(k)["development"]["version"] == 2
        assert mcp_server.discovery_status()["cross_market"]["studies"] == 1
        db.execute("UPDATE links SET checksum='broken'")
        with pytest.raises(ValueError, match="Changed"):
            links.reproduce(db, k)


def test_frozen_before_failed_replay(monkeypatch, tmp_path):
    with closing(a.connect(tmp_path)) as db:
        for feed in ("index 1m", "stocks 1m"):
            a.store_panel(db, feed, fixture_input(feed))

        def fail(panel, plan, ident):
            assert links.evidence(db, ident)["phase"] == "frozen"
            raise RuntimeError("failed after freeze")

        monkeypatch.setattr(links, "replay", fail)
        k = links.cycle(db, "index 1m", seed=77004)
        r = links.evidence(db, k)
        assert r["phase"] == "failed" and r["problem"] == "failed after freeze"
        assert r["forecasts"] and "audit" not in r


def test_join_rejects_revisions_and_preserves_gaps():
    opts = a.FEEDS["index 1m"]
    days = [f"2026-12-23T14:{i:02}Z" for i in range(30, 54)]

    def data(ts):
        values = {
            name: {s: float(days.index(s) + 1) for s in ts} for name in opts["symbols"]
        }
        return markets.assemble(opts, values, ts, "fixture", "fixture", ts[-1])

    old = data(days[:16])
    current = data(days[8:12] + days[13:])
    result = depth.combine(old, current)
    p = parse(result)
    assert len(p.times) == 23 and np.isnan(p.values[11:13]).all()
    with pytest.raises(ValueError, match="overlap"):
        depth.combine(old, data(days[16:]))
    revised = data(days[8:])
    from dataclasses import replace

    revised = replace(revised, raw=revised.raw.replace(b",9.0,", b",19.0,"))
    with pytest.raises(ValueError, match="revised"):
        depth.combine(old, revised)


def test_scoped_provider_meter_and_storage(tmp_path, monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    responses = iter([b"bad", b"[]", b"[]"])

    def opening(req, timeout):
        return BytesIO(next(responses))

    monkeypatch.setattr(
        markets, "build_opener", lambda *_: SimpleNamespace(open=opening)
    )
    monkeypatch.setattr(markets.time, "sleep", lambda *_: None)
    with markets.traffic() as counter:
        markets.request("lse", "placeholder", "ABC", "2026-01-01", "2026-02-01")
    markets.request("lse", "placeholder", "ABC", "2026-01-01", "2026-02-01")
    assert counter == dict(requests=2, body_bytes=5)
    with closing(a.connect(tmp_path)) as db:

        def fail(*_):
            raise ValueError("data unavailable")

        monkeypatch.setattr(markets, "fetch", fail)
        a.refresh(db)
        assert links.volume(db)["refreshes"] == 1
        assert links.volume(db)["saved_bytes"] == 0


def test_automatic_extension_keeps_original_snapshot(tmp_path, monkeypatch):
    feed = "index 1m"
    dates = list(
        markets.slots(
            "stocks",
            datetime.fromisoformat("2026-12-08T14:30Z"),
            datetime.fromisoformat("2026-12-17T21:00Z"),
            timedelta(minutes=1),
        )
    )
    days = list(map(markets.stamp, dates))

    def data(ts):
        opts = a.FEEDS[feed]
        prices = {
            n: {s: 100 + i % 120 for i, s in enumerate(days) if s in ts}
            for n in opts["symbols"]
        }
        return markets.assemble(
            opts, prices, sorted(ts), "fixture", "fixture", days[-1]
        )

    with closing(a.connect(tmp_path)) as db:
        original = data(set(days[1200:]))
        a.store_panel(db, feed, original)
        monkeypatch.setattr(depth, "extend", lambda *_: data(set(days[:1500])))
        assert a.deepen(db, feed, lambda _: None)
        current = links.coverage(db)[0]
        assert current["bars"] == len(days)
        assert current["quotes"] == len(days) * 4
        assert current["usable"] == (len(days) - current["sessions"]) * 4
        assert a.snapshot(db, original.source["sha256"]).raw == original.raw


def test_control_selection_does_not_see_replay(tmp_path):
    with closing(a.connect(tmp_path)) as db:
        for feed in ("index 1m", "stocks 1m"):
            a.store_panel(db, feed, fixture_input(feed))
        first = links.cycle(db, "stocks 1m", seed=901)
        twin = tmp_path / "unchanged"
        twin.mkdir()
        with closing(a.connect(twin)) as other:
            db.backup(other)
            second = links.cycle(other, "stocks 1m", seed=901)
            expected = links.evidence(other, second)
        db.execute(
            "UPDATE links SET verdict='research lead',result=? WHERE id=?",
            (a.pack({"pretend": True}), first),
        )
        second = links.cycle(db, "stocks 1m", seed=901)
        repeated = links.evidence(db, second)
        assert repeated["checksum"] == expected["checksum"]
        assert repeated["parent"] == expected["parent"]
        assert repeated["audit"] == expected["audit"]
