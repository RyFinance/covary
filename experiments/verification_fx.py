"""Post-hoc explanation checks for the public H.10 replay. No decision changes."""

import json
from pathlib import Path

import numpy as np

from triptych.panel import Input, parse
from verification.statistics import effect, table
from verification import evaluate, freeze

DRAWS = 2000
ROOT = Path(__file__).parent


def pooled(x, cut):
    valid = x[np.isfinite(x).all(axis=1)]
    return table(
        (valid[:, 0] > 0) * 4 + (valid[:, 1] > 0) * 2 + (abs(valid[:, 2]) > cut)
    )


def gaussian(groups, fits, cut, seed):
    rng = np.random.default_rng(seed)
    values = []
    for actual, training in zip(groups, fits, strict=True):
        complete = training[np.isfinite(training).all(axis=1)]
        factor = np.linalg.cholesky(np.cov(complete.T))
        x = rng.normal(size=(DRAWS, len(actual), 3)) @ factor.T + complete.mean(axis=0)
        codes = (x[:, :, 0] > 0) * 4 + (x[:, :, 1] > 0) * 2 + (abs(x[:, :, 2]) > cut)
        counts = np.bincount(
            (codes + 8 * np.arange(DRAWS)[:, None]).ravel(), minlength=8 * DRAWS
        ).reshape(DRAWS, 8)
        values.append([effect(row) for row in counts])
    estimates = np.mean(values, axis=0)
    return dict(
        draws=DRAWS,
        mean=float(estimates.mean()),
        quantiles_025_50_975=np.quantile(estimates, [0.025, 0.5, 0.975]).tolist(),
    )


def main(search):
    data = Input.demo()
    panel = parse(data)
    plan = freeze(
        search,
        *panel.block(),
        provenance=dict(kind=data.kind, source=data.source["source"]),
    )
    replay = evaluate(plan, *panel.block(later=True))
    [verdict] = replay["verdicts"]
    [candidate] = search["candidates"]
    assert candidate["id"] == "5042d0898db20f91d57a"
    cut = candidate["spec"]["events"][2]["threshold"]
    cols = [panel.names.index(s) for s in ("NOK", "SEK", "GBP")]
    train = panel.block()[2]
    later = panel.block(later=True)[2][replay["embargo"] :]
    groups = np.array_split(later[:, cols], 8)
    counts = sum(pooled(x, cut) for x in groups)
    assert counts.tolist() == verdict["counts"]
    odds = [
        float((a + 0.5) * (d + 0.5) / ((b + 0.5) * (c + 0.5)))
        for a, b, c, d in counts.reshape(4, 2).T
    ]

    # Equal-weight log basket of nonmembers. Match available rows across controls.
    peers = [i for i in range(len(panel.names)) if i not in cols]

    def features(x):
        logs = np.log1p(x)
        f = logs[:, peers].mean(axis=1)
        return np.column_stack([np.ones(len(f)), f]), logs[:, cols]

    design, y = features(train)
    ok = np.isfinite(np.column_stack([design, y])).all(axis=1)
    fit = np.linalg.lstsq(design[ok], y[ok], rcond=None)[0]
    z, obs = features(later)
    valid = np.isfinite(np.column_stack([z, obs])).all(axis=1)
    adjusted = {
        "same_rows": obs,
        "basket_numeraire": obs - z[:, 1:],
        "prefix_residuals": obs - z @ fit,
    }
    stress = {}
    for key, values in adjusted.items():
        x = np.expm1(values[valid])
        row = pooled(x, cut)
        stress[key] = dict(counts=row.tolist(), effect=effect(row))
    return dict(
        snapshot_sha256=data.source["sha256"],
        replay=replay,
        odds_ratios=odds,
        post_hoc=dict(
            gaussian_prefix=gaussian(groups, [train[:, cols]] * 8, cut, 310),
            gaussian_later_group_fits=gaussian(groups, groups, cut, 311),
            basket=stress,
        ),
    )


if __name__ == "__main__":
    # Authenticate the entire submitted family, including the one qualifying spec.
    from discovery_engine import discover

    search = discover(*parse(Input.demo()).block())
    result = main(search)
    (ROOT / "verification_fx.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(result["odds_ratios"], result["post_hoc"])
