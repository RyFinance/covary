from contextlib import closing
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from triptych import autonomy, brief, mcp_server
from verification import economics


def sample(bars):
    rng = np.random.default_rng(221)
    times = []
    for i in range(90):
        day = str(date(2026, 1, 1) + timedelta(days=i))
        times.extend(
            [day] if bars == 1 else [f"{day}T10:{j:02d}:00" for j in range(bars)]
        )
    shape = (len(times), 4)
    return (
        times,
        rng.normal(0, 0.004, shape),
        rng.normal(size=shape),
        {"policy": "fade", "hold": 4},
    )


@pytest.mark.parametrize("bars", [1, 10])
def test_chart_reproduces_frozen_rule_and_benchmark(bars):
    _times, _raw, _features, pick = data = sample(bars)
    result = economics.evaluate({"winner": pick}, *data[:3])
    for cost in economics.COSTS:
        chart = brief.replay(data, cost)
        assert len(chart["dates"]) == len(chart["rule"]) == 90
        assert chart["rule"][-1] == pytest.approx(result["net"]["returns"][str(cost)])
        assert chart["benchmark"][-1] == pytest.approx(
            result["control"]["returns"][str(cost)]
        )
        assert brief.replay(data, cost, 2)["rule"][-1] == pytest.approx(
            result["delayed"]["returns"][str(cost)]
        )
    assert brief.replay(data, 2)["drawdown"] == pytest.approx(result["net"]["drawdown"])
    with pytest.raises(ValueError):
        brief.replay(data, delay=0)


def test_higher_cost_keeps_history_and_only_offsets_rebalance():
    times, raw, z, pick = data = sample(1)
    gate = brief.challenge(data)
    assert len(gate["starts"]) == 4
    for i, row in enumerate(gate["starts"]):
        assert row["20"] == pytest.approx(
            brief.replay((times[i:], raw[i:], z[i:], pick), 20)["rule"][-1]
        )
        assert row["20"] <= row["10"] <= row["rule"]
    assert "median10" not in brief.challenge(sample(10))


def test_shortlist_requires_every_gate_and_orders_by_worst_case(monkeypatch):
    items = [
        {
            "id": i,
            "phase": "done",
            "feed": "stocks 1d",
            "net": 0.1,
            "delayed": 0.06,
            "benchmark": 0.01,
        }
        for i in range(10)
    ]
    cache = {
        i: {
            "starts": [{}, {}],
            "wins": 2,
            "median": 0.06,
            "median10": 0.03,
            "worst": 0.02,
        }
        for i in range(9)
    }
    cache[0]["wins"] = 1
    cache[1]["median10"] = 0
    cache[2]["worst"] = -0.01
    cache[3].update(starts=[{}], wins=1)
    items[4]["feed"] = "stocks 1m"
    items[5]["delayed"] = 0
    items[6]["benchmark"] = 0.1
    cache[8]["worst"] = 0.04

    def missing(db, key, panels):
        assert key == 9
        raise ValueError("missing")

    monkeypatch.setattr(brief, "inputs", missing)
    assert [r["id"] for r in brief.shortlist(None, items, cache)] == [8, 7]


def test_shortlist_reuses_input_panels_only_within_scan(monkeypatch):
    seen = []

    def load(db, key, panels):
        seen.append(panels)
        return key

    monkeypatch.setattr(brief, "inputs", load)
    monkeypatch.setattr(brief, "challenge", lambda data: {})
    items = [
        {
            "id": i,
            "phase": "done",
            "feed": "stocks 1d",
            "net": 1,
            "delayed": 1,
            "benchmark": 0,
        }
        for i in (1, 2)
    ]
    shared = {}
    brief.shortlist(None, items, panels=shared)
    brief.shortlist(None, items)
    assert seen[0] is seen[1] is shared
    assert seen[2] is seen[3] and seen[2] is not shared


