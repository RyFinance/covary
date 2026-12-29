"""Paired cost, delay and low-turnover controls, independent of policy selection."""

from discovery_engine.allocation import simulate, CONTROL, HOLD
from .family import grouped


def audit(frame, policy):
    if policy is None:
        return dict(status="no valid training rule", test=dict(p=1.0))
    cases = {}
    reasons = []
    contrast = dict(p=1.0)
    for name, bp, delay in [
        ("modeled", None, 1),
        ("5bp", 5, 1),
        ("20bp", 20, 1),
        ("delayed", None, 2),
    ]:
        try:
            y, main = simulate(frame, policy, bp, delay)
            ref, base = simulate(frame, CONTROL, bp, delay)
            _, hold = simulate(frame, HOLD, bp, delay)
        except ValueError as exc:
            cases[name] = dict(error=str(exc))
            reasons.append(name + " unavailable")
            continue
        cases[name] = dict(strategy=main, equal=base, hold=hold)
        if name == "modeled":
            contrast = grouped(y - ref)
            if main["drawdown"] < base["drawdown"]:
                reasons.append("deeper drawdown")
            if main["tail"] < base["tail"]:
                reasons.append("worse tail loss")
        if main["net"] <= max(0.0, base["net"], hold["net"]):
            reasons.append(name + " fails cash or passive control")
    return dict(
        policy=policy,
        cases=cases,
        reasons=reasons,
        status="stress survivor" if not reasons else "unproven",
        test=contrast,
    )


def timing_sensitivity(frame, policy):
    """Post hoc phase check. Never use this to select an offset or train weights."""
    import numpy as np

    advantages = []
    errors = []
    for shift in range(policy["interval"]):
        f = frame.block(shift, None)
        try:
            a, b, c = [simulate(f, r)[1]["annual"] for r in (policy, CONTROL, HOLD)]
            advantages.append(a - max(b, c))
        except ValueError as e:
            errors.append(dict(offset=shift, reason=str(e)))
            advantages.append(None)
    valid = [x for x in advantages if x is not None]
    return dict(
        advantages=advantages,
        errors=errors,
        wins=sum(x > 0 for x in valid),
        valid=len(valid),
        median=float(np.median(valid)) if valid else None,
    )
