"""Conditional scoring and pairwise comparators for eight-cell tables."""

from math import log

import numpy as np

# Increasing the 111 count by one while preserving every two-way margin
# uniquely determines the other seven changes.
MOVE = np.array([-1, 1, 1, -1, 1, -1, -1, 1])
POS = MOVE > 0
LOG2 = log(2)


def interaction(counts):
    """Log ratio of conditional odds ratios, possibly over a batch."""
    return np.log(counts + 0.5) @ MOVE


def conditional(counts, log_factorials):
    """Return feasible offsets from observed, and unnormalised log weights.

    For interaction theta, the probability mass at offset k is proportional
    to exp(k * theta) / product(cell factorials). This is a scoring model
    conditional on pair margins, not a sampling law assumed for markets.
    """
    k = np.arange(-counts[POS].min(), counts[~POS].min() + 1)
    base = -log_factorials[counts + k[:, None] * MOVE].sum(axis=1)
    return k, base - base.max()


def surprise_bits(fiber, theta):
    """Negative log2 conditional mass at observed offset zero."""
    k, base = fiber
    weights = base + theta * k
    peak = weights.max()
    return float((peak + np.log(np.exp(weights - peak).sum()) - base[-k[0]]) / LOG2)


def expected_table(counts, fiber):
    k, base = fiber
    weights = np.exp(base)
    return counts + MOVE * (k @ weights / weights.sum())


def pairwise_fit(fine):
    """IPF maximum entropy fit preserving the three 4x4 pair margins.

    State = 2 * positive + large. Add 1/16 per cell so collapsing any
    projection adds the same half count as the observed binary estimator.
    Fail closed if nearly deterministic margins impede convergence.
    """
    observed = fine.reshape(4, 4, 4) + 1 / 16
    fit = np.full_like(observed, observed.mean())
    margins = [observed.sum(axis=i, keepdims=True) for i in range(3)]
    for _ in range(256):
        for axis, target in enumerate(margins):
            fit *= target / fit.sum(axis=axis, keepdims=True)
        if all(
            np.max(np.abs(fit.sum(axis=i, keepdims=True) - m)) < 1e-7
            for i, m in enumerate(margins)
        ):
            return fit.ravel()
    return None