def test_live_state_and_compact_mcp(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    assert not mcp_server.discovery_status(compact=True)["installed"]
    with closing(autonomy.connect(tmp_path)) as db:
        assert brief.summary(db)["status"] == "Offline"
        autonomy.state(db, "Waiting for next trial", 60)
        result = mcp_server.discovery_status(compact=True)
        assert result["status"] == "Running"
        assert "plans" not in result and result["forward_tests"] == 0
        assert result["counts"]["replays"] == 0
        service = dict(result["service"], paused=True)
        assert brief.activity(service)[0] == "Paused"
        assert (
            brief.activity(service, datetime.now(UTC) + timedelta(minutes=4))[0]
            == "Offline"
        )


def test_desk_navigation_and_scenario_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from triptych.desk import Desk

    app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path / "desk.ini"), QSettings.IniFormat)
    desk = Desk(tmp_path, prefs)
    try:
        with closing(autonomy.connect(tmp_path)) as db:
            desk.snapshot = brief.summary(db)
        data = sample(1)
        monkeypatch.setattr(brief, "inputs", lambda db, key: data)
        item = {
            "id": 45,
            "feed": "stocks 1d",
            "family": "drift",
            "objective": "structure",
            "symbols": "A · B",
            "terms": [["A", "drift", 5], ["B", "drift", 8]],
            "phase": "done",
            "outcome": "Needs testing",
            "problem": None,
            "verdict": "insufficient",
            "net": 0.05,
            "benchmark": 0.02,
            "delayed": 0.01,
        }
        desk.loading = (1, 1, 0)
        desk.receive(([item], []))
        desk.show()
        app.processEvents()
        desk.nav["studies"].click()
        assert desk.stress.isEnabled() and len(desk.gate["starts"]) == 4
        desk.base.setCurrentIndex(1)
        assert desk.report_stats["benchmark"]["total"] == pytest.approx(
            brief.replay(data, control="momentum")["benchmark"][-1]
        )
        desk.cost.setCurrentIndex(4)
        desk.delay.setCurrentIndex(1)
        assert desk.report_stats["total"] == pytest.approx(
            brief.replay(data, 20, 2)["rule"][-1]
        )
        assert desk.annual.rowCount() == 2
        desk.view.setCurrentIndex(1)
        assert desk.grid.horizontalHeaderItem(3).text() == "CAGR"
        desk.view.setCurrentIndex(0)
        desk.save.click()
        desk.nav["watch"].click()
        assert desk.grid.rowCount() == 1 and prefs.value("pins") == "[45]"
        desk.save.click()
        assert not desk.saved
        desk.nav["studies"].click()
        desk.search.setText("zzz")
        assert not desk.grid.rowCount()
        desk.search.setText("#45")
        assert desk.grid.rowCount() == 1
    finally:
        desk.close()


def test_terminal_enter_activates_current_record(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from triptych.desk import Grid

    app = QApplication.instance() or QApplication([])
    table = Grid(2, 2)
    activated = []
    table.cellActivated.connect(lambda i, j: activated.append((i, j)))
    table.setCurrentCell(1, 0)
    app.processEvents()
    QTest.keyClick(table, Qt.Key_Return)
    QTest.keyClick(table, Qt.Key_Enter)
    assert activated == [(1, 0), (1, 0)]
    table.close()


def test_market_list_updates_selected_model_and_scenario(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from triptych import model_tests as mt
    from triptych.desk import Desk
    from triptych.panel import Panel

    app = QApplication.instance() or QApplication([])
    rng = np.random.default_rng(301)
    times = [str(date(2014, 1, 1) + timedelta(days=i)) for i in range(1000)]
    panel = Panel(times, list("ABCD"), rng.normal(0, 0.006, (1000, 4)))
    monkeypatch.setattr(autonomy, "source", lambda db, sha: panel)
    with closing(autonomy.connect(tmp_path)) as db:
        db.execute("update feeds set sha='model-test' where name='stocks 1d'")
        for _ in mt.HORIZONS:
            assert mt.run_one(db)
    prefs = QSettings(str(tmp_path / "temp.ini"), QSettings.IniFormat)
    d = Desk(tmp_path, prefs)
    try:
        d.show()
        app.processEvents()
        assert len(d.groups) == 3

        def click(item):
            QTest.mouseClick(item, Qt.LeftButton)
            app.processEvents()

        group, body = d.groups[5]
        click(group)
        assert body.isHidden()
        click(group)
        assert body.isVisible()
        d.filter.setCurrentIndex(1)
        click(d.model_nodes[("stocks 1d", 5)])
        assert d.current == ("stocks 1d", 5)
        assert d.selected["horizon"] == 5
        assert d.report_stats["total"] == pytest.approx(d.selected["result"]["model"])
        assert d.fields.count() >= 5
        # An accessibility client can directly change a row's checked state.
        d.model_nodes[("stocks 1d", 1)].setChecked(True)
        assert d.current == ("stocks 1d", 1)
        assert sum(w.isChecked() for w in d.model_nodes.values()) == 1
        d.model_nodes[("stocks 1d", 5)].click()
        d.choices[1].click()
        assert d.view.currentIndex() == 1 and d.choices[1].isChecked()
        assert d.current == ("stocks 1d", 5)
        d.theme.click()
        assert prefs.value("light", False, type=bool)
        assert d.current == ("stocks 1d", 5)
        d.grid.setFocus()
        QTest.keyClick(d.grid, Qt.Key_4)
        assert d.page == "queue"
        click(d.model_nodes[("stocks 1d", 20)])
        assert d.page == "models" and d.current == ("stocks 1d", 20)
        d.resize(960, 640)
        app.processEvents()
        assert d.sidebar.isHidden() and not d.ticket.isHidden()
    finally:
        d.close()
