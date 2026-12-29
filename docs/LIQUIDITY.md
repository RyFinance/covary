# Liquidity and independent evidence

## What happened on market data

At the December 27, 2026 UTC snapshot the service covered 73 distinct symbols in 17 feeds. There were 512,015 closing-price cells and 507,039 usable adjacent returns, overlapping across instruments and frequencies. There were 315,557 aligned bars with valid open, high, low, close and positive volume. Of those, 9,072 also included trade count and volume-weighted average price. No observed bid/ask was available. The Massive account returned HTTP 403 on quote and individual trade probes. Aggregate bars still worked. No account change was made.

The [protocol](LIQUIDITY_PROTOCOL.md) specified two driver selections for each US-listed target basket. [All 96 evaluations](../experiments/liquid_pilot.jsonl) use the 32 saved paired panels C131–C162. A driver can repeat where there is only one compatible choice. Scores use the later half of each panel. Days, symbols, formulas and regimes overlap. Previous historical work and four integration smoke tests preclude any claim of fresh validation. V4 was a follow-up prompted by the earlier simulated losses.

| Historical diagnostic | Price only v2 | Expanded v3 | Expanded with price proposals v4 |
|---|---:|---:|---:|
| Specifications including challenger fits | 9,135 | 20,577 | 29,928 |
| Development passes out of 32 | 3 | 6 | 6 |
| No portfolio out of 32 | 15 | 21 | 21 |
| Positive cumulative return at 5 bp one way | 0 | 3 | 3 |
| Positive under the $10,000 scenario | 0 | 3 | 3 |
| Lower forecast error than own-history control out of 90 | 15 | 19 | 18 |
| Median reduction in forecast error | −1.04% | −2.19% | −2.21% |
| Grouped forecast positives | 0 | 0 | 0 |
| Research leads | 0 | 0 | 0 |

**The expanded learner did worse on median forecast error.** Each version produced 48 inconclusive forecast checks and 42 with too few days. The broader search also consumed more fits. These are whole-system comparisons with unequal budgets. The observed count of positive simulations does not establish predictive superiority. All three positive v4 portfolios failed the timing placebo, stable forecast improvement and grouped evidence checks.

For example, C131 used the trailing rank of a lagged SMH trading-volume shock to forecast half the EWT minus EWA return difference. Its historical cumulative scenario returns were +3.43% at $10,000 and +3.08% at $100,000. At $1 million, 22 of 42 order legs exceeded the volume cap. The app withholds that return. One extra bar of execution delay also defeated this candidate. The example illustrates rejection and scale sensitivity. No live trading, causal explanation, originality or independent profitability was demonstrated.

## What changed

