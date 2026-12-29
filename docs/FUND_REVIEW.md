# Research acceptance review

**Keep Covary in research. Do not allocate capital on this evidence.** The software proposes auditable experiments. Its results have not demonstrated executable net alpha, a reliable high Sharpe ratio or a novel market mechanism. This assessment uses the local records and published methods. It does not represent interviews with funds.

## Evidence from the first live service installation

The [first 52 historical research batches](../experiments/autonomy_pilot.jsonl) used 11 distinct feed slots, 11,648 binary specifications and 624 portfolio variants. They included 44 adaptive draws, seven uniform controls and one mutation. They overlapped across assets, dates and derived expressions. Each was reproduced from its local input and saved feature choices. This is an early diagnostic cohort selected for reporting during development.

- Thirteen associations reached replay. Seven were consistent within their own batch, five did not replicate and one lacked data. None cleared the additional search-wide sensitivity rule. Several four-asset panels had no external peers for a separate factor diagnostic.
- Seventeen portfolio choices lost positive gross returns to modeled costs. Sixteen lost before costs. Sixteen had no complete path, two failed stress and one was too short. The stricter screen found zero admissible leads. The first cohort includes pre-correction data. No earlier results were deleted or silently recomputed on improved quotes.
- Trial 26 found a change in the relationship between QQQ direction alignment and SPY's position relative to its previous four returns, conditional on the preceding SPY state. Its search-wide p sensitivity was 0.0603. A pooled log contrast moved from 1.69 to 1.46 after the peer adjustment. Its contemporaneous elements, overlapping windows, stale quotes and common drivers make it unsuitable as evidence of causality. A separate portfolio on these four expressions lost 1.26% gross and 3.20% at 2 bp. These losses are cumulative historical simulations.
- The service found 17 non-session dates in daily sector ETF data and 18 in daily cross-asset ETF data. The corrected snapshots have 2,508 and 2,510 returns per series with no blanks. No open session was filled. This was a data-engineering correction after inspecting failed paths.

## Adversarial experiment

The [initial simulation](../experiments/autonomy_trials.jsonl) and [fresh challenge](../experiments/autonomy_stress.jsonl) together contain 2,560 policy evaluations on 1,280 generated panels. Each pair compares the learning policy with uniform sampling on the same panel. Results count panels with at least one qualifying outcome, not independent discoveries. There were four policy histories of 32 steps per setting. Standard binomial error bars treating all 128 draws as independent would ignore shared policy states.

| Fresh simulation | Metric | Learning / 128 | Uniform / 128 |
|---|---|---:|---:|
| Independent noise | Basic exploratory portfolio screen | 23 | 26 |
| Independent noise | Stricter portfolio screen | 0 | 0 |
| Common shock | Stricter portfolio screen | 0 | 0 |
| Delayed persistence | Stricter portfolio screen | 45 | 20 |
| Reversal | Stricter portfolio screen | 0 | 0 |
| Interaction | Association sensitivity | 81 | 42 |
| Common shock | Association sensitivity | 2 | 1 |

The first screen let through 22/128 adaptive portfolios on pure noise in the initial experiment. A second check was written down before the fresh seeds and required improvement at higher cost against both cash and a simple strategy. The stricter check retained some power against a strong plant. The persistent common-shock results show why an observed interaction can be a poor guide to mechanism even with a small p-value. The adaptive policy improved recovery for these particular planted worlds. It can also make losses worse under reversal. The experiments cannot justify an improvement multiplier in real markets. See the [experimental design and limitations](AUTONOMY_PROTOCOL.md).

## Can a fixed rule beat the learning policy?

After the fresh challenge, I added an exploratory [fixed-rule comparison](../experiments/autonomy_baseline.py) with [all paired results](../experiments/autonomy_baseline.jsonl). It uses new seeds from 3000000, four independent policy histories of 32 panels at each strength, and the same innovations across strengths. Each series combines a Gaussian innovation with a multiple of its own return two days earlier. On the later 1,600 rows, compare the trained portfolio with a fixed cross-sectional portfolio following raw return signs every bar. Both trade with the same delay, exposure limits, turnover accounting and 5 bp one-way cost. The fixed rule directly matches the planted lag and is deliberately difficult to beat. None of this comparison enters training or changes existing grades.

| Synthetic coefficient | Trained, mean bp/day | Fixed, mean bp/day | Trained higher / 128 |
|---|---:|---:|---:|
| 0 | −0.927 | −5.791 | 125 |
| 0.08 | −0.735 | −0.146 | 45 |
| 0.52 | 16.629 | 36.620 | 0 |

These are mean arithmetic returns across panels, in simulated basis points per day. The learner lost less on noise and missed much of the strong planted effect. Neither policy covered costs on average with the weaker plant. A single delayed rule can exploit this known mechanism more effectively than the current search. The earlier recovery counts alone cannot establish a benefit from complexity.

I applied the same fixed control to the saved pilot. All 36 comparable trained portfolios traded less and outperformed that control at 5 bp. Only one had positive net returns at this cost. Trial 6 on 15-minute stocks returned 0.16% cumulatively with only one positive time block out of eight and too few nonzero days to report Sharpe. Without fees the trained portfolio beat the control in 31 of 36. These comparisons show how beating a costly reference can coexist with losing money. The app reports gross returns and turnover for this reason.

