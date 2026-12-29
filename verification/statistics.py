"""A single, pre-specified test for the v1 binary interaction."""

from math import atan2, isqrt, pi, sqrt

import numpy as np

GROUPS = 8
# log OR(AB | C=1) minus log OR(AB | C=0), cells 4A+2B+C
WEIGHT = np.array([-1, 1, 1, -1, 1, -1, -1, 1])
# Positive quadrature avoids cancellation in the small tail of Student t(7).
_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(32)


def tail(t):
    """Two-sided t(7). Substitute x = sqrt(7) cot(u) into the density."""
    half = atan2(sqrt(7), abs(t)) / 2
    integral = half * np.dot(_WEIGHTS, np.sin(half * (_NODES + 1)) ** 6)
    return min(1.0, float(integral * 32 / (5 * pi)))


def critical(probability):
    low, high = 0.0, 1.0
    while tail(high) > probability:
        high *= 2
    for _ in range(60):
        mid = (low + high) / 2
        if tail(mid) > probability:
            low = mid
        else:
            high = mid
    return high


def effect(counts):
    return float(np.log(np.asarray(counts) + 0.5) @ WEIGHT)


def cells(events, names, panel):
    """-1 denotes an unobserved triple. Do not compress the time axis."""
    codes = np.zeros(len(panel), dtype=int)
    valid = np.ones(len(panel), dtype=bool)
    for event in events:
        x = panel[:, names.index(event["series"])]
        if event["lag"]:
            x = np.roll(x, 1)
            valid[:1] = False
        if event["transform"] == "absolute":
            x = np.abs(x)
        valid &= np.isfinite(x)
        codes = codes * 2 + (x > event["threshold"])
    codes[~valid] = -1
    return codes


def table(codes):
    return np.bincount(codes[codes >= 0], minlength=8)


def proxy_inputs(events, names, panel):
    other = [j for j, s in enumerate(names) if s not in {e["series"] for e in events}]
    if not other:
        return None
    # Only synchronous, complete controls. Never use a member of the triple.
    controls = panel[:, other]
    return np.median(controls, axis=1), np.median(np.abs(controls), axis=1)


def fit_proxy(events, names, panel):
    controls = proxy_inputs(events, names, panel)
    if controls is None:
        return None
    size = controls[1]
    return float(np.nanmedian(size)) if np.isfinite(size).any() else None


def stress(events, names, panel, codes, cutoff):
    """Descriptive stratification only. No conditional independence claim."""
    if cutoff is None:
        return {}
    direction, size = proxy_inputs(events, names, panel)
    result = {}
    for label, values, cut in (("direction", direction, 0), ("size", size, cutoff)):
        for suffix, mask in (("low", values <= cut), ("high", values > cut)):
            counts = table(codes[mask])
            result[f"{label}_{suffix}"] = {
                "counts": counts.tolist(),
                "effect": effect(counts) if counts.min() >= 5 else None,
            }
    return result


def missing_bounds(counts, missing):
    """Extrema of pooled effect if absent triples could occupy any cells."""

    def largest(sign):
        # Allocate to the four rewarding cells, raising smallest counts first.
        x = np.sort(counts[WEIGHT == sign]).copy()
        left = missing
        for k in range(1, 5):
            step = left if k == 4 else min(left, k * int(x[k] - x[k - 1]))
            x[:k] += step // k
            x[: step % k] += 1
            left -= step
            if not left:
                break
        return float(np.log(x + 0.5).sum() - np.log(counts[WEIGHT != sign] + 0.5).sum())

    return [-largest(-1), largest(1)]


def assess(candidate, times, names, panel, multiplicity, alpha, sealed):
    result = dict(
        id=candidate["id"],
        effect=None,
        pooled_effect=None,
        interval=None,
        p_adjusted=None,
        p_raw=None,
        counts=[0] * 8,
        n_complete=0,
        flags=[],
        groups=[],
        proxy_strata={},
    )

    def finish(status, reason):
        return {**result, "status": status, "reason": reason}

    if candidate.get("issue"):
        return finish("unsupported", candidate["issue"])

    events = candidate["spec"]["events"]
    direction = np.sign(candidate["effect"])
    embargo = isqrt(len(panel))
    codes = []
    group_counts = []
    for idx in np.array_split(np.arange(embargo, len(panel)), GROUPS):
        code = cells(events, names, panel[idx])
        counts = table(code)
        codes.append(code)
        group_counts.append(counts)
        result["groups"].append(
            dict(
                start=times[idx[0]] if len(idx) else None,
                end=times[idx[-1]] if len(idx) else None,
                counts=counts.tolist(),
                effect=effect(counts) if counts.sum() else None,
            )
        )
    pooled = np.sum(group_counts, axis=0)
    complete = int(pooled.sum())
    possible = sum(max(0, len(code) - events[2]["lag"]) for code in codes)
    flags = result["flags"]
    result.update(
        counts=pooled.tolist(),
        pooled_effect=effect(pooled) if complete else None,
        n_complete=complete,
        n_possible=possible,
        missing_bounds=missing_bounds(pooled, possible - complete),
    )
    if complete < possible:
        flags.append(
            "Complete cases only. Missingness may select the observed association."
        )
        lo, hi = result["missing_bounds"]
        if lo <= 0 <= hi:
            flags.append(
                "Some completions of missing triples erase or reverse the pooled sign."
            )
    if np.min(group_counts) < 5:
        return finish(
            "insufficient",
            "At least one time group has fewer than five observations in a cell.",
        )

    estimates = np.array([g["effect"] for g in result["groups"]])
    center = float(estimates.mean())
    result["effect"] = center
    se = float(estimates.std(ddof=1) / sqrt(GROUPS))
    if se <= np.finfo(float).eps * max(1.0, abs(center)):
        return finish("insufficient", "No measurable between-group variance.")
    raw = tail(center / se)
    width = critical(alpha / multiplicity) * se
    result.update(
        p_raw=raw,
        p_adjusted=min(1.0, raw * multiplicity),
        interval=[center - width, center + width],
        standard_error=se,
    )
    proxies = stress(
        events, names, panel[embargo:], np.concatenate(codes), candidate["proxy_cutoff"]
    )
    result["proxy_strata"] = proxies
    fragile = False
    if (
        min(
            estimates[:4].mean() * direction,
            estimates[4:].mean() * direction,
            result["pooled_effect"] * direction,
        )
        <= 0
    ):
        flags.append(
            "Pooled effect or a half-period disagrees with the discovery direction."
        )
        fragile = True
    if not proxies or any(s["effect"] is None for s in proxies.values()):
        flags.append("Common-factor sensitivity could not be assessed in all strata.")
        fragile = True
    elif any(s["effect"] * direction <= 0 for s in proxies.values()):
        flags.append(
            "Direction fails within a market proxy stratum. A common driver remains plausible."
        )
        fragile = True
    if center * direction <= 0 or result["p_adjusted"] > alpha:
        return finish(
            "not_replicated",
            "The simultaneous interval does not establish the discovery direction.",
        )
    if fragile:
        return finish(
            "fragile",
            "The signed test passed but stability or market controls were inconclusive.",
        )
    if sealed:
        return finish(
            "supported",
            "The registered later sample supports the observed binary association only.",
        )
    return finish(
        "consistent",
        "Later observations agree under the grouped test. Diagnostic replay only.",
    )
