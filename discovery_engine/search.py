"""Exhaustive chronological search over a small, explicit event grammar."""

from math import comb, log2

import numpy as np

from .model import (
    MOVE,
    conditional,
    expected_table,
    interaction,
    pairwise_fit,
    surprise_bits,
)
from .panel import digest, encode, groups, panel, projections, replay, specification

MIN_ROWS = 80
MIN_PAIR = 5
MIN_BITS = 2.0
CAP = 5


def _score(counts, logfac):
    prior = interaction(np.cumsum(counts, axis=0)[:-1])
    fibers = [conditional(row, logfac) for row in counts[1:]]
    bits = [
        surprise_bits(f, 0) - surprise_bits(f, theta) for f, theta in zip(fibers, prior)
    ]
    return fibers, prior, bits


def _describe(spec, effect):
    a, b, c = spec["events"]

    def label(e):
        if e["transform"] == "return":
            return f"{e['series']} positive"
        return f"|{e['series']}| > {e['threshold']:.4%}"

    when = "previous row" if c["lag"] else "same row"
    direction = "higher" if effect > 0 else "lower"
    title = f"{a['series']} and {b['series']} under {label(c)} ({when})"
    detail = (
        f"The odds ratio linking “{label(a)}” and “{label(b)}” is {direction} "
        f"when “{label(c)}” is true ({when}) than when false. "
        "This describes association, not a causal effect."
    )
    return title, detail


def _candidate(spec, counts, projection, fitted, scores, times, edges, charge):
    fibers, prior, bits = scores
    # Pseudocounts are already present in the fitted cubes.
    benchmarks = [float(np.log(fit @ projection) @ MOVE) for fit in fitted]
    refined = [
        gain + surprise_bits(f, theta) - surprise_bits(f, 0)
        for gain, f, theta in zip(bits, fibers, benchmarks)
    ]
    blocks = []
    for i, row in enumerate(counts):
        block = dict(
            start=times[edges[i]],
            end=times[edges[i + 1] - 1],
            counts=row.tolist(),
            effect=float(interaction(row)),
        )
        if i:
            j = i - 1
            block.update(
                prior_effect=float(prior[j]),
                gain=bits[j],
                benchmark_effect=benchmarks[j],
                refined_gain=refined[j],
                expected=expected_table(row, fibers[j]).tolist(),
            )
        blocks.append(block)
    pooled = counts.sum(axis=0)
    effect = float(interaction(pooled))
    title, description = _describe(spec, effect)
    log_or = np.array([1, -1, -1, 1]) @ np.log(pooled.reshape(4, 2) + 0.5)
    return dict(
        id=digest(spec)[:20],
        spec=spec,
        counts=pooled.tolist(),
        effect=effect,
        odds_ratios=np.exp(log_or).tolist(),
        score=sum(bits) - charge,
        refined_gain=sum(refined),
        title=title,
        description=description,
        blocks=blocks,
    )


