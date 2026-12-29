"""Offline predictive challenge tests. No provider, GPU or weight download required."""

import numpy as np
import pytest

from discovery_engine import forecast as research
from experiments.forecast_bench import fixture, trial
from triptych import adaptive, challenge, lab, mcp_server
from triptych.chronos_worker import verify
from triptych.panel import Input, digest
from triptych.run import run
from verification import forecast as judge


@pytest.mark.parametrize(
    "case,expected",
    [
        ("noise", "abstained"),
        ("common", "abstained"),
        ("lead", "incremental gain"),
        ("xor", "incremental gain"),
        ("spillover", "incremental gain"),
        ("reversal", "no gain"),
    ],
)
def test_synthetic_challenges(case, expected):
    r = trial(8000, case)
    assert r["status"] == expected
    if case == "xor":
        assert r["choice"] == "interactions"
    if case in ("noise", "common", "reversal"):
        assert not r["gains"]


def test_freeze_and_causal_features_are_immune_to_future_poison():
    p = fixture(19, "xor")
    plan = lab.freeze(p, None)
    times, names, x = p.block(later=True)
    p.values[p.split :] = 987
    assert plan == lab.freeze(p, None)
    columns, *_ = research.design(times, names, x)
    t, context = challenge.windows(x)
    boundary = t[127]
    x[boundary + 1 :] = np.nan
    other, *_ = research.design(times, names, x)
    for k in columns:
        np.testing.assert_equal(columns[k][: boundary + 1], other[k][: boundary + 1])
    t2, poisoned = challenge.windows(x)
    np.testing.assert_array_equal(t2, t)
    np.testing.assert_array_equal(poisoned[:128], context[:128])
    np.testing.assert_allclose(context[127], x[boundary - 127 : boundary + 1].T)
    assert len(t) == 1024 and t[-1] == len(x) - 2
    with pytest.raises(ValueError, match="boundary"):
        lab.evaluate(plan, *p.block())


