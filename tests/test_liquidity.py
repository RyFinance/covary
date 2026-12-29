from datetime import datetime, timedelta, timezone
from contextlib import closing

import numpy as np
import pytest
import exchange_calendars as xc

from experiments.liquid_challenge import world, evaluate
from triptych import autonomy as a, annual, liquidity as l, links, markets
from discovery_engine import equations as eq
from verification import execution


def test_captured_fields_and_entitlements(tmp_path, monkeypatch):
    t = "2026-12-23T20:55Z"
    bar = dict(o=99, h=101, l=98, v=200, n=8, vw=99.5)
    with l.capture() as data:
        l.observe("SPY", t, bar, 100, False)
        l.observe("DIA", t, dict(bar, v=-1), 100, False)
    assert set(data) == {"SPY"}
    assert data["SPY"][t][5:7] == [8, 99.5]
    replies = []
    monkeypatch.setattr(markets, "credential", lambda *_: "placeholder")

    def fake(provider, key, symbol, start, end, interval):
        replies.append(symbol)
        return {
            "results": [
                {"bid_price": 99.9, "ask_price": 100.1, "sip_timestamp": end - 1}
            ]
        }

    monkeypatch.setattr(markets, "request", fake)
    with closing(a.connect(tmp_path)) as db:
        for _ in range(2):
            l.sample_quotes(db, "index 5m", data)
        assert replies == ["SPY"]
        assert data["SPY"][t][-2:] == [99.9, 100.1]


def test_v4_training_cannot_observe_future():
    f = world("linear", 96000)
    p = links.fit(f, 333, [], 4)
    assert p["attempted"] == len(p["tests"]) + p["challenger"]["attempted"]
    assert all(t["round_trip"] == 0.001 for t in p["tests"])
    assert any("volume" in eq.formula(t["tree"]) for t in p["tests"])
    f.external[1600:] = np.nan
    f.raw[1600:] = -0.9
    f.tape[1600:] = np.nan
    f.driver_tape[1600:] = 1e6
    assert links.fit(f, 333, [], 4) == p


def test_new_operators_ignore_future_and_holes():
    f = world("volume", 96001)
    for op in ("shock", "rank", "decay", "change", "balance", "correlation"):
        tree = [op, "X", "Y" if op in ("balance", "correlation") else 5]
        before = eq.evaluate(tree, eq.history(f))
        copy = f.block(0, None)
        copy.external[100:] = np.nan
        after = eq.evaluate(tree, eq.history(copy))
        np.testing.assert_array_equal(before[:100], after[:100])
        assert not np.isfinite(after[100:]).any()


def test_size_pressure_day_boundary_and_delayed_execution():
    panel = world("linear", 96002).block(0, 10)
    panel.tape[:, :, :5] = [100, 100, 100, 100, 20000]
    panel.tape[:, :, 7:] = [99.995, 100.005]
    panel.raw[:] = 0
    weights = np.zeros_like(panel.raw)
    weights[0, :2] = [0.5, -0.5]
    panel.raw[1, 0] = 0.9
    result = execution.scenarios(panel, weights)
    assert result["quoted"] == 4
    assert -0.001 < result["sizes"][0]["net"] < 0
    assert result["sizes"][1]["net"] is None
    panel.raw[2, 0] = 0.05
    assert execution.scenarios(panel, weights)["sizes"][0]["net"] > 0
    panel.tape[1, 0] = np.nan
    assert execution.scenarios(panel, weights)["status"] == "missing execution bar"