def discover(times, names, returns, *, observe=None):
    """Search only a chronological development panel. Never pass holdout rows."""
    times, names, x = panel(times, names, returns)
    n, p = x.shape
    edges = [n * i // 4 for i in range(5)]
    attempted = 8 * (comb(p, 3) + p * comb(p, 2))
    charge = log2(max(attempted, 1))
    report = dict(
        version="1.0",
        fingerprint=digest(
            [times, names], np.where(np.isnan(x), np.nan, x).astype("<f8").tobytes()
        ),
        config=dict(
            block_edges=edges,
            min_block_rows=MIN_ROWS,
            min_pair_count=MIN_PAIR,
            min_bits=MIN_BITS,
            search_charge=charge,
            cap=CAP,
        ),
        attempted=attempted,
        eligible=0,
        stable=0,
        binary_pass=0,
        fit_failures=0,
        qualifying=0,
        candidates=[],
        near_misses=[],
    )
    if n < 4 * MIN_ROWS or not attempted:
        return report

    states, past, cuts = encode(x, edges[1])
    logfac = np.r_[0.0, np.cumsum(np.log(np.arange(1, n + 1)))]
    maps = [list(projections(lag)) for lag in (0, 1)]
    finalists = []
    best_failure = None

    def tracked_groups():
        for index, (triple, lag) in enumerate(groups(names)):
            if observe:
                metrics = ("eligible", "stable", "binary_pass", "fit_failures")
                before = {k: report[k] for k in metrics}
                count = len(finalists)
                outcomes[:] = ["sparse"] * 8
            yield triple, lag
            if observe:
                observe(
                    dict(
                        series=[names[i] for i in triple],
                        variants=outcomes.copy(),
                        magnitude_cuts=[cuts[i] for i in triple],
                        lag=lag,
                        done=(index + 1) * 8,
                        total=attempted,
                        qualifying=len(finalists) - count,
                        **{k: report[k] - v for k, v in before.items()},
                    )
                )

    outcomes = []
    for triple, lag in tracked_groups():
        a, b, c = triple
        code = 16 * states[a] + 4 * states[b] + (past if lag else states)[c]
        # Any missing state contributes >=64 and drops out of the cube.
        fine = np.array(
            [
                np.bincount(code[start:end], minlength=64)[:64]
                for start, end in zip(edges, edges[1:])
            ]
        )
        if fine.sum(axis=1).min() < MIN_ROWS:
            continue
        fitted = None
        for variant, (order, bits, projection) in enumerate(maps[lag]):
            if any(cuts[s] is None and bit for s, bit in zip(triple, bits)):
                continue
            counts = fine @ projection
            cells = counts.reshape(4, 2, 2, 2)
            if any(cells.sum(axis=i).min() < MIN_PAIR for i in (1, 2, 3)):
                continue
            if observe:
                outcomes[variant] = "unstable"
            report["eligible"] += 1
            effects = interaction(counts)
            same = effects * interaction(counts.sum(axis=0)) > 0
            if same.sum() < 3 or not same[-1]:
                continue
            report["stable"] += 1
            scores = _score(counts, logfac)
            score = sum(scores[2]) - charge
            passed = score >= MIN_BITS and sum(g > 0 for g in scores[2]) >= 2
            if observe:
                outcomes[variant] = "refined benchmark" if passed else "binary screen"
            if passed:
                report["binary_pass"] += 1
            elif finalists or (best_failure and score <= best_failure["score"]):
                continue
            if fitted is None:
                fitted = [pairwise_fit(row) for row in fine[1:]]
            if any(f is None for f in fitted):
                if observe:
                    outcomes[variant] = "fit failure"
                report["fit_failures"] += 1
                continue
            spec = specification(names, cuts, triple, lag, order, bits)
            item = _candidate(
                spec, counts, projection, fitted, scores, times, edges, charge
            )
            if passed and item["refined_gain"] >= MIN_BITS:
                item["status"] = "exploratory"
                if observe:
                    outcomes[variant] = "qualified"
                finalists.append(item)
            elif best_failure is None or score > best_failure["score"]:
                item["status"] = "failed_selection"
                item["reason"] = (
                    "Four-state pairwise benchmark"
                    if passed
                    else "Binary search charge or block consistency"
                )
                best_failure = item

    report["qualifying"] = len(finalists)
    seen_sets, seen_pairs = set(), set()
    for item in sorted(
        finalists, key=lambda d: (-min(d["score"], d["refined_gain"]), d["id"])
    ):
        series = [e["series"] for e in item["spec"]["events"]]
        key, pair = frozenset(series), frozenset(series[:2])
        if key in seen_sets or pair in seen_pairs:
            continue
        seen_sets.add(key)
        seen_pairs.add(pair)
        report["candidates"].append(item)
        if len(report["candidates"]) == CAP:
            break
    if not finalists and best_failure:
        report["near_misses"].append(best_failure)
    for item in report["candidates"] + report["near_misses"]:
        item["examples"] = replay(times, names, x, item["spec"])["examples"]
    return report
