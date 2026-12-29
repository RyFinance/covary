from contextlib import closing
from datetime import date, timedelta

import numpy as np
import pytest

from triptych import autonomy as a
from triptych import mcp_server
from triptych import model_tests as m
from triptych.panel import Panel


def sample():
    x = np.random.default_rng(27).normal(0, 0.01, (1100, 5))
    times = [str(date(2010, 1, 1) + timedelta(days=k)) for k in range(len(x))]
    return Panel(times, list("ABCDE"), x)


def test_signals_are_causal_and_purged():
    p = sample()
    x = m.design(p.values)
    p.values[600:] *= -1
    np.testing.assert_array_equal(x[:541], m.design(p.values)[:541])
    y = m.target(p.values, 5)
    actual = np.log1p(p.values[2:7]).sum(0)
    np.testing.assert_allclose(y[0], actual - actual.mean())
    assert len(m.target(p.values[:200], 20)) == 179


@pytest.mark.parametrize("h", m.HORIZONS)
def test_frozen_without_later_data(h):
    p = sample()
    plan = m.prepare(p, h)
    assert set(plan["folds"]) == set(m.MODELS)
    assert all(len(x) == 3 for x in plan["folds"].values())
    result = m.evaluate(p, plan)
    assert result["costs"]["0"] >= result["model"] >= result["costs"]["20"]
    assert np.prod(1 + np.array(result["blocks"])) - 1 == pytest.approx(result["model"])
    p.values[p.split :] *= -1
    assert m.prepare(p, h) == plan
    p.values[-1, 0] = np.nan
    with pytest.raises(ValueError):
        m.evaluate(p, plan)


def test_worker_freezes_before_replay_and_deduplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "ROOT", tmp_path)
    monkeypatch.setattr(a, "source", lambda db, sha: sample())
    original = m.evaluate
    with closing(a.connect(tmp_path)) as db:
        db.execute("update feeds set sha='abc' where name='stocks 1d'")

        def check(panel, plan):
            with closing(a.connect(tmp_path, read=True)) as other:
                row = other.execute(
                    "select plan,result from model_tests where horizon=?",
                    (plan["horizon"],),
                ).fetchone()
                assert a.unpack(row[0]) == plan and row[1] is None
            return original(panel, plan)

        monkeypatch.setattr(m, "evaluate", check)
        for _ in m.HORIZONS:
            assert m.run_one(db)
        assert not m.run_one(db)
        assert len(mcp_server.model_comparison()) == 3
        assert len(mcp_server.model_comparison("stocks", 5)) == 1
        assert mcp_server.model_comparison("fx") == []
        row = mcp_server.model_comparison("stocks", 5, performance=True)[0]
        assert "sharpe" in row["performance"]
        assert np.prod(
            [1 + v for v in row["performance"]["annual_returns"].values()]
        ) - 1 == pytest.approx(row["net"], abs=1e-5)


def test_offsets_reuse_original_signal_history():
    p = sample()
    plan = m.prepare(p, 20)
    offsets = m.starts(p, plan)
    assert len(offsets) == 20
    assert offsets[0]["model"] == pytest.approx(m.evaluate(p, plan)["model"])
    t, x, s = m.signals(p, plan)
    assert offsets[19]["momentum"] == pytest.approx(
        m.net(m.path(t[19:], x[19:], s["momentum"][19:], 20))[-1]
    )


def test_no_skill_forecast_is_flat():
    p = sample()
    plan = m.prepare(p, 5)
    plan["model"] = {"name": "Ridge", "coef": [0] * len(m.FEATURES)}
    check = m.forecast_check(p, plan)
    assert check["periods"] == m.evaluate(p, plan)["periods"]
    assert check["ic"] is None and check["mse_gain"] == 0