## First prospective registration

Trial 56 locked a dispersion rule on 27 December 2026 UTC, before its own historical replay. It compares absolute returns to trailing average absolute returns over six bars for XLE, 24 for XLK, 16 for XLU and four for XLY. It updates every 12 daily bars. The reserved window runs from 28 December 2026 inclusive to 28 June 2027 exclusive. The first return is discarded and the indicators warm up within that window. This is an unscored local paper study. It is outside the first 52 batches. No allocation decision follows from registration.

## What would block adoption by an investment team

| Risk | Change implemented here | Evidence still missing before reliance |
|---|---|---|
| Endless search manufactures high Sharpe | Record full family counts, selection attempts, failed rules and future locks. Weight the sensitivity check by chronological trial ID. | Independent, externally timestamped campaigns, accounting for earlier discretionary research, effective trial dependence and a selection-adjusted Sharpe analysis. |
| Repeated inspection contaminates evaluation | Split training, policy feedback and later replay. Commit feedback first. The sampler has no query for replay outcomes. | A separate custodian and physically isolated data. Window overlap and privileged local edits remain possible. |
| Non-executable timing | Delay entry and stress an additional bar. Separate contemporaneous associations from portfolio tests. | Point-in-time receipt times, bid/ask quotes, auctions, decision latency, venue routing, partial fills and rejected orders. |
| Cost, capacity and financing | Charge turnover including switches, drift and liquidation in four scenarios. | Empirical spreads and impact by instrument, size and time, ADV limits, fees, borrow, FX rolls, funding and collateral. The cost grid is illustrative. |
| Common risk, data snooping and factor exposure | Stress against raw reversal, cash and a peer factor outside the source quartet. | Risk-model attribution, sector, beta, duration, currency and liquidity controls. Equal gross long and short weights do not neutralize factors. |
| Stale calendars and prices | XNYS session alignment, gap masks, delayed refresh and retained panel fingerprints. | Exchange-specific listing histories, corporate actions, vendor corrections, halt flags, dividend treatment, delistings and independently reconciled point-in-time prices. |
| Selection of today's survivors | Explicit fixed datasets and universe labels. | Historical membership, failed securities, investability filters known on each date and replication across other markets. |
| Nonstationary effects and dependence | Chronological splits, reversal tests, eight date groups for portfolio tests, HAC volatility and suppressed short-sample Sharpe. | Power under weaker plants, multiple regimes, liquidity shocks, tail scenarios and independent replication. The binary verifier can still split sessions into row groups. |
| Hidden model drift | Stored family, parents, proposal seed, input hash, training choices, frozen rules, replay and stress evidence. | Versioned runtime images per trial, signed immutable logs, formal model review and separation of operator privileges. |
| Operational fragility | User launch agent, singleton lock, pause, restart, replay, storage guard, read-only MCP and a native log. | Always-on host, failure notifications, backup restoration drills, provider budget monitoring, redundancy and service-level guarantees. |
| Weak research diversity | Six proposal families, multiple time scales, mutations, uniform controls and independent simulators. | Broader data modalities, deeper economic hypotheses, more independent markets and evidence the policy generalizes beyond strong synthetic mechanisms. |
| Capital safety and compliance | No trade credentials or order path. | Broker reconciliation, permissions, independent risk limits, compliance, licensing, pretrade controls and kill switches. |

**The practical research priority is better market observations.** Collect point-in-time quotes with exchange and receipt timestamps, compare fills at plausible order sizes, and replicate across a separately maintained universe before adding more optimizer capacity. A high backtest ratio on the current panels would not resolve these shortcomings.

## Literature applied

- [Bailey and López de Prado on the deflated Sharpe ratio](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551) and [Harvey, Liu and Zhu on multiple testing](https://www.nber.org/papers/w20592) motivate retaining attempts and treating the highest backtest ratio skeptically. Covary reports an HAC-based historical ratio and a separate grouped sensitivity. It does not compute a deflated Sharpe.
- [Lo on Sharpe estimation](https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios) and [Newey and West on autocorrelation-consistent covariance](https://www.nber.org/papers/t0055) motivate attention to serial dependence. A short estimated lag cannot eliminate structural breaks.
- [Frazzini, Israel and Moskowitz on trading costs](https://www.aqr.com/Insights/Research/Working-Paper/Trading-Costs-of-Asset-Pricing-Anomalies) motivates modeling implementation costs. Their execution data do not validate the illustrative basis-point assumptions here.
- [Lo and MacKinlay on nonsynchronous trading](https://www.nber.org/papers/w2960) and [Hou, Xue and Zhang on anomaly replication](https://www.nber.org/papers/w23394) inform the concerns about timing, universe construction and replication.
- [Gu, Kelly and Xiu on empirical machine learning](https://www.nber.org/papers/w25398) motivates testing interactions against simpler models. Their conclusions do not establish a result at these frequencies. [Agrawal and Goyal](https://proceedings.mlr.press/v23/agrawal12) provide the exploration idea, without a guarantee for reused financial observations.
