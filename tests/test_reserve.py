from contextlib import closing
from datetime import datetime, timedelta, timezone

import exchange_calendars as xc
import numpy as np
import pytest

from discovery_engine import calibration, allocation
from experiments.liquid_challenge import world
from triptych import annual, autonomy as a, links, reserve
from triptych.panel import digest
from verification import allocation_audit, family


def test_holm_monotone_with_all_missing_slots_retained():
    raw = [0.0005, 0.0001, 0.003, 0.003] + 28 * [1.0]
    adjusted = family.holm(raw)
    assert adjusted[:4] == pytest.approx([0.0155, 0.0032, 0.09, 0.09])
    assert adjusted[4:] == [1.0] * 28
    for ps in (raw[1:], raw + [1.0], [np.nan] * 32, [-0.1] * 32):
        with pytest.raises(ValueError):
            family.holm(ps)
    assert family.grouped(np.ones(80))["p"] == 1
    assert family.grouped(np.arange(79))["p"] == 1
    negative = family.grouped(-np.arange(240) - 1000)
    assert not family.assess([negative] * 32)[0]["screen"]


def test_calibration_separate_from_replay():
    f = world("volume", 98000)
    plan = links.fit(f, 98000, [], 4)
    original = reserve.train(f, plan, False)
    assert any(m["scale"] > 0 for m in original["models"])
    later = calibration.evaluate(f.block(1600, None), original["models"])
    for r in later:
        assert r["lift"] == pytest.approx(
            r["alignment"] * r["scale"] - r["penalty"] * r["scale"] ** 2
        )
    f.raw[1600:] = np.nan
    assert reserve.train(f, plan, False) == original
    for r in calibration.evaluate(f.block(1600, None), original["models"]):
        assert r["test"]["p"] == 1 and r["lift"] is None


def panel():
    f = world("noise", 98100).block(0, 400)
    f.tape[:, :, :5] = [100, 100, 101, 99, 1e7]
    return f


def test_self_financing_entry_drift_exit():
    f = panel()
    f.raw[:] = 0.0
    f.raw[63] = 0.10
    f.raw[64, 0] = 0.12
    # Signal day 62. A jump at the execution close is missed.
    y, r = allocation.simulate(f, allocation.HOLD, 0)
    assert y[0] == 0 and np.expm1(y[1]) == pytest.approx(0.02)
    assert r["net"] == pytest.approx(0.02) and r["trades"] == 12
    _, cost = allocation.simulate(f, allocation.HOLD, 20)
    assert 1 + cost["net"] == pytest.approx(1.02 * 0.998 / 1.002)
    assert cost["fees"] > 0
    assert allocation.simulate(f, allocation.HOLD, 0, delay=2)[1][
        "net"
    ] == pytest.approx(0.0)


def test_allocation_limits_and_no_future_inputs():
    f = panel()
    original = allocation.select(f)
    assert len(original["attempts"]) == 16
    for trial in original["attempts"]:
        w = allocation.targets(f.raw[:63], trial["policy"]["rule"])
        assert np.all(w >= 0) and w.sum() <= 1 + 1e-12
    rule = original["choice"]
    path, _ = allocation.simulate(f, rule)
    f.raw[320:] = -0.05
    other, _ = allocation.simulate(f, rule)
    np.testing.assert_array_equal(path[:257], other[:257])
    f.tape[:, :, 4] = 1.0
    with pytest.raises(ValueError, match="volume"):
        allocation.simulate(f, allocation.HOLD)
    assert allocation_audit.audit(f, rule)["status"] == "unproven"
    f.raw[160] = np.nan
    assert allocation.select(f)["choice"] is None


def test_family_single_close_and_late_observations(tmp_path, monkeypatch):
    now = datetime(2024, 12, 30, tzinfo=timezone.utc)
    f = world("linear", 98001)
    plan = links.fit(f, 23, [], 4)
    with closing(a.connect(tmp_path)) as db:
        for i in range(8):
            annual.register(
                db, dict(id=i + 1, target=f"{i} 1d", driver="drv 1d"), plan, f, now
            )
        monkeypatch.setattr(links, "frame", lambda *_: f)
        monkeypatch.setattr(links, "evidence", lambda *_: dict(development=plan))
        with pytest.raises(ValueError, match="window"):
            reserve.register(db, now + timedelta(days=1))
        reserve.register(db, now)
        with pytest.raises(ValueError, match="already"):
            reserve.register(db, now)
        dates = xc.get_calendar("XNYS").sessions_in_range("2024-12-31", "2025-12-30")
        for j, d in enumerate(dates):
            for feed, names, q in (
                ("drv 1d", f.drivers, f.driver_tape),
                ("0 1d", f.assets, f.tape),
                ("1 1d", f.assets, f.tape),
            ):
                bars = {
                    s: {
                        d.date().isoformat(): [
                            float(z) if np.isfinite(z) else None for z in q[j, i]
                        ]
                    }
                    for i, s in enumerate(names)
                }
                observed = d.to_pydatetime().replace(tzinfo=timezone.utc) + timedelta(
                    days=2 if feed == "1 1d" and j == 1 else 1
                )
                annual.record(db, feed, bars, observed)
        reserve.settle(db, now + timedelta(days=368))
        assert reserve.status(db)["result"] is None
        reserve.settle(db, now + timedelta(days=369))
        original = reserve.status(db)
        rows = original["result"]["results"]
        assert len(rows) == 8 and "forecasts" in rows[0]
        assert rows[1]["error"] == "Late first observation"
        assert all(t["adjusted"] == 1 for r in rows[1:] for t in r["screens"])
        db.execute("DELETE FROM vintages")
        reserve.settle(db, now + timedelta(days=420))
        assert reserve.status(db) == original


def test_contract_mismatch(tmp_path):
    with closing(a.connect(tmp_path)) as db:
        db.execute(
            "INSERT INTO reserve_family VALUES(1,'2020','2021','2019',?,?,'sealed',NULL)",
            (a.pack({}), digest(b"bad")),
        )
        reserve.settle(db, datetime.now(timezone.utc))
        assert reserve.status(db)["result"]["status"] == "unavailable"


def test_retrospective_family_keeps_unused_slots_and_never_queries_future(tmp_path):
    from triptych import pilot

    training = dict(models=[], allocation=dict(choice=None))
    members = [dict(id=i, training=training) for i in range(8)]
    blob = a.pack(dict(members=members))
    with closing(a.connect(tmp_path)) as db:
        db.execute(
            "INSERT INTO reserve_family VALUES(1,'2025','2026','2024',?,?,'sealed',NULL)",
            (blob, digest(blob)),
        )
        assert pilot.summary(db) == {}
        for i in range(8):
            data = a.pack(training)
            replay = a.pack(
                dict(forecasts=[], allocation=dict(test=dict(p=0.001, positive=True)))
            )
            db.execute(
                "INSERT INTO reserve_history VALUES(?,?,?,?,?,?)",
                (i, str(i), "sha", data, digest(data), replay),
            )
        queries = []
        db.set_trace_callback(queries.append)
        report = pilot.summary(db)
        assert report[0]["allocation"]["adjusted"] == pytest.approx(0.032)
        assert all(x["adjusted"] == 1 for x in report[0]["forecasts"])
        assert not any("vintages" in q or "result" in q for q in queries)
        assert reserve.status(db)["result"] is None
