"""Synthetic bars only. Offline fixtures exercise the same native download path."""

from datetime import datetime, timedelta, timezone
from contextlib import closing
import json
import numpy as np
import pytest

import discovery_engine
from triptych import markets, instances as jobs, mcp_server
from triptych.panel import Input, parse
from triptych.run import replay
import verification

NOW = datetime(2026, 12, 27, 12, 8, 40, tzinfo=timezone.utc)
OPTS = dict(
    asset="crypto",
    provider="massive",
    symbols="BTC/USD ETH/USD SOL/USD",
    interval="5m",
    days=3,
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(markets, "now", lambda: NOW)
    monkeypatch.setattr(markets, "credential", lambda _: "not-a-real-key")
    monkeypatch.setattr(markets.time, "sleep", lambda _: None)
    monkeypatch.setattr(markets, "build_opener", lambda *_: pytest.fail("network"))
    monkeypatch.setattr(markets, "request", quote)


def quote(provider, key, symbol, a, b, interval):
    assert key == "not-a-real-key"
    step = markets.INTERVALS[interval] * 60_000
    # Return the unfinished bar too. Lose a timestamp across every symbol.
    rows = [
        dict(t=t, c=100 + (t // step) % 17)
        for i, t in enumerate(range(a, b + step + 1, step))
        if i != 100 and (symbol != "X:ETHUSD" or i != 120)
    ]
    return dict(ticker=symbol, status="DELAYED", results=rows)


@pytest.mark.parametrize("interval,days", [("1m", 1), ("5m", 3), ("15m", 10)])
def test_exclusive_shared_cutoff_and_missing_bars(interval, days):
    data = markets.fetch(dict(OPTS, interval=interval, days=days))
    assert "not-a-real-key" not in str(data.source)
    panel = parse(data)
    mins = markets.INTERVALS[interval]
    assert len(panel.times) == days * 1440 // mins - 1
    assert (
        datetime.fromisoformat(panel.times[-1]) + timedelta(minutes=mins)
        == datetime.fromisoformat(data.source["requested_end"])
        <= NOW - timedelta(minutes=1)
    )
    assert panel.summary()["missing"] == [2, 4, 2]
    assert np.isnan(panel.values[99:101]).all()
    assert np.isfinite(panel.values[101]).all()


def test_session_calendar_and_gap_masks():
    step = timedelta(minutes=15)
    sessions = list(
        markets.slots("stocks", datetime(2026, 12, 23, tzinfo=timezone.utc), NOW, step)
    )
    assert len(sessions) == 26 + 14
    assert markets.stamp(sessions[-1]) == "2026-12-24T17:45Z"
    assert (
        next(
            markets.slots(
                "stocks", datetime(2026, 7, 6, tzinfo=timezone.utc), NOW, step
            )
        ).hour
        == 13
    )
    raw = (
        "date,A,B,C\n" + "".join(f"{markets.stamp(t)},1,2,3\n" for t in sessions)
    ).encode()
    p = parse(Input(raw, "prices", "historical", {"market": {"interval": "15m"}}))
    assert np.isnan(p.values[25]).all() and np.isfinite(p.values[26]).all()
    assert p.summary()["missing"] == [1] * 3
    sunday = NOW.replace(hour=21, minute=0, second=0)
    assert (
        next(markets.slots("fx", sunday, sunday + timedelta(hours=3), step)).hour == 22
    )


@pytest.mark.parametrize("iv,days", [("2m", 5), ("15m", 451), ("5m", True), ("1m", -1)])
def test_invalid_windows(iv, days):
    with pytest.raises(ValueError):
        markets.spec(dict(OPTS, interval=iv, days=days))


def test_lse_pagination(monkeypatch):
    calls = []

    def page(provider, key, ticker, start, end, interval):
        a, b = map(datetime.fromisoformat, (start, end))
        calls.append((ticker, a))
        return [
            dict(symbol=ticker, ts=str(a + timedelta(minutes=i)), close=40 + i % 13)
            for i in range(min(5000, int((b - a).total_seconds() / 60)))
        ]

    monkeypatch.setattr(markets, "request", page)
    data = markets.fetch(dict(OPTS, provider="lse", interval="1m", days=4))
    assert len(calls) == 6 and calls[1][1] - calls[0][1] == timedelta(minutes=5000)
    assert len(parse(data).times) == 5759


def test_massive_next_page_rebuild(monkeypatch):
    calls = []

    def page(*args):
        result = quote(*args)
        assert isinstance(args[3], int)
        if args[2] not in calls:
            calls.append(args[2])
            result["results"] = result["results"][:50]
            result["next_url"] = "https://untrusted.invalid"
        return result

    monkeypatch.setattr(markets, "request", page)
    assert len(parse(markets.fetch(OPTS)).times) == 863
    assert len(calls) == 3


@pytest.mark.parametrize("fault", ["duplicate", "offset", "badprice", "ticker"])
def test_corrupt_pages(monkeypatch, fault):
    def invalid(*args):
        result = quote(*args)
        bars = result["results"]
        if fault == "duplicate":
            bars[1] = bars[0]
        if fault == "offset":
            bars[0]["t"] += 1000
        if fault == "badprice":
            bars[0]["c"] = float("inf")
        if fault == "ticker":
            result["ticker"] = "other"
        return result

    monkeypatch.setattr(markets, "request", invalid)
    with pytest.raises(ValueError):
        markets.fetch(OPTS)


def test_instrumentation_and_boundary():
    p = parse(markets.fetch(OPTS))
    rows = []
    report = discovery_engine.discover(*p.block(), observe=rows.append)
    assert report == discovery_engine.discover(*p.block())
    assert len(rows) * 8 == rows[-1]["done"] == report["attempted"]
    for key in ("eligible", "stable", "binary_pass", "qualifying", "fit_failures"):
        assert sum(d[key] for d in rows) == report[key]
    assert all(len(d["variants"]) == 8 for d in rows)
    plan = verification.freeze(
        report, *p.block(), provenance=dict(kind="historical", source="test")
    )
    e = verification.evaluate(plan, *p.block(later=True))
    assert "Intraday" in e["limitations"][-1]
    _, names, x = p.block(later=True)
    with pytest.raises(ValueError):
        verification.evaluate(plan, ["2090-01-01"], names, x[:1])
    with pytest.raises(ValueError):
        verification._dates(["2090-01-01", "2090-01-02T00:00Z"])
    prospective = dict.fromkeys(
        (
            "source",
            "custodian",
            "calendar_policy",
            "availability",
            "universe",
            "search_history",
            "vintage",
            "registration_reference",
        ),
        "example",
    )
    plan = verification.freeze(
        report, *p.block(), provenance=dict(prospective, kind="prospective")
    )
    with pytest.raises(ValueError):
        verification.register(plan, ["2090-01-01T01:00Z"], ledger=None)


def test_worker_controls_mcp_and_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    assert mcp_server.instance_status() == []
    with closing(jobs.database(tmp_path)) as db:
        stopped = jobs.create(db, OPTS)
        jobs.control(db, stopped, "stop")
        jobs.Worker(db, stopped, tmp_path).work()
        assert jobs.instances(db)[0]["stage"] == "stopped"
        worker = jobs.create(db, OPTS)
        jobs.Worker(db, worker, tmp_path).work()
        w = mcp_server.instance_status()[0]
        assert w["stage"] == "complete" and w["total"] == w["done"] > 0
        assert mcp_server.recent_tests(worker)[0]["done"] == w["done"]
        assert mcp_server.instance_log(worker)[0]["run"] == w["run"]
        assert mcp_server.list_runs()[0]["key"] == w["run"]
        assert len(mcp_server.market_window(w["run"], 3)["points"]) == 3
        evidence = mcp_server.run_evidence(w["run"])
        assert evidence["evaluation"][
            "mode"
        ] == "diagnostic" and "not-a-real-key" not in json.dumps(evidence)
        replay(tmp_path / w["run"], lambda _: None)
        with pytest.raises(FileNotFoundError):
            mcp_server.run_evidence("../")
        failed = jobs.create(db, dict(OPTS, days=1))
        jobs.Worker(db, failed, tmp_path).work()
        assert jobs.instances(db)[0]["stage"] == "failed"
        assert len(mcp_server.list_runs()) == 1


def test_post_hoc_study_tied_to_exact_original():
    from triptych.report import intraday_study
    from triptych.panel import DATA

    study = json.loads((DATA / "intraday.study.json").read_bytes())
    m = dict(kind="historical", sha256={"input.csv": study["original_input"]})
    e = dict(
        plan_id=study["original_plan"],
        verdicts=[dict(counts=study["original_later"]["all"]["counts"])],
    )
    assert intraday_study(m, e) == study
    assert intraday_study(dict(m, kind="simulation"), e) is None
    assert intraday_study(m, dict(e, plan_id="another")) is None
    assert intraday_study(m, dict(e, verdicts=[])) is None
    assert intraday_study(dict(m, sha256={"input.csv": "other"}), e) is None


def test_native_workstation(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from triptych import desktop

    app = desktop.QApplication.instance() or desktop.QApplication([])
    monkeypatch.setattr(jobs, "ROOT", tmp_path)
    connect = jobs.database
    monkeypatch.setattr(jobs, "database", lambda: connect(tmp_path))
    with closing(connect(tmp_path)) as db:
        worker = jobs.create(db, OPTS)
        jobs.Worker(db, worker, tmp_path).work()
        key = jobs.instances(db)[0]["run"]
    w = desktop.Workstation()
    try:
        w.show()
        app.processEvents()
        assert w.run_id == key and w.tests.columnCount() == 6
        assert w.tests.rowCount() == 10
        w.scope.setCurrentIndex(w.scope.findData("same"))
        assert sum(not w.tests.isRowHidden(i) for i in range(10)) == 1
        w.select(None, key)
        assert w.stages.rowCount() == 6
        w.select(worker)
        assert w.tests.rowCount() == 10 and w.instrument.count() == 3
        w.filter.setText("unavailable")
        assert w.saved.item(0).isHidden()
        w.filter.setText("BTC/USD")
        assert not w.saved.item(0).isHidden()
        setup = desktop.Setup(w)
        next(
            b for b in setup.intervals.buttons() if b.property("interval") == "sweep"
        ).click()
        setup.submit()
        assert [s["interval"] for s in setup.jobs] == ["1m", "5m", "15m"]
        assert [s["days"] for s in setup.jobs] == [12, 60, 180]
    finally:
        w.timer.stop()
        w.close()
        w.db.close()


def test_recurring_worker_skips_unchanged_input(tmp_path, monkeypatch):
    with closing(jobs.database(tmp_path)) as db:
        key = jobs.create(db, OPTS, 15)
        worker = jobs.Worker(db, key, tmp_path)
        worker.record("queued", "test")
        tick = iter(range(0, 5000, 1000))
        monkeypatch.setattr(jobs.time, "monotonic", lambda: next(tick, 10000))
        original = worker.record

        def stop_after_skip(stage, message, run_id=None):
            original(stage, message, run_id)
            if stage == "unchanged":
                jobs.control(db, key, "stop")

        monkeypatch.setattr(worker, "record", stop_after_skip)
        monkeypatch.setattr(
            worker,
            "observe",
            lambda detail: worker.pending.append((jobs.utc(), detail)),
        )
        worker.work()
        assert len(list(tmp_path.glob("instance-*"))) == 1
        assert jobs.instances(db)[0]["stage"] == "stopped"
        assert any(r["stage"] == "unchanged" for r in jobs.recent(db, key, events=True))
        assert not jobs.recent(db, key, cycle=2)
