"""Adversarial replay on a fixed set of positions. No parameter fitting on replay."""

import numpy as np
from discovery_engine import equations as eq
from . import economics, stress, execution


def audit(plan, later, ident):
    if not plan["selected"]:
        return dict(verdict="no blend", reasons=["no usable development component"])
    env = eq.history(later)
    z = eq.state(later)
    combo = np.zeros_like(later.raw)
    baseline = combo.copy()
    members = []
    for c in plan["selected"]:
        model = plan["tests"][c["index"]]
        full = eq.predict(model, later, env, z)
        base = eq.predict(model, later, env, z, "self")
        w = eq.orders(later, model, full)
        combo += c["weight"] * w
        baseline += c["weight"] * eq.orders(later, model, base)
        members.append(
            dict(index=c["index"], **eq.improvement(later, model, full, base))
        )
    results = dict(members=members, start=later.times[0], end=later.times[-1])

    def path(w, delay=1):
        return economics.path(later.times, later.raw, w, 1, delay)

    try:
        main = path(combo)
        y = eq.daily(main)
        ref = eq.daily(path(baseline))
        delayed = eq.daily(path(combo, 2))
        net = economics.metrics(main)
        if not np.isfinite(y).all():
            raise ValueError("Nonfinite path")
    except ValueError as exc:
        return dict(**results, verdict="unavailable", reasons=[str(exc)])
    reasons = []
    if plan.get("version", 0) >= 3:
        liquidity = execution.scenarios(later, combo)
        results["execution"] = liquidity
        small = liquidity.get("sizes", [{}])[0].get("net")
        if small is None or small <= 0:
            reasons.append("liquidity or capacity")
    if not plan["passed"]:
        reasons.append("failed development")
    if not all(m["rows"] >= 32 and (m["mse_gain"] or 0) > 0 for m in members):
        reasons.append("no stable forecast improvement")
    if net["returns"]["5"] <= 0:
        reasons.append("cost loss")
    if net["returns"]["10"] <= 0:
        reasons.append("double costs")
    if np.prod(1 + delayed) <= 1:
        reasons.append("extra bar delay")
    if y.mean() <= ref.mean():
        reasons.append("self control")
    # A common market factor could explain the performance. Use daily compounding
    # and a descriptive projection only. No change to weights or forecasts.
    market = later.raw.mean(axis=1)
    idx = main[2]
    usable = np.isfinite(market)
    factor = np.expm1(
        np.bincount(idx[usable], weights=np.log1p(market[usable]), minlength=len(y))
    )
    valid = np.bincount(idx[usable], minlength=len(y)) > 0
    if valid.sum() > 10 and factor[valid].std() > 1e-10:
        beta, alpha = np.polyfit(factor[valid], y[valid], 1)
        results.update(beta=float(beta), intercept=float(alpha))
        if alpha <= 0:
            reasons.append("market exposure")
    else:
        reasons.append("market control unavailable")
    # Negative controls use deliberately mistimed signals, never fed to the learner.
    # Keep the clock fixed intraday by permuting whole sessions of equal length.
    rng = np.random.default_rng(plan["seed"])
    groups = {}
    cuts = np.r_[0, np.flatnonzero(np.diff(idx)) + 1, len(idx)]
    for n in np.unique(np.diff(cuts)):
        groups[int(n)] = cuts[:-1][np.diff(cuts) == n]
    shuffled = []
    for _ in range(19):
        placebo = np.zeros_like(combo)
        for n, starts in groups.items():
            if len(starts) < 2:
                continue
            src = np.roll(starts, int(rng.integers(1, len(starts))))
            columns = np.arange(n)
            placebo[starts[:, None] + columns] = combo[src[:, None] + columns]
        try:
            shuffled.append(float(eq.daily(path(placebo)).mean()))
        except ValueError:
            continue
    at_least = int(sum(s >= y.mean() for s in shuffled))
    if len(shuffled) < 19 or at_least:
        reasons.append("timing placebo")
    cash = stress.contrast(y, ident)
    relative = stress.contrast(y - ref, ident)
    if cash["status"] != "positive" or relative["status"] != "positive":
        reasons.append("grouped evidence insufficient")
    return dict(
        **results,
        net=net,
        daily_mean_5bp=float(y.mean()),
        self_mean_5bp=float(ref.mean()),
        delayed_mean_5bp=float(delayed.mean()),
        placebo_means=shuffled,
        placebo_at_least=at_least,
        cash=cash,
        relative=relative,
        verdict="unproven" if reasons else "research lead",
        reasons=reasons,
    )


def forecast_checks(plan, later, ident):
    """Score every training finalist, including those that never place a paper trade."""
    env = eq.history(later)
    z = eq.state(later)
    reports = []
    for j, item in enumerate(plan["feedback"]):
        model = plan["tests"][item["index"]]
        full = eq.predict(model, later, env, z)
        base = eq.predict(model, later, env, z, "self")
        y = eq.spread(later, model["pair"])
        valid = np.isfinite(full[:-2]) & np.isfinite(y[1:-1]) & np.isfinite(y[2:])
        error = (y[2:] - full[:-2])[valid] ** 2
        control = (y[2:] - base[:-2])[valid] ** 2
        # Use the date on which the response resolves. Do not collapse missing days.
        days = np.array([t[:10] for t in later.times])
        dates, ix = np.unique(days, return_inverse=True)
        daily = np.bincount(
            ix[2:][valid], weights=control - error, minlength=len(dates)
        )
        # Up to three tests per study. Reserve skipped indices too.
        check = stress.contrast(daily, (ident - 1) * 3 + j + 1)
        reports.append(
            dict(
                index=item["index"],
                expression=eq.formula(model["tree"]),
                pair=model["pair"],
                region=model["region"],
                rows=len(error),
                lift=float(1 - error.sum() / control.sum())
                if control.sum() > 0
                else None,
                contrast=check,
            )
        )
    return reports
