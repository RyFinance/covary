"""Independent fixtures and adversarial tests. No market observations required."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
from itertools import combinations_with_replacement
import json
from math import isqrt, log
import sqlite3

import numpy as np
import pytest

from verification import evaluate, freeze, register
from verification.statistics import cells, critical, effect, missing_bounds, tail

NAMES = list("ABCDE")
N = 2000
DAYS = [(date(2000, 1, 1) + timedelta(days=n)).isoformat() for n in range(3 * N)]
META = dict(kind="simulation", source="fixture")
FUTURE = dict(
    kind="prospective",
    source="test",
    custodian="test lab",
    calendar_policy="daily",
    availability="end of day",
    universe="fixed A to E",
    search_history="one synthetic sweep",
    vintage="as released",
    registration_reference="fixture",
)


def digest(obj, data=b""):
    header = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    return sha256(header + data).hexdigest()


def sample(seed, sign=1):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(N, 5)) * 0.01
    x[:, 1] = (
        sign
        * np.sign(x[:, 0] * x[:, 2])
        * abs(x[:, 1])
        * np.where(rng.random(N) < 0.7, 1, -1)
    )
    return x


def fixture(provenance=META, sign=1):
    x = sample(241, sign)
    spec = dict(
        events=[dict(lag=0, series=k, threshold=0.0, transform="return") for k in "ABC"]
    )
    code = (x[:, :3] > 0) @ [4, 2, 1]
    counts = np.bincount(code)
    a, b, c, d, e, f, g, h = counts + 0.5
    item = dict(
        id=digest(spec)[:20],
        spec=spec,
        counts=counts.tolist(),
        effect=log(b * h / (d * f)) - log(a * g / (c * e)),
        status="exploratory",
    )
    report = dict(
        version="1.0",
        fingerprint=digest([DAYS[:N], NAMES], x.astype("<f8").tobytes()),
        attempted=480,
        eligible=480,
        qualifying=1,
        candidates=[item],
    )
    return freeze(report, DAYS[:N], NAMES, x, provenance=provenance)


def replay(plan, x=None):
    return evaluate(plan, DAYS[N : 2 * N], NAMES, sample(924) if x is None else x)


def test_known_quantiles_and_tails():
    assert critical(0.05) == pytest.approx(2.3646242515927844, abs=1e-12)
    assert critical(0.01) == pytest.approx(3.4994832973505, abs=1e-10)
    assert tail(0) == pytest.approx(1)
    assert tail(-12) == tail(12)
    assert tail(critical(1e-9)) == pytest.approx(1e-9, rel=1e-9)


@pytest.mark.parametrize("sign", [1, -1])
def test_independent_measurement_and_serialization(sign):
    plan = fixture(sign=sign)
    result = replay(json.loads(json.dumps(plan)), sample(924, sign))
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    [v] = result["verdicts"]
    assert v["status"] == "consistent"
    assert sign * v["effect"] > 2
    assert v["interval"][sign < 0] * sign > 0
    assert v["n_complete"] == N - isqrt(N)
    assert len(v["groups"]) == 8 and len(v["proxy_strata"]) == 4
    assert replay(plan, sample(924, -sign))["verdicts"][0]["status"] == "not_replicated"


def test_boundary_and_lag_do_not_bridge_gaps():
    events = fixture()["family"][0]["spec"]["events"]
    events[2].update(lag=1, transform="absolute", threshold=0.2)
    x = np.array([[0, -1, 0.2], [1, 0, np.nan], [1, 1, -0.4], [0, 1, 0.9]])
    assert cells(events, NAMES[:3], x).tolist() == [-1, 4, -1, 3]
    from experiments.verification_bench import trial

    row = trial("lagged", 1)
    assert row["engine"][0]["target"] and row["engine"][0]["status"] == "consistent"


def test_lagged_observation_count_and_fitted_threshold():
    from experiments.verification_bench import simulate
    from discovery_engine import discover

    x = simulate("lagged", 8)
    prefix = DAYS[:N], NAMES, x[:N]
    search = discover(*prefix)
    plan = freeze(search, *prefix, provenance=META)
    candidate = plan["family"][0]
    assert candidate["spec"]["events"][2]["threshold"] == np.median(abs(x[: N // 4, 2]))
    later = x[N:].copy()
    later[isqrt(N) + 2, 2] = np.nan
    v = replay(plan, later)["verdicts"][0]
    assert v["n_complete"] == v["n_possible"] - 1 == N - isqrt(N) - 8 - 1
    assert v["flags"]
    later[: isqrt(N)] = np.nan
    assert replay(plan, later)["verdicts"][0] == v


def test_reject_modified_plan_prefix_or_attempts():
    plan = fixture()
    plan["family"][0]["effect"] *= -1
    with pytest.raises(ValueError, match="changed"):
        replay(plan)
    for field, value in (
        ("fingerprint", "fake"),
        ("attempted", 1),
        ("eligible", 0),
        ("qualifying", 0),
    ):
        report = deepcopy(plan["report"])
        report[field] = value
        with pytest.raises(ValueError):
            freeze(report, DAYS[:N], NAMES, sample(241), provenance=META)


def test_empty_family_and_invalid_submission_charged():
    plan = fixture()
    v = replay(plan)["verdicts"][0]
    report = plan["report"]

    def check():
        return replay(freeze(report, DAYS[:N], NAMES, sample(241), provenance=META))

    report.update(qualifying=2)
    report["candidates"].append(deepcopy(report["candidates"][0]))
    with pytest.raises(ValueError, match="unique"):
        check()
    bad = report["candidates"][1]
    bad["spec"]["events"][0]["threshold"] = 0.004
    bad["id"] = digest(bad["spec"])[:20]
    good, unsupported = check()["verdicts"]
    assert unsupported["status"] == "unsupported"
    assert good["p_adjusted"] == 2 * v["p_raw"]
    assert good["interval"][0] < v["interval"][0]
    report.update(qualifying=0, candidates=[])
    assert check()["verdicts"] == []


@pytest.mark.parametrize(
    "mutation", ["past", "names", "duplicate", "infinite", "calendar", "shape"]
)
def test_invalid_holdout(mutation):
    times, names, x = DAYS[N : 2 * N], NAMES[:], sample(94)
    if mutation == "past":
        times[0] = DAYS[N - 1]
    if mutation == "names":
        names.reverse()
    if mutation == "duplicate":
        times[1] = times[0]
    if mutation == "infinite":
        x[9, 1] = np.inf
    if mutation == "calendar":
        times[9] = "2023-02-29"
    if mutation == "shape":
        x = x[:-1]
    with pytest.raises(ValueError):
        evaluate(fixture(), times, names, x)


def test_sparse_or_unavailable_controls():
    plan = fixture()
    for x in (np.full((N, 5), np.nan), np.zeros((N, 5))):
        v = replay(plan, x)["verdicts"][0]
        assert v["status"] == "insufficient" and v["interval"] is None
        json.dumps(v, allow_nan=False)
    x = sample(924)
    x[:, 3:] = np.nan
    v = replay(plan, x)["verdicts"][0]
    assert v["status"] == "fragile"
    assert v["p_adjusted"] < 0.05


def test_missing_bounds_are_sharp_in_relaxed_table():
    counts = np.array([0, 1, 1, 2, 1, 1, 3, 5])
    possibilities = [
        effect(counts + np.bincount(a, minlength=8))
        for a in combinations_with_replacement(range(8), 5)
    ]
    assert missing_bounds(counts, 5) == pytest.approx(
        [min(possibilities), max(possibilities)]
    )


def test_custody_requires_future_and_complete_registration(tmp_path, monkeypatch):
    ledger = tmp_path / "audit.db"
    times = DAYS[N : 2 * N]
    with pytest.raises(ValueError):
        register(fixture(), times, ledger=ledger)
    with pytest.raises(ValueError):
        replay(fixture(FUTURE))
    with pytest.raises(ValueError):
        fixture(dict(kind="prospective", source="anything"))
    plan = fixture(FUTURE)
    monkeypatch.setattr("verification._today", lambda: times[0])
    with pytest.raises(ValueError):
        register(plan, times, ledger=ledger)
    monkeypatch.setattr("verification._today", lambda: DAYS[N - 1])
    assert register(plan, times, ledger=ledger) == 1
    with pytest.raises(ValueError, match="full registered"):
        evaluate(plan, times, NAMES, sample(12), ledger=ledger)
    other = fixture({**FUTURE, "source": "renamed"})
    with pytest.raises(ValueError, match="reserved"):
        register(other, times[1:], ledger=ledger)
    assert register(other, DAYS[2 * N :], ledger=ledger) == 2
    monkeypatch.setattr("verification._today", lambda: "2025-01-01")
    with pytest.raises(ValueError, match="Calendar"):
        evaluate(plan, times[1:], NAMES, sample(12)[1:], ledger=ledger)
    with pytest.raises(ValueError, match="opened"):
        evaluate(plan, times, NAMES, sample(12), ledger=ledger)
    result = evaluate(other, DAYS[2 * N :], NAMES, sample(924), ledger=ledger)
    assert result["alpha"] == pytest.approx(0.05 / 6)
    assert result["verdicts"][0]["status"] == "supported"
    with sqlite3.connect(ledger) as db:
        first, second = db.execute("SELECT state,outcome FROM registry ORDER BY number")
        assert first == ("failed", "ValueError")
        assert second[0] == "complete" and json.loads(second[1]) == result


def test_concurrent_open_only_once(tmp_path, monkeypatch):
    ledger = tmp_path / "audit.db"
    plan = fixture(FUTURE)
    monkeypatch.setattr("verification._today", lambda: DAYS[N - 1])
    times = DAYS[N : 2 * N]
    register(plan, times, ledger=ledger)
    monkeypatch.setattr("verification._today", lambda: "2025-01-01")

    def open_once(seed):
        try:
            return evaluate(plan, times, NAMES, sample(seed), ledger=ledger)["mode"]
        except ValueError as exc:
            assert "opened" in str(exc)
            return "blocked"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(open_once, [44, 55])) == ["blocked", "sealed"]


def test_rehashing_a_changed_plan_cannot_open_registered_window(tmp_path, monkeypatch):
    ledger = tmp_path / "audit.db"
    plan = fixture(FUTURE)
    monkeypatch.setattr("verification._today", lambda: DAYS[N - 1])
    times = DAYS[N : 2 * N]
    register(plan, times, ledger=ledger)
    monkeypatch.setattr("verification._today", lambda: "2025-01-01")
    modified = deepcopy(plan)
    del modified["plan_id"]
    modified["family"] = []
    modified["plan_id"] = digest(modified)
    with pytest.raises(ValueError, match="modified"):
        evaluate(modified, times, NAMES, sample(42), ledger=ledger)
    assert evaluate(plan, times, NAMES, sample(42), ledger=ledger)["n_submitted"] == 1


def test_saved_trial_coverage_and_summary():
    from experiments.verification_bench import OUT, REPS, WORLDS, summarize

    trials = [
        json.loads(s)
        for s in (OUT / "verification_trials.jsonl").read_text().splitlines()
    ]
    summary = json.loads((OUT / "verification_summary.json").read_text())
    assert len(trials) == len(WORLDS) * REPS
    for world in WORLDS:
        rows = [record for record in trials if record["world"] == world]
        assert sorted(record["seed"] for record in rows) == list(range(REPS))
        assert summarize(rows) == summary[world]
        for row in rows:
            assert len(row["engine"]) <= row["search"]["qualifying"]
            assert row["search"]["attempted"] == 480
