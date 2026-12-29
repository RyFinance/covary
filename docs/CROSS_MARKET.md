# Cross-market research protocol

For current aggregate fields, versions 3–4, size-dependent cost scenarios and prospective testing, see [Liquidity and independent evidence](LIQUIDITY.md). The cohorts below retain their original rules.

## First diagnostic cohort

Use the first 36 persisted cross-market studies, three passes over the twelve real target feeds, with seeds starting at 85000. Rotate through compatible driver baskets deterministically. Keep every attempt including unavailable paths. Reproduce from the two saved snapshots. Record all three regime fits per distinct expression and pair, including sparse fits. The same expressions can recur across studies. Report development screens and replay leads separately. This reuses known histories, so even a passing study remains exploratory. Nothing from this experiment can change a registered forward study.

## Independent simulation challenge

Use seeds 76000 through 76031 in six synthetic settings, paired on the same panel and target pairs. Compare the evolved regression with the same learner limited to raw external inputs. Both can choose quiet, active or all windows. Each independent simulation starts a new study at index one and has no inherited tree. Count screens and research leads per 32 trials. These are diagnostics of the method, with different search budgets in the two arms. There is no claim of a simultaneous error rate across simulations.

Generate 3,200 rows of independent Gaussian innovations. Include pure noise, a shared contemporaneous shock, delayed linear transmission of a bounded driver, a delayed product of two drivers, a sign switching every 80 observations with a common volatility change, and a sign reversal at replay. Planted signals affect different targets in different directions with deliberately strong coefficients at two and three bars. The lab should be able to fail when regimes reverse. Power against strong plants does not imply power at market strengths.

## Second pass after the initial cohort

In the first 36 studies turnover erased all 17 positive gross results at 5 bp. Keep those plans under version 1. In version 2 both learned and self-only positions remain flat unless the absolute predicted spread return exceeds 10 bp, an illustrative round trip at the existing 5 bp one-way assumption. Record the gate in every fitted model. A model that stays in cash receives no credit. Use new simulation seeds 77000 through 77031 with the same settings. For real historical diagnostics, take three more passes in the same order starting at seed 86000. These re-use observations and incorporate a change suggested by the initial results. Do not interpret differences as an independent confirmation.

## How to inspect the live work

Open Discovery with ⌘D and click **Cross-market**. Each C number is a separate study ID. C59 and ordinary trial 59 are unrelated. Select a row to stop following the log. The right pane shows forecast comparisons, execution assumptions, blended positions, checks and failure reasons. **Reproduce** rebuilds the study from its saved pair of inputs without downloading quotes. **Data flow** describes the current twelve feeds. Its gap count includes scheduled overnight breaks. Requests and received bytes are cumulative since metering began. A fresh MCP session exposes `cross_market_log`, `cross_market_evidence` and the extended `discovery_status`.

Each ordinary batch schedules a separate study for the same target, rotating the least-tested compatible external feed first. For each study the application stores two input hashes, the seed, any parent terms, trial counts, fitted formulas, development scores, weights and replay diagnostics. The learner uses the development ledger. It inherits only from a successful development result with the same two input hashes, leaving one quarter of draws without that inheritance. Repeated, inherited and overlapping fits count toward workload and are dependent.

## Method

