"""Executable checks on scoring, frozen events, nulls and search behavior."""

import json
import math
from itertools import product

import numpy as np
import pytest

from discovery_engine import discover, replay
from discovery_engine.model import (
    conditional,
    expected_table,
    interaction,
    pairwise_fit,
    surprise_bits,
)
from discovery_engine.panel import encode, groups, projections, specification
from experiments.engine_bench import dates, h10, numeraires, simulate


def test_conditional_score_against_brute_force():
    # All two-way margins equal 2 in every cell. Exactly three possible
    # tables, with relative masses 1/16, 1, 1/16 under the pairwise null.
    counts = np.array([0, 2, 2, 0, 2, 0, 0, 2])
    fiber = conditional(counts, np.array([0, 0, math.log(2)]))
    for theta in (-1.2, 0, 0.87):
        weights = np.exp(np.array([-theta, 0, theta])) * [1, 16, 1]
        assert surprise_bits(fiber, theta) == pytest.approx(
            -math.log2(weights[-1] / weights.sum())
        )
    np.testing.assert_allclose(expected_table(counts, fiber), 1)
    assert interaction(counts) == pytest.approx(4 * math.log(5))


def test_maximum_entropy_matches_all_pair_margins_and_removes_three_way_term():
    fine = np.random.default_rng(3).integers(0, 60, 64)
    fit = pairwise_fit(fine).reshape(4, 4, 4)
    for axis in range(3):
        np.testing.assert_allclose(
            fit.sum(axis), fine.reshape(4, 4, 4).sum(axis) + 0.25, atol=1e-7, rtol=0
        )
    contrast = np.diff(np.diff(np.diff(np.log(fit), axis=0), axis=1), axis=2)
    np.testing.assert_allclose(contrast, 0, atol=1e-12)


