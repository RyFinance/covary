# What the forecast experiments support

**The useful signal to investigate further is the size of a move. A reliable directional edge has not been demonstrated.** Chronos-3 Base remains an optional comparison. The smaller models can still win, and the lab can decline to prefer any learned model. Nothing in this report establishes trading profitability, causal influence, priority or a general model ranking.

## BTC and three other crypto assets

The London Strategic Edge snapshot contains 24,480 five-minute closes per symbol from October 1 through December 24, 2026 UTC. The four assets are BTC/USD, ETH/USD, SOL/USD and XRP/USD. All 24,479 returns per series were available. The prefix ended at the bar labelled November 12, 11:55 UTC. Scores below use **the same 1,024 later forecast origins** for every method, with target bars from November 12, 22:40 through December 24, 23:55 UTC. All thresholds, validation scores, model choices and abstentions were frozen on the prefix.

BTC's size event was an absolute five-minute return above **0.03652%**. The model estimated the probability of crossing this threshold. Loss is the mean squared error of that probability, also called Brier loss. Lower is better.

| BTC model | Up | Above size threshold |
|---|---:|---:|
| Frozen event rate | 0.249724 | 0.206257 |
| BTC history and calendar | 0.249626 | 0.162336 |
| Prefix selection | 0.249724 | 0.164051 |
| Chronos-3 Base | 0.254238 | 0.149404 |
| Rolling frequency over 128 bars, added later | 0.249435 | 0.152584 |
| Decaying frequency with 12-bar half-life, added later | 0.256240 | 0.151957 |

The prefix selected rate for BTC direction and the BTC model with SOL added for size. On the full 12,129 eligible one-step replay observations, the latter had loss 0.17163 versus 0.17044 for BTC history alone. Adding SOL failed this comparison. Do not mix the full-replay scores with the sampled comparison.

**Direction.** Chronos had higher error than rate and history for all four crypto assets. Its BTC directional error was about 1.8% higher than BTC history. There is no basis here for a buy or sell signal.

**Size.** BTC history lost to Chronos in all eight date groups. The equally weighted group gain was 0.01277 with a within-panel family interval of [0.00310, 0.02244]. The corresponding 24-comparison adjusted p was 0.00995, versus 0.00914 against rate and 0.00617 against the prefix winner. The per-observation reduction against history was about 8.0%. ETH, SOL and XRP had smaller losses with Chronos than with their own histories, with inconclusive adjusted comparisons. The nominal central 80% prediction interval for BTC covered 83.0% of returns.

**Two reasons to be cautious.** The BTC size event occurred on 80.76% of sampled bars, up from 58.20% in the training sample. The Chronos 50% decision rule obtained the same hit rate as always saying yes. An adaptive estimate can capture much of the change. The additional decaying-frequency control reduced the relative loss advantage to about 1.7%, with Chronos ahead in five of eight groups. Those controls were added after inspecting the original result. They are diagnostics only. Also, multiplying the largest required adjusted p by nine for the nine inspected panels gives 0.0896. The result fails that broader 5% sensitivity check. This multiplier cannot account for earlier research choices, pretraining, future revisions or deleted runs.

## All nine historical panels

The [complete aggregate record](../experiments/forecast_results.json) includes every job, family size, sample count, available group contrasts, losses, adjustments and input fingerprints. The 700 simulations are separate. All nine prefix plans matched refits, and the saved Chronos quantiles reproduced the comparison scores. This checks scoring and data alignment without rerunning the neural network. The eight non-crypto panels cover overlapping stock and ETF observations at 1m, 5m and 15m.

- The prefix search evaluated 2,288 alternatives across 228 target, event and horizon combinations. Rate won 84 times, 84 had insufficient evidence, 41 were uncertain and 19 had nonpositive gain. None cleared all required comparisons.
- Chronos used 9,198 sampled origins across 114 one-step tests. Its comparisons yielded 42 insufficient, 39 nonpositive, 32 uncertain and one within-panel gain, BTC size. None cleared the wider sensitivity check. All 42 one-minute comparisons lacked enough separate dates. No amount of additional tick density within those dates would create eight distinct calendar groups.
- None of the stock or ETF panels independently replicates the crypto experiment. The 5m index ETFs use Massive while the other panels use London Strategic Edge. The nine-panel correction leaves model development outside its scope.

## Different question, different result

The original interaction search examined 224 crypto event specifications. Six qualified and three distinct candidates were submitted. All three were consistent in the original descriptive replay. Large simultaneous moves in two assets showed a stronger odds association conditional on a large third move. The contrast is the difference of two log odds ratios. The sign need not imply either asset leads the others.