1. Intersect date ranges at equal frequency, retain the target's dates and exclude shared instruments from the drivers. Missing matching quotes remain unknown. Use an additional one-row driver lag for daily FX crossings. Daily timestamp labels do not establish actual receipt times. Intraday equity bars use regular US sessions. The first half is development. Its first three quarters train models, its remaining quarter selects a portfolio. The second half is historical replay. Rebuild features separately inside each block.
2. Shuffle targets into up to three disjoint pairs. Predict half their return difference two bars ahead. The self model uses an intercept and current half-spread. The augmented model adds a symbolic expression, projected off that self regressor in training. Driver leaves are tanh of 100 times fractional return. Mutate expressions with addition, subtraction, products, absolute value, trailing means and lags. Use two selection rounds and at most six operator nodes. Retain the strongest training fit per pair by partial squared-error reduction times usable sample count. Scores depend on search breadth.
3. Fit full, quiet and active subsets separately. The activity measure is the six-bar trailing mean of cross-sectional mean absolute target returns. Freeze its training median. This partitions market activity and does not estimate a latent state or the probability of a structural break.
4. Compare forecast errors against the self model on identical eligible rows. A separate grouped check records daily loss differences for every finalist, including those too expensive to trade. This forecast diagnostic was added after the initial portfolio study and is exploratory on the 72 pilot records. It allocates three study slots per batch in its own sensitivity calculation. A positive display value means smaller mean squared error. It does not establish causality.
5. Directional votes form a half-long, half-short position per pair. A decision at t can first earn the return ending at t+2. Check development outcomes against cash and a matched self-only strategy at 5 bp per unit turnover. Require positive forecast improvement, usable observations and measurable variation. Among passing pairs, reject additions with absolute development daily return correlation of 0.70 or higher. Average equal and inverse-volatility weights. When none passes, retain a rejected diagnostic combination where possible. Store the plan before scoring the later half. No new cross-market study can register a forward experiment.
6. Stress the combined strategy against the self benchmark, 10 bp one-way costs, another bar of execution delay, an equal-weight target market exposure diagnostic, 19 time shifts of the position sequence among sessions of the same length and eight grouped return comparisons. Shifts can repeat. They are negative controls, not exact permutation inference. Insufficient dates, missing exposed returns and failures remain visible. Sharpe and drawdown use 2 bp and the rule in [Autonomy](AUTONOMY.md). No deployed order path exists.

## Results

The [first simulation](../experiments/cross_market.jsonl) and [cost-aware follow-up](../experiments/cross_cost.jsonl) contain 768 evaluations, 106,938 attempted fits in total. Each cell reports leads out of 32 panels.

| Synthetic setting | v1 raw | v1 evolved | v2 raw | v2 evolved |
|---|---:|---:|---:|---:|
| Independent noise | 0 | 0 | 0 | 0 |
| Shared shock | 0 | 0 | 0 | 0 |
| Persistent transmission | 32 | 32 | 32 | 32 |
| Nonlinear product | 0 | 26 | 0 | 25 |
| Regime switch | 32 | 32 | 31 | 31 |
| Reversal on replay | 0 | 0 | 0 | 0 |

The product lies inside the grammar and is very strong. The baseline cannot directly represent it. The study demonstrates capability under that design. It provides no evidence that the larger search is generally superior. The two arms are paired within each version. Versions have different seeds.

The [real historical pilot](../experiments/link_pilot.jsonl) used 19,923 fits in 72 studies. Thirty-one initial audits encountered a NumPy integer serialization error. The original error messages remain alongside the completed records. The repair converted the placebo count to a Python integer, verified unchanged plans and replayed the same IDs. All 72 were reproduced from the saved inputs.

| Historical outcome | v1 | v2 |
|---|---:|---:|
| Development passes | 4 | 1 |
| Multi-pair combinations including diagnostic failures | 24 | 10 |
| Missing exposed returns | 5 | 0 |
| No usable combination | 0 | 23 |
| Positive cumulative gross result | 17 | 8 |
| Positive cumulative result at 5 bp | 0 | 1 |
| Research leads | 0 | 0 |

Of 198 finalist forecasts only 21 reduced squared error on replay. The grouped comparison was inconclusive on 102 and lacked enough dates on 96. C59 was the only positive result at 5 bp. Its cumulative simulated return fell from 29.78% gross to 0.99% at 5 bp and −21.42% at 10 bp. It failed development, predictive comparison, additional delay and grouped uncertainty checks. Nothing here demonstrates deployable alpha. Daily FX and equity closes, fixed surviving universes, no actual spreads or fills, overlapping history and operator access to the records remain material limitations.

## Reproduction

Run from the checkout. The simulation commands need no market subscription. Rebuilding the historical pilot requires this installation's saved snapshots and original study IDs.

```sh
.venv/bin/python -m experiments.cross_market
.venv/bin/python -m experiments.cross_market --cost-aware
.venv/bin/python -m experiments.link_pilot
.venv/bin/python -m triptych.autonomy check-link 59
.venv/bin/pytest -q
```