- The service adds fixed daily baskets of country, industry, rates and credit, style and resource ETFs. The selected universe can have listing, survival and availability bias. It does not reconstruct historical constituents. USD and common equity exposures remain plausible. Crypto is outside the automatic loop.
- The price archive remains separate. Aggregate data must match the instrument, timestamp and close. Missing fields stay unavailable. The cross-market study saves links to immutable compressed input records. The optional [Massive quote endpoint](https://massive.com/docs/rest/stocks/trades-quotes/quotes) samples at most the last minute of a recent five-minute index bar per symbol per day. A single sample cannot describe depth, latency, order flow or fills.
- The new grammar combines volume and trade-count shocks, bar shape, close versus VWAP and optional spread with trailing rank, change, decay, standardized deviations, normalized differences and correlations. V4 also proposes price-only finalists. It counts the entire v2 search. It ranks candidates using two expanding training validations and a complexity penalty. This is adaptive model selection within training. A separate feedback block determines portfolio eligibility. The final historical half never selects weights or parents. Ordinary studies and old equation studies retain their prior definitions.
- Entry uses decision-bar information for a $5,000 reference leg and a minimum 10 bp round trip. A weaker same-direction signal may maintain exposure above one quarter of the entry threshold. Rebalance at the following close. The first return ends two bars after the decision. The same order policy is stress-tested at three sizes. Estimated one-way cost equals sampled half-spread when available, otherwise 5 bp, plus 1 bp and half the fractional high-low range times the square root of requested participation. A single leg above 1% of reported bar volume invalidates that size. These are transparent sensitivity assumptions. They omit borrow availability, financing, routing, auctions, queues, partial fills and calibrated market impact.
- Daily cross-market plans register before their first historical replay. The deployed first eligible plans were v4, following the challenger amendment. V3 remains a historical comparator. C131, C135, C136, C138, C139, C140, C143 and C146 start December 28, 2026 UTC and end before December 28, 2027 UTC. Every forecast finalist remains eligible for scoring even if no portfolio passed. The original six-month studies 56 and 59 remain separate. Both sets are pending.

The annual ledger stores the first accepted daily sample observed one to three UTC calendar days later. It never overwrites that vintage. The service waits three days beyond the exclusive end, requires complete joint XNYS coverage and at least 200 sessions, checks method and data hashes, then closes once. An incomplete accepted sample, outage, changed definition or missing history can make a study unavailable. The studies share data and a machine. Code fingerprints cover scoring sources, not the interpreter, upstream data collection or third-party libraries. Local sealing prevents normal feedback and interim scores. It cannot prevent privileged edits, prevent other research from using newly public prices, or confer independent custody.

## Controlled evidence

The [initial 224 simulations](../experiments/liquid_challenge.jsonl) exposed a regression. V3 recovered 11 of 16 product plants and 14 of 16 regime plants, compared with 14 and 16 for v2. It found 16 volume plants where v2 found zero. Both recovered all 16 linear plants and produced zero portfolio leads under noise, contemporaneous shared shocks and replay reversal.

The [336 follow-up evaluations](../experiments/challenger.jsonl) used separate seeds. Counts below measure portfolio leads, not exact formula identification. The signals are deliberately strong. Even 0/16 false leads leaves a one-sided 95% binomial upper bound of about 17% within an independently repeated scenario.

| Follow-up, 16 histories per row | v2 | v3 | v4 |
|---|---:|---:|---:|
| Linear | 16 | 16 | 16 |
| Product | 14 | 13 | 14 |
| Regime | 15 | 16 | 16 |
| Volume | 0 | 16 | 16 |
| Noise, shared shock, reversal, each | 0 | 0 | 0 |

An initial attempt stopped on a missing v4 round-trip setting. The next run accidentally withheld aggregate fields from v4 in the test harness. Its [invalid output](../experiments/invalid_challenger_missing_tape.jsonl) is excluded from all counts. After fixing the harness we repeated the follow-up seeds and added regression tests. This correction is not another independent experiment.

## Sensitivity at the deployed research depth

The [extra diagnostic](../experiments/liquid_stress.jsonl) changed only the study index on the 112 follow-up v4 trials. Fits, forecast lifts, portfolio returns and execution outcomes matched exactly. Lead recovery dropped from 62/64 to 23/64 for the four strong plants combined. At index 166 the linear, product, regime and volume worlds produced 10, 4, 3 and 6 leads respectively. None of the 112 trials passed the separate grouped forecast screen. A trade screen can pass despite failing that stricter forecast test. Report both.

The portfolio test splits returns into eight groups of at least ten days each. For index i the critical value uses a two-sided t distribution with seven degrees of freedom at probability 0.05 / (2 × i × (i + 1)). The portfolio hurdle rose from 3.34 to 16.01 standard errors. Forecasts use three reserved indices per study, reaching about 22 standard errors by C166. Both halves must also be positive. Dependence and repeated overlapping histories make this a model-dependent sensitivity analysis. The separate screens do not provide joint control over every adaptive research decision. The schedule has poor power late in a campaign. Interpreting every failure as absence of a relationship would be wrong. We retained the thresholds and surfaced them alongside the observed statistic in the app and MCP. A new inferential design needs its own prospectively declared family and independent observations.

On 64 new clustered, heavy-tailed simulations with activity-related volume and no lagged conditional mean, 13 passed development, 62 produced a portfolio and none produced a lead or grouped forecast positive at the easier index 1. Even under independent replicates the one-sided 95% upper bound for the lead probability in this particular world is about 4.6%.

## Reproduction and access

Use the locked environment from the README. The synthetic commands regenerate their named JSONL outputs from fixed seeds. The pilot command reads the existing database and checks every v4 study against its recorded plan, forecasts and audit before exporting all arms. Only the original private library contains the matching licensed provider snapshots. The public summaries omit raw prices. Do not launch a second cohort as a substitute for reproduction.

```sh
.venv/bin/pytest -q
.venv/bin/python -m experiments.liquid_challenge
.venv/bin/python -m experiments.challenger
.venv/bin/python -m experiments.liquid_stress
.venv/bin/python -m experiments.liquid_pilot
.venv/bin/python -m triptych.autonomy check-link 131
```

In the Mac app use Discovery → Cross-market → C131 → Reproduce. Use Liquidity for field coverage and Future tests for the sealed inventory. Read-only MCP clients expose these through discovery_status and cross_market_evidence. Reconnect a long-lived client after updating the package.
