# What evidence can this verifier establish?

The target is a difference between two log odds ratios among **observed binary events**. The hypothesis is narrow enough to test without predicting prices. Read the [recorded outcomes](VERIFICATION_RESULTS.md), [original commitments](VERIFICATION_PROTOCOL.md) and [JSON contract](VERIFICATION_HANDOFF.md) together. Both real examples are repeatable historical diagnostics. There is no prospective result yet.

| Claim | Evidence required | What v1 supplies |
|---|---|---|
| An algorithm noticed something | Recorded search space, parameters, ranking and all submissions | Frozen prefix report |
| An association persists in later observations | Direction fixed before opening, defensible sampling assumptions, multiplicity and stability checks | Diagnostic consistency, or conditional support only under genuine prospective custody |
| Predictive information | Inputs available at forecast origin, frozen forecast function, paired loss differences versus credible live baselines with serially valid inference | None. A lagged C still leaves A and B simultaneous |
| Plausible causal mechanism | Temporal ordering, an identification strategy, alternative mechanisms, falsification tests and external evidence | Sensitivity checks only |
| Economic value | Feasible decision, risk, financing, release delay, costs, market impact and independent net utility | None |
| Scientific priority | Defined contribution, search of relevant terminology, prior datasets and methods, specialist review and independent replication | Related work only. No priority claim |

## Why split the process?

