"""Rolling retirement scenarios in real USD. Inputs are assumptions, never personal advice."""

from itertools import product
import numpy as np

POLICIES = {
    "40/60": (0.4, 0.6, 0),
    "60/40": (0.6, 0.4, 0),
    "80/20": (0.8, 0.2, 0),
    "60/30/10": (0.6, 0.3, 0.1),
    "glide": (0.7, 0.3, 0),
}
ACCOUNTS = ("sheltered", "deferred", "taxable", "tax-aware")


def simulate(
    rows,
    years,
    spending,
    account,
    policy,
    band,
    expense,
    *,
    trade=0.0005,
    income=0.2,
    gains=0.15,
):
    """One annual step per historical start. Fixed real consumption at the beginning.
    Positive realized gains use average cost basis. No offsets for losses.
    """
    if (
        account not in ACCOUNTS
        or policy not in POLICIES
        or years < 2
        or years > len(rows)
    ):
        raise ValueError("Invalid scenario")
    if (
        any(not 0 <= x < 1 for x in (spending, band, expense, trade, income, gains))
        or trade + gains >= 1
    ):
        raise ValueError("Invalid scenario rates")
    dates = np.array([r["year"] for r in rows])
    ix = np.array(
        [
            i
            for i in range(len(rows) - years + 1)
            if np.all(np.diff(dates[i : i + years]) == 1)
        ],
        dtype=int,
    )
    if not len(ix):
        raise ValueError("No continuous window")
    gross = 1 + np.array([r["returns"] for r in rows])
    inflation = 1 + np.array([r["inflation"] for r in rows])
    if (
        gross.shape != (len(rows), 3)
        or not np.all(np.isfinite(gross) & (gross > 0))
        or not np.all(np.isfinite(inflation) & (inflation > 0))
    ):
        raise ValueError("Invalid returns or CPI")
    # Normalize initial principal to 1. Cash for the first withdrawal is available before entry.
    n = len(ix)
    value = np.zeros((n, 3))
    basis = value.copy()
    cpi = np.ones(n)
    failed = np.zeros(n, int)
    taxes = np.zeros(n)
    costs = np.zeros(n)
    peak = np.ones(n)
    trough = np.zeros(n)
    withdrawal_tax = income if account == "deferred" else 0.0
    taxable = account in ("taxable", "tax-aware")
    cap = gains if taxable else 0.0
    for t in range(years):
        weight = np.array(POLICIES[policy])
        if policy == "glide":
            weight[0] = 0.7 - 0.3 * t / (years - 1)
            weight[1] = 1 - weight[0]
        need = spending * cpi / (1 - withdrawal_tax)
        if t == 0:
            available = np.ones(n)
            value = np.maximum(available - need, 0)[:, None] * weight / (1 + trade)
            basis = value.copy()
            costs += value.sum(1) * trade
        else:
            total = value.sum(1)
            gain_rate = cap * np.maximum(0.0, 1 - basis / np.maximum(1e-30, value))
            # Sell pro rata to fund net spending, then rebalance only if the band is crossed.
            proceeds = 1 - trade - gain_rate
            available = (value * proceeds).sum(1)
            sale = np.zeros_like(value)
            budget = np.minimum(need, available)
            if account == "tax-aware":
                # Sell overweight holdings first, in increasing current tax cost.
                excess = np.maximum(0.0, value - weight * (total - budget)[:, None])
                ids = np.arange(n)
                for col in np.argsort(gain_rate, axis=1, kind="stable").T:
                    rate = proceeds[ids, col]
                    quantity = np.minimum(excess[ids, col], budget / rate)
                    sale[ids, col] = quantity
                    budget = np.maximum(0.0, budget - quantity * rate)
            left = value - sale
            fraction = np.minimum(
                1.0, budget / np.maximum((proceeds * left).sum(1), 1e-30)
            )
            sale += left * fraction[:, None]
            taxes += (gain_rate * sale).sum(1)
            costs += sale.sum(1) * trade
            basis *= np.maximum(0.0, 1 - sale / np.maximum(value, 1e-30))
            value = np.maximum(0.0, value - sale)
            wealth = value.sum(1)
            rebalance = (
                np.max(abs(value - wealth[:, None] * weight), axis=1) > band * wealth
            )
            charge = np.zeros(n)
            for _ in range(50):
                target = (wealth - charge)[:, None] * weight
                delta = np.where(rebalance[:, None], target - value, 0.0)
                tax = (np.maximum(-delta, 0) * gain_rate).sum(1)
                fee = abs(delta).sum(1) * trade
                if np.allclose(charge, tax + fee, atol=1e-13, rtol=1e-12):
                    break
                charge = tax + fee
            else:
                raise ValueError("Funding solver did not converge")
            basis = basis * (
                1 + np.minimum(0, delta) / np.maximum(value, 1e-30)
            ) + np.maximum(delta, 0)
            value += delta
            taxes += tax
            costs += fee
        failed[(failed == 0) & (available < need)] = t + 1
        taxes += np.minimum(need, available) * withdrawal_tax
        returns = gross[ix + t]
        if taxable:
            # Income composition unavailable in the long series. Apply explicit yield scenarios.
            payout = value * np.array([0.02, 0.03, 0.0])
            payout[:, 2] = value[:, 2] * np.maximum(0.0, returns[:, 2] - 1)
            levy = payout * np.array([gains, income, income])
            taxes += levy.sum(1)
            basis += payout - levy
            value = value * returns - levy
        else:
            value *= returns
        if np.min(value) < -1e-12:
            raise ValueError("Unfunded tax")
        costs += value.sum(1) * expense
        value *= 1 - expense
        cpi *= inflation[ix + t]
        balance = value.sum(1) / cpi
        peak = np.maximum(peak, balance)
        trough = np.minimum(trough, balance / peak - 1)
    # Terminal spendable balance after sale, remaining gains and withdrawal taxes.
    terminal = np.maximum(
        0,
        (value.sum(1) * (1 - trade) - cap * np.maximum(value - basis, 0).sum(1))
        * (1 - withdrawal_tax)
        / cpi,
    )
    return dict(
        policy=policy,
        account=account,
        years=years,
        spending=spending,
        band=band,
        expense=expense,
        starts=dates[ix].tolist(),
        first_shortfall=failed.tolist(),
        real_terminal=terminal.tolist(),
        balance_drawdown=trough.tolist(),
        through_final_year_tax=taxes.tolist(),
        through_final_year_cost=costs.tolist(),
        completed=int((failed == 0).sum()),
        windows=n,
        worst_start=int(dates[ix[terminal.argmin()]]),
        earliest_shortfall=int(failed[failed > 0].min()) if failed.any() else None,
        median=float(np.median(terminal)),
        worst=float(terminal.min()),
    )


def sweep(rows):
    return [
        simulate(rows, *args)
        for args in product(
            (30, 40), (0.03, 0.04, 0.05), ACCOUNTS, POLICIES, (0.0, 0.05), (0.001, 0.01)
        )
    ]


def summaries(scenarios):
    return [{k: v for k, v in r.items() if not isinstance(v, list)} for r in scenarios]