| Pair | Condition | Group contrast | Within-family interval |
|---|---|---:|---:|
| BTC and ETH | SOL | 0.947 | [0.720, 1.173] |
| BTC and SOL | XRP | 0.755 | [0.458, 1.052] |
| ETH and SOL | XRP | 0.988 | [0.689, 1.287] |

The conditioning moves are contemporaneous. Common volatility shocks, liquidity changes, venue effects, intraday seasonality and thresholding can all create conditional dependence. Only one other asset is available as a proxy for each triple. The three triples share symbols. These observations are consistent with common market exposure and cannot identify a spillover mechanism. This is separate from the next-bar experiment.

## Controlled trials

The [700 seeded trials](../experiments/forecast_trials.jsonl) contain 100 four-asset simulations per setting with 3,200 rows and the same seeds across settings. In each trial the prefix models compete over all 16 target, event and horizon combinations. Below are the intended one-step challenges for C. The planted mechanisms are deliberately strong. Their frequencies cannot be generalized to weak real effects. Zero positive panels out of 100 in a setting still permits a false-positive probability of roughly 3% at the one-sided 95% binomial limit under independent repetitions.

| Simulated setting | Result for the small-model competition |
|---|---|
| Independent noise | 93 abstentions, 6 nonpositive, 1 uncertain. No gains anywhere in the 100 panels. |
| Shared contemporaneous shock | 98 abstentions, 2 nonpositive. No gains anywhere in the 100 panels. |
| Linear lead | Selected A every time. 96 incremental gains, 4 uncertain. |
| Sign interaction | Selected the product model and gained in 100 trials. |
| Lagged volatility spillover | Selected A and gained in 100 trials. |
| Own volatility persistence | 81 history gains, 15 nonpositive, 4 uncertain. No incremental gains. |
| Midpoint reversal | Selected A from the prefix every time. Lost the gain in all 100 later samples. |

The separate [checkpoint challenge](../experiments/chronos_trials.json) used one new seed and 128 sampled origins per setting. With the 128-bar context, the first group had fewer than ten origins. All 56 rows therefore have **insufficient** status. Preserve that failure of experimental power. The raw losses below illustrate behavior only.

| Simulated one-step target | Prefix pick | Chronos |
|---|---:|---:|
| Noise direction | 0.25015 | 0.25225 |
| Common shock direction | 0.24949 | 0.25296 |
| Linear lead direction | 0.20845 | 0.25313 |
| Interaction direction | 0.18244 | 0.25153 |
| Volatility spillover | 0.20022 | 0.25686 |
| Own persistence | 0.21290 | 0.24554 |
| Reversed lead direction | 0.35106 | 0.24879 |

The fixed checkpoint struggled with the planted patterns in this setup. The small model suffered badly when the lead reversed. A test that multiplied every other sample in the batch by −3 left the first forecast unchanged at every returned quantile. This checks one route of contamination. It cannot establish complete independence of the pretrained model.

## Scope and reproducibility

The primary settings were committed in 96e901c before reviewing the forecast scores. The adaptive control comparison was added in db47137 after the initial result. The [procedure](FORECAST_LAB.md) describes offline replay, data access and model installation. [The protocol](FORECAST_PROTOCOL.md) details the assumptions. The eight earlier stock and ETF panels are described in the [intraday study](INTRADAY.md). Choice of liquid survivors, provider methodology, unmodeled microstructure, public model training data and concentrated volatility regimes limit generalization. Treat the whole exercise as exploratory.

## One pre-bar operational check

The local [receipt](../experiments/live_receipt.json) records 2026-12-27 02:57:59 UTC. All eight [forecast probabilities](../experiments/live_forecast.json) and the receipt were committed in 4e59da9 before the target bar opened at 03:05 UTC. The last input closed at 02:55. This separate forward test predicted the single 03:05–03:10 return, two intervening bars beyond the historical next-bar design. The first complete [outcome record](../experiments/live_outcome.json) was retrieved at 03:11:02 UTC, after the one-minute finalization buffer. The saved forecasts still match the committed bytes exactly. The app can reproduce the scores locally without contacting the provider.

All four assets rose. ETH, SOL and XRP exceeded their frozen size thresholds. BTC did not. Chronos assigned BTC a 48.5% chance of rising and a 67.0% chance of crossing its size threshold. At a 50% cutoff both classifications missed. Over these four assets, mean direction losses were 0.26278 for Chronos, 0.27512 for rolling frequency and 0.31182 for decay. Mean size losses were 0.25898, 0.30385 and 0.25825 respectively. These are eight related outcomes from **one** bar. They verify the collection and scoring path only. Local commit timestamps, files and provider data are trusted, and this observation does not establish predictive skill.