def test_annual_capture_and_once_only(tmp_path):
    now = datetime(2024, 12, 30, tzinfo=timezone.utc)
    f = world("linear", 96001)
    plan = links.fit(f, 96001, [], 4)
    row = dict(id=1, target="one 1d", driver="two 1d")
    with closing(a.connect(tmp_path)) as db:
        for i in (1, 2):
            annual.register(db, dict(row, id=i), plan, f, now)
        assert len(annual.status(db)) == 1
        sessions = xc.get_calendar("XNYS").sessions_in_range("2024-12-31", "2025-12-30")
        for j, day in enumerate(sessions):
            for feed, names, q in [
                (row["target"], f.assets, f.tape),
                (row["driver"], f.drivers, f.driver_tape),
            ]:
                date = day.date().isoformat()
                sample = {
                    name: {
                        date: [float(v) if np.isfinite(v) else None for v in q[j, i]]
                    }
                    for i, name in enumerate(names)
                }
                observed = day.to_pydatetime().replace(tzinfo=timezone.utc) + timedelta(
                    days=1
                )
                annual.record(db, feed, sample, observed)
                annual.record(
                    db,
                    feed,
                    {names[0]: {date: [None] * 9}},
                    observed + timedelta(days=1),
                )
        annual.settle(db, now + timedelta(days=365))
        assert annual.status(db)[0]["result"] is None
        annual.settle(db, now + timedelta(days=372))
        rec = annual.status(db)[0]
        assert rec["result"]["status"] == "evaluated"
        db.execute("DELETE FROM vintages")
        annual.settle(db, now + timedelta(days=400))
        assert annual.status(db)[0] == rec


def test_tampered_contract_blocks_scoring(tmp_path):
    now = datetime(2025, 1, 1, tzinfo=timezone.utc)
    f = world("linear", 96001)
    with closing(a.connect(tmp_path)) as db:
        annual.register(
            db,
            dict(id=5, target="one 1d", driver="two 1d"),
            links.fit(f, 96002, [], 4),
            f,
            now,
        )
        db.execute("UPDATE cohorts SET checksum='changed'")
        annual.settle(db, now + timedelta(days=400))
        assert annual.status(db)[0]["result"] == dict(
            status="unavailable", reason="Contract changed"
        )


@pytest.mark.parametrize("case", ["noise", "linear", "volume", "break"])
def test_paired_harness_uses_realistic_tape_for_both_new_arms(case):
    for version in (3, 4):
        r = evaluate(world(case, 96001), 96001, version)
        if case in ("linear", "volume"):
            assert r["development"]
            assert r["execution"]["status"] == "scenario"
        else:
            assert r["verdict"] != "research lead"


def test_failed_request_cannot_consume_first_daily_vintage(tmp_path, monkeypatch):
    from triptych import research_records

    def fail(*_):
        liquidity_bar = dict(open=1, high=2, low=1, volume=5)
        l.observe("XLK", "2026-12-23", liquidity_bar, 2, True)
        raise ValueError("second symbol unavailable")

    monkeypatch.setattr(markets, "fetch", fail)
    monkeypatch.setattr(
        annual, "record", lambda *_: pytest.fail("stored partial response")
    )
    with closing(a.connect(tmp_path)) as db:
        a.refresh(db)
        assert "second symbol" in research_records.status(db)["feeds"][0]["error"]
        for table in ["cohorts", "quote_access", "tape"]:
            db.execute(f"DROP TABLE {table}")
        old = research_records.status(db)
        assert old["annual"] == old["quote_access"] == old["liquidity"] == []


def test_denied_quote_access_backs_off(tmp_path, monkeypatch):
    requests = []

    def denied(*args):
        requests.append(args[2])
        raise ValueError("access denied")

    monkeypatch.setattr(markets, "credential", lambda *_: "placeholder")
    monkeypatch.setattr(markets, "request", denied)
    with closing(a.connect(tmp_path)) as db:
        for _ in range(2):
            l.sample_quotes(db, "index 5m", {"SPY": {"2026-12-23T20:55Z": [100]}})
        row = db.execute("SELECT * FROM quote_access").fetchone()
        assert requests == ["SPY"]
        assert datetime.fromisoformat(row["next"]) - datetime.fromisoformat(
            row["at"]
        ) == timedelta(days=30)


def test_read_only_screen_detail_tracks_actual_grouped_rule():
    from verification import stress

    sample = np.repeat(np.arange(8.0) + 2, 10)
    for index in (1, 166, 496):
        test = stress.contrast(sample, index)
        detail = links.screen_detail(test, index)
        assert (detail["observed_t"] > detail["required_t"]) == (test["lower"] > 0)
    short = links.screen_detail(stress.contrast(sample[:-1], 1), 1)
    assert short["observed_t"] is None and short["status"] == "too few days"