def test_frozen_median_and_purged_labels():
    p = fixture(8000, "noise")
    plan = lab.freeze(p, None)
    for job in plan["jobs"]:
        h = job["horizon"]
        t = np.arange(0, p.split // 4 - h, h)
        col = p.values[:, p.names.index(job["target"])]
        returns = [np.prod(1 + col[i + 1 : i + h + 1]) - 1 for i in t]
        cut = np.median(np.abs(returns)) if job["goal"] == "magnitude" else 0.0
        assert job["threshold"] == pytest.approx(cut)
        assert all(len(scores) == 3 for scores in job["folds"].values())
        assert job["choice"] == min(
            job["folds"], key=lambda m: np.mean(job["folds"][m])
        )


def test_label_timing_and_missing_rows():
    x = np.zeros(100)
    x[10:14] = [0.7, 0.1, -0.1, 0]
    x[16] = np.nan
    j = dict(horizon=3, goal="magnitude", threshold=0.009)
    ok, y = judge.outcomes(j, list(range(100)), x, np.array([10, 13, 16, 19]))
    assert ok.tolist() == [True, False, False, True] and y.tolist() == [1, 0]
    for invalid in ([8, 11], [10, 12], [10, 97], []):
        with pytest.raises(ValueError, match="windows"):
            judge.outcomes(j, list(range(100)), x, np.array(invalid, dtype=int))
    for invalid in (np.full(5, 1.1), np.full(5, np.nan), np.ones(4)):
        with pytest.raises(ValueError, match="probabilities"):
            judge.assess(
                j, ["2020-01-01"] * 100, x, np.arange(10, 25, 3), {"rate": invalid}, 10
            )


def test_missing_data_refuses_inference():
    p = fixture(19, "lead")
    p.values[:, 2] = np.nan
    jobs = lab.evaluate(lab.freeze(p, None), *p.block(later=True))
    missing = [j for j in jobs if j["target"] == "C"]
    assert len(missing) == 4 and all(
        j["status"] == "insufficient" and j["n"] == 0 for j in missing
    )
    with pytest.raises(ValueError, match="129"):
        challenge.windows(np.zeros((128, 3)))


def test_whole_dates_and_paired_controls():
    p = fixture(19, "lead")
    times = [d for d in p.times[:8] for _ in range(100)]
    x = p.values[:800, 0]
    t = np.arange(35, 799)
    selected = (x[t + 1] > 0).astype(float)
    pred = dict(
        rate=np.full(len(t), 0.5), history=np.full(len(t), 0.4), selected=selected
    )
    pred[challenge.MODEL] = np.where(selected, 0.9, 0.1)
    j = dict(choice=challenge.MODEL, horizon=1, goal="direction")
    result = judge.assess(j, times, x, t, pred, 24)
    assert result["group_n"] == [65] + [100] * 6 + [99]
    assert result["status"] == "no gain"
    assert judge.assess(j, [times[0]] * 800, x, t, pred, 24)["status"] == "insufficient"
    assert judge.assess(j, times, abs(x), t, pred, 24)["status"] == "insufficient"


def test_multiplicity_and_zero_variance():
    parts = np.array_split(np.arange(800), 8)
    d = np.repeat(np.arange(8) * 0.1, 100)
    small = judge.gain(d, parts, 1)
    large = judge.gain(d, parts, 80)
    assert large["p_adjusted"] == pytest.approx(min(1, 80 * small["p_adjusted"]))
    assert large["interval"][0] < small["interval"][0]
    assert judge.gain(np.ones(800), parts, 1)["interval"] is None


def test_probability_grid_and_rolling_fallback():
    q = np.arange(-49, 50).reshape(1, -1)
    assert challenge.probabilities(q, dict(goal="direction"))[0] == 0.495
    assert challenge.probabilities(q, dict(goal="magnitude", threshold=24))[0] == 0.51
    x = np.array([[np.nan, np.nan], [0, 1], [1, 1]])
    p = dict(adaptive.rolling(x, dict(goal="direction"), 0.2))
    np.testing.assert_equal(p["rolling 128"], [0.2, 0.5, 1])
    assert p["decay 12"][1] > 0.5
    assert (
        adaptive.calibration(np.array([0.0, 0.99, 1.0]), np.array([1.0, 1.0, 0.0]))[-1][
            "n"
        ]
        == 2
    )


@pytest.fixture
def saved(tmp_path):
    p = fixture(1, "lead")
    raw = (
        "date,A,B,C,D\n"
        + "".join(
            t + "," + ",".join(map(str, r)) + "\n" for t, r in zip(p.times, p.values)
        )
    ).encode()
    folder = tmp_path / "demo"
    run(
        Input(
            raw,
            "returns",
            "simulation",
            dict(source="test", title="test", sha256=digest(raw)),
        ),
        folder,
        lambda _: None,
    )
    return folder


def test_sidecar_replay_mcp_and_tamper_checks(saved, monkeypatch):
    before = {f.name: f.read_bytes() for f in saved.iterdir()}
    monkeypatch.setattr(mcp_server, "ROOT", saved.parent)
    assert not mcp_server.forecast_evidence("demo")["available"]
    with pytest.raises(FileNotFoundError):
        mcp_server.forecast_evidence("../")
    rec = lab.analyze(saved)
    assert rec["family"] == 32 and rec["attempted"] == 112
    assert lab.analyze(saved) == rec
    assert "Exact match" in lab.reproduce(saved)
    calls = []

    def fake(context, dst, progress):
        calls.append(context.shape)
        np.savez(
            dst / "predictions.npz",
            q=np.zeros((*context.shape[:2], 99)),
            device="fixture",
            torch="",
            transformers="",
            chronos="",
        )

    monkeypatch.setattr(challenge, "infer", fake)
    result = challenge.compare(saved)
    assert result["family"] == 24 and result["origins"] == 1024
    assert challenge.compare(saved) == result and calls == [(1024, 4, 128)]
    assert "Exact match" in challenge.reproduce(saved)
    for deep in (True, False):
        data = mcp_server.forecast_evidence("demo", "C", deep)
        assert data["kind"] == "simulation"
        for j in data["jobs"]:
            assert j["target"] == "C"
            assert sum(b["n"] for b in j["calibration"]) == j["n"]
            assert ("post_hoc_controls" in j) == deep
    assert before == {f.name: f.read_bytes() for f in saved.iterdir()}
    (challenge.paths(saved) / "predictions.npz").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="differs"):
        challenge.read(saved)
    (lab.paths(saved) / "plan.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="differs"):
        lab.read(saved)


def test_reject_unverified_weights(tmp_path):
    path = tmp_path / "weights"
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="hash"):
        verify(path, digest(b"expected"))


def test_result_edits_rejected(saved):
    lab.analyze(saved)
    dest = lab.paths(saved) / "results.json"
    dest.write_bytes(dest.read_bytes().replace(b"abstained", b"win") + b" ")
    with pytest.raises(ValueError, match="checksum"):
        lab.read(saved)


def test_library_sensitivity_uses_weakest_required_comparison():
    comps = {
        name: dict(p_adjusted=p)
        for name, p in {"rate": 0.002, "history": 0.01, "selected": 0.004}.items()
    }
    row = dict(comparisons=comps, status="challenger gain", choice=challenge.MODEL)
    assert lab.sensitivity(row, 9) == dict(within=0.01, panels=9, across=0.09)
    assert lab.sensitivity(row, 200)["across"] == 1
    assert lab.sensitivity(dict(row, status="uncertain"), 9) is None
    assert (
        lab.sensitivity(dict(row, status="history gain", choice="history"), 9)["within"]
        == 0.002
    )


def test_synthetic_cohort_separate_from_historical(saved):
    lab.analyze(saved)
    assert list(lab.cohort(saved.parent, "historical")) == []
    assert [f for f, _ in lab.cohort(saved.parent, "simulation")] == [saved]