def test_all_projections_match_direct_replay_including_missing_lags_and_ties():
    names = ["c", "a", "b"]
    x = np.array(list(product([-0.02, -0.01, 0, 0.01, 0.02, np.nan], repeat=3)))
    times = dates(len(x))
    states, past, cuts = encode(x, len(x) // 4)
    ids = set()
    for triple, lag in groups(names):
        a, b, c = triple
        code = 16 * states[a] + 4 * states[b] + (past if lag else states)[c]
        fine = np.bincount(code, minlength=64)[:64]
        for order, bits, proj in projections(lag):
            spec = specification(names, cuts, triple, lag, order, bits)
            ids.add(json.dumps(spec))
            expected = replay(times, names, x, spec)
            assert (fine @ proj).tolist() == expected["counts"]
    assert len(ids) == 80


def test_lag_never_wraps_or_skips_missing_rows():
    x = np.array([[1, 1, 0.1], [1, 0, np.nan], [1, 1, -0.2], [0, 1, 0.3]])
    spec = {
        "events": [
            dict(
                series=s,
                transform="absolute" if s == "C" else "return",
                lag=int(s == "C"),
                threshold=0.1 if s == "C" else 0.0,
            )
            for s in "ABC"
        ]
    }
    result = replay(dates(4), list("ABC"), x, spec)
    assert result["counts"] == [0, 0, 0, 1, 1, 0, 0, 0]
    assert result["examples"] == [
        {"date": "2000-01-04", "cell": "011"},
        {"date": "2000-01-02", "cell": "100"},
    ]
    assert replay(dates(1), list("ABC"), x[:1], spec)["effect"] is None


def test_recovers_hidden_lag_and_only_learns_threshold_from_initial_block():
    t, names, x = simulate("lagged", 0)
    before = x.copy()
    report = discover(t, names, x)
    assert report["attempted"] == 480
    [c] = report["candidates"]
    a, b, gate = c["spec"]["events"]
    assert (a["series"], b["series"], gate["series"]) == ("A", "B", "C")
    assert gate["lag"] == 1 and gate["transform"] == "absolute"
    assert gate["threshold"] == np.median(np.abs(x[:600, 2]))
    assert c["status"] == "exploratory" and c["effect"] > 0
    assert math.log(c["odds_ratios"][1] / c["odds_ratios"][0]) == pytest.approx(
        c["effect"]
    )
    assert sum(c["counts"]) == len(t) - 1
    assert replay(t, names, x, c["spec"])["counts"] == c["counts"]
    for j in range(1, 4):
        prior = np.sum([block["counts"] for block in c["blocks"][:j]], axis=0)
        assert c["blocks"][j]["prior_effect"] == pytest.approx(interaction(prior))
    assert json.loads(json.dumps(report, allow_nan=False)) == discover(t, names, x)
    assert discover(t, names[::-1], x[:, ::-1])["candidates"] == [c]
    np.testing.assert_array_equal(x, before)


def test_sign_reversal_and_repeated_seed_id():
    times, names, x = simulate("lagged", 7)
    [c] = discover(times, names, x)["candidates"]
    x[:, 0] *= -1
    [reverse] = discover(times, names, x)["candidates"]
    assert reverse["id"] == c["id"]
    assert reverse["effect"] == pytest.approx(-c["effect"])


@pytest.mark.parametrize("kind", ["iid", "burst", "coarsening"])
def test_abstention(kind):
    s = discover(*simulate(kind, 0))
    assert not s["candidates"]
    if kind == "coarsening":
        [miss] = s["near_misses"]
        assert s["binary_pass"] > 0
        assert miss["score"] > 2 and miss["refined_gain"] < 0
        assert miss["status"] == "failed_selection"


@pytest.mark.parametrize("n,value", [(10, 0.01), (500, np.nan), (500, 0.0)])
def test_small_or_unusable_inputs(n, value):
    report = discover(dates(n), list("ABC"), np.full((n, 3), value))
    assert report["eligible"] == 0 and report["candidates"] == []
    json.dumps(report, allow_nan=False)


def test_invalid_panel_and_spec():
    times, names, x = simulate("iid", 1, 10)
    for t, ss, y in [
        (times[::-1], names, x),
        (times, names, x[1:]),
        (times, ["A"] * 5, x),
        (times, names, np.full_like(x, np.inf)),
        (["2020-12-35"] * 10, names, x),
    ]:
        with pytest.raises(ValueError):
            discover(t, ss, y)
    with pytest.raises(ValueError):
        replay(
            times,
            names,
            x,
            {
                "events": [
                    dict(series=s, lag=1, threshold=0.0, transform="return")
                    for s in "ABC"
                ]
            },
        )


def test_bundled_discovery_prefix_and_units():
    panel = h10()
    assert panel[0][-1] == "2012-12-14"
    result = discover(*panel)
    assert (result["attempted"], result["binary_pass"], result["qualifying"]) == (
        10400,
        231,
        1,
    )
    [c] = result["candidates"]
    assert c["id"] == "5042d0898db20f91d57a"
    assert c["counts"] == [526, 753, 190, 127, 197, 126, 556, 783]
    sensitivity = numeraires(*panel, c)
    assert len(sensitivity) == 12
    assert len({sum(test["counts"]) for test in sensitivity.values()}) == 1
    assert sensitivity["USD"]["effect"] == c["effect"]
    assert sensitivity["USD"]["pair_only"] == c["effect"]
    assert sensitivity["USD"]["context_only"] == c["effect"]
    assert sensitivity["basket"]["effect"] == pytest.approx(0.1772, abs=0.0001)
    assert sensitivity["EUR"]["effect"] == pytest.approx(0.0147, abs=0.0001)


def test_exact_parity_with_no_marginal_pair_association():
    signs = np.array([[a, b, a * b] for a, b in product((-1, 1), repeat=2)])
    rng = np.random.default_rng(17)
    x = np.concatenate([rng.permutation(np.tile(signs, (150, 1))) for _ in range(4)])
    np.testing.assert_allclose(np.corrcoef(x.T), np.eye(3), atol=1e-12)
    [item] = discover(dates(len(x)), list("XYZ"), x * 0.01)["candidates"]
    assert item["counts"] == [0, 600, 600, 0, 600, 0, 0, 600]
    assert item["effect"] > 0
    assert item["score"] > 0 and item["refined_gain"] > 0


def test_signed_missing_values_fingerprint_identically():
    t, names, x = simulate("lagged", 5)
    x[::11, 0] = np.nan
    first = discover(t, names, x)
    x[::11, 0] = -np.nan
    assert discover(t, names, x) == first
    [candidate] = first["candidates"]
    assert candidate["counts"] == replay(t, names, x, candidate["spec"])["counts"]