[Harvey, Liu and Zhu](https://www.nber.org/papers/w20592) explain why a familiar threshold loses its meaning in a large financial search. [Sullivan, Timmermann and White](https://www.kevinsheppard.com/files/teaching/mfe/advanced-econometrics/Sullivan_Timmermann_White.pdf) evaluate trading rules relative to the full rule universe. Testing the winner as if specified in advance discards that information. Even a commercial [research guide](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/research-guide) that explicitly discusses overfitting cannot, by advice alone, count copies of a notebook, alternate data vintages, private previews or abandoned runs. This is a workflow failure mode, not a claim about a vendor's internal controls.

[Dwork et al.](https://arxiv.org/abs/1506.02629) analyze adaptive reuse. A red/green signal leaks information too. This design spends each future interval once and releases the whole family together. It makes no reusable-holdout guarantee. Follow [preregistration practice](https://www.cos.io/initiatives/prereg) by publishing the hypothesis family, timing, transformations, exclusion rules, error budget and analysis code before outcomes. Disclose every exploratory iteration and failed registration.

## What is tested?

For each frozen triple, define A, B, C by strict threshold exceedance in the [event grammar](ENGINE_HANDOFF.md). Zero joins non-positive. Lag means one original row. Never fill gaps. With counts indexed 4A + 2B + C, the signed contrast is

```text
theta = log OR(A,B | C=1) - log OR(A,B | C=0)
estimate = sum_i d_i log(count_i + 1/2)
d = (-1, 1, 1, -1, 1, -1, -1, 1)
```

In a positive 2×2×2 distribution, zero contrast is [homogeneous association](https://online.stat.psu.edu/stat504/Lesson10). Pairwise associations may be large. Neither the binary restriction nor rejection identifies independent innovations, an underlying continuous interaction or a direction of influence. [Dichotomization can itself induce interactions](https://pubmed.ncbi.nlm.nih.gov/19692723/). The half-count matches the discovery scale and regularizes the log. It does not manufacture support.

1. The verifier validates chronological order, names, the discovery fingerprint, grammar size 8 × (choose(P,3) + P × choose(P,2)), pipeline counts, unique IDs, submitted thresholds, prefix cell counts and signed effects. It implements event encoding independently. It archives the whole supplied report, including near misses. A malformed family fails closed. Uninterpretable individual claims remain in the denominator. The verifier cannot know if someone hid other searches. The custodian must audit the run history and reproduce the prefix search before registration.
2. Drop the first floor(√n) later rows. This expanding buffer costs a vanishing fraction as n grows. It reduces short-range dependence across the selection boundary and discards a possible boundary price return. It cannot eliminate long memory. Divide remaining calendar rows into eight contiguous groups differing by at most one row. Restart any lag inside each. No row compression for missing entries. Preserve dates, counts and estimates even for sparse groups.
3. Use the equally weighted mean of eight estimates, with standard error equal to their sample standard deviation divided by √8. Use a two-sided Student t reference with seven degrees of freedom, following the [group estimator approach of Ibragimov and Müller](https://www.princeton.edu/~umueller/tstat.pdf). Eight is a prechosen compromise between enough periods to estimate variation and long blocks for within-period dependence. For 3,200 rows this gives about 400 per group, 50 per cell under balanced independence. Require every cell in every group to have at least five observations and require nonzero variation. Five is a sparse-table guardrail, not a proof of normality. This can miss rare and nearly deterministic effects. A pooled contrast is descriptive and can differ from the mean.
4. Validity needs approximately independent, approximately normal group estimates of a common contrast under the null, with negligible smoothing bias. Weak dependence can support that approximation in long groups. Arbitrary serial dependence, common persistent regimes, structural breaks, severe skew and selective availability can invalidate it. Unrestricted row shuffles would impose exchangeability, a known [permutation-test pitfall](https://arxiv.org/abs/2009.03170). The [stress experiments](VERIFICATION_RESULTS.md) demonstrate an actual failure.
5. For m submitted claims, multiply two-sided p-values by m, capped at one, and use individual interval tail probability alpha/m. Bonferroni handles dependent candidates when marginal tests are valid. Require the confidence interval to exclude zero in the discovery direction. Multiplicity is charged even for unsupported and insufficient submissions. No inference for an empty family. The discovery ranking and gains have no inferential standing. Conditional on an independent future block and frozen search, it is the m claims given access to that block that need simultaneous coverage. Counting thousands of untouched training alternatives a second time is unnecessary under that assumption. If any later outcomes affected selection, this argument fails. No correction based on m rescues that leak.
6. Downgrade a passing result to fragile if either half-period mean or the pooled estimate loses the direction. Repeat the pooled sign check within four strata of nonmember series. Split their contemporaneous median return at zero and their median absolute return at its prefix median. Require all peers observed and five observations in all eight cells of each stratum. Missing controls also make a passing result fragile. These are descriptive vetoes. A sign check lacks the power to exclude a common driver, and conditioning can introduce collider bias. No p-values are attached to the strata.
7. The estimand concerns observed triples only. Flag incomplete observation. Bound the pooled effect by allowing each missing triple to occupy any cell, even if some components are known. To maximize, assign only to positive-weight cells and raise the smallest counts first by concavity of log. Reverse signs to minimize. These are outer bounds on completion, with no sampling coverage. They exclude mechanically unavailable group lags. A complete-case result never authorizes inference to missing assets, delisted securities or unobserved sessions.

## Running under independent custody

The app uses only historical or simulation replay. See the [integration example](CONTRACT.md). For prospective evaluation, provide a trusted, separately administered environment. This Python library is not a sandbox. Use a clean verifier installation and JSON files across the boundary. No discovery plugins, pickle payloads or discovery-controlled processes should run inside it. Give discovery read access only to the prefix. Never expose interim counts or scores.

```python
from verification import freeze, register, evaluate

# Custodian process, before the first future session
plan = freeze(full_search, prefix_dates, names, prefix_returns, provenance=audit)
number = register(plan, future_dates, ledger=registry_path)
# Archive plan, future_dates, number, source snapshots and pinned environment externally.
# Later, after the final session and publication of the approved vintage
report = evaluate(plan, future_dates, names, future_returns, ledger=registry_path)
```

Set audit.kind to prospective. Supply nonempty source, custodian, calendar_policy, availability, universe, search_history, vintage and registration_reference strings. Use evidence references, not merely assertions. For each field document actual histories including all attempted universes, parameters and abandoned research paths, ex ante membership and exits, corporate actions, time zones, point-in-time releases and revision policy. Freeze an explicit future calendar. Keep closures as NaN when appropriate under the registered rule. Verify the provider, snapshot and publication lag independently. Never select a new vintage after examining results. A current list of survivors cannot validate claims about a historical opportunity set.

- Registration requires a nonfuture prefix and strictly future dates by UTC day. Use **one** protected SQLite file per research program across all markets, teams and renamings. Intervals must advance beyond all previously reserved dates. Plan, code digest, full calendar and family number are bound. Registration spends alpha = 0.05 / (k × (k+1)) for family k starting at 1. The series sums to 0.05. The union bound across families requires valid conditional p-values for each fresh evaluation. A repeated diagnostic has no such guarantee.
- After the last date the first opener atomically marks the registration spent before validating observations. Concurrent and later calls cannot retry. Store the complete JSON outcome or failure type. A crash can leave a spent entry. Publish it as such. Inspect all states with `SELECT number, plan_id, first, last, registered, opened, state, outcome FROM registry ORDER BY number`. Preserve the data files separately with hashes. Empty families, failed openings and abandoned reservations stay visible.
- Lock the deployment, interpreter, NumPy, filesystem permissions and clock. Publish timestamped commitments and back up the ledger independently. Local checksums detect drift, not malicious replacement. Anyone controlling the code, clock, inputs or database can bypass a local library. Neither a forged provenance declaration nor a fresh database establishes independence. A failed custody audit requires diagnostic-only interpretation even if a result says supported.
