# Fixed-family evidence, signal calibration and trading costs

**Decision on December 27, 2026 UTC** — No historical candidate qualifies as a demonstrated edge. No retirement account, custody or execution service is connected. The [protocol](RESERVE_PROTOCOL.md) preceded these experiments. The earlier historical diagnoses were already visible. Results here are exploratory. The 63 timing shifts, eight asset omissions, drawdown cash-flow example and cross-version attribution are follow-ups.

## Why the forecast lost accuracy

We refit the 32 panels for each of three versions. All 270 original expression, pair and forecast lift records matched. Each arm has 90 finalists including development failures. The same target pairs can have different gates and therefore different active dates. These comparisons do not isolate a single causal change.

| Average over finalists unless marked | Price v2 | Expanded v3 | Expanded plus price proposals v4 |
|---|---:|---:|---:|
| Training error reduction | 1.48% | 1.87% | 1.95% |
| Median replay error reduction | −1.04% | −2.19% | −2.21% |
| Mean replay error reduction | −2.38% | −2.20% | −2.32% |
| Worst replay error reduction | −65.72% | −10.42% | −10.42% |
| Median external signal energy / self error | 1.29% | 1.55% | 1.70% |
| Mean replay error reduction after calibration | −0.026% | −0.131% | −0.122% |
| Positive calibrated lift / nonzero weights | 7/16 | 3/11 | 3/10 |

For a self-model residual e and incremental forecast d, the reduction in squared error is 2ed − d². Divide the sums by the self model's total squared error. The v4 mean alignment term was −0.139% and the mean magnitude penalty was 2.180%. In 50 of 90 cases even the alignment was nonpositive. More search improved the apparent training fit. Its larger typical forecasts rarely matched later moves well enough to pay for their magnitude. The simpler learner suffered a much larger worst miss. The [decomposition](../experiments/decomposition.jsonl) explains why mean and median comparisons disagree.

The new [calibrator](../discovery_engine/calibration.py) estimates the incremental coefficient on a separate development period, subtracts a standard error and bounds it to [0,1]. This standard error is a shrinkage heuristic. Serial dependence can invalidate it for inference. It retains the same dates for evaluation and restores the self prediction at zero weight. V4 tied self on 80 finalists. Among the ten active forecasts, mean error increased 1.10%. Calibration reduces damage without demonstrating positive predictive value. It runs beside the original forecasts. Neither policy was given control over capital.

## Correcting the correction

The earlier search charged successive indices an ever smaller share of a fixed error budget. This is conservative for perpetual monitoring with valid marginal probabilities. Its late-campaign power was poor. Retain its original decisions. The new program spends its own 5% budget once for a fixed family of 24 forecast and eight portfolio contrasts. The three calibrated forecasts that retained positive weights compete alongside all other reserved slots. Zero signals, failures, insufficient observations and missing slots do not reduce the denominator.

[Holm adjustment](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) orders the p-values, multiplies by the remaining number of hypotheses, and takes cumulative maxima bounded at one. It permits dependence across tests when marginal p-values are valid. The [grouped t approach](https://www.princeton.edu/~umueller/tstat.pdf) needs sufficiently large, approximately independent Gaussian group estimates. This can fail for persistent returns and sparse trades. Positive screens also require both halves positive. There is no project-wide guarantee across historical reuse, other studies, or future repetitions. The earlier adaptive search retains its legacy sensitivity thresholds. Repeatedly restarting a family would defeat the design.

The same 32 slots applied to historical prices gave minimum raw p 0.0376 and minimum adjusted p 1.0. Those are descriptive. The distinct prospective contract was sealed at 08:01:57 UTC on December 27, 2026, before the first window opened, under implementation commit 8770fb4. Its SHA-256 is `4c4ecb61355bdd859dd604c4d2f4434b68aab02710dd70b68ccf83d5a0f428ee`. It covers December 28, 2026 through December 27, 2027 inclusive. It uses the annual studies' first-observation archive, shares their feeds, and scores once after a three-day grace period. A missing session or receipt after the next market close blocks the affected member. It has local custody and no interim score. A changed scoring fingerprint invalidates settlement. The ten older contracts remain unchanged.

In the [synthetic challenge](../experiments/reserve_challenge.json), counting a history when any forecast passed, the fixed design recovered 59/64 strong plants versus 4/64 at legacy index 166 on identical calibrated forecasts. It flagged 0/64 clustered nulls and 0/16 reversals. There were only eight clustered families and the eight allocation slots per simulated family were unused. Among 2,000 all-null families with 32 correlated tests and 240 days, 50 had a positive screen. With persistence 0.85 the count rose to 81/2,000. These experiments check positive flags under selected processes. They cannot certify validity for real markets.

## Allocation and retirement risk

The [later long-horizon study](RETIREMENT.md) checks distributions on a separate feed and evaluates US retirement withdrawals. The original evidence below remains as recorded.

[All training and replay records](../experiments/allocation.jsonl) include 16 rules per basket across eight baskets. Rules drift between trades and use cash and long positions only. The cost solver funds purchases from remaining wealth after friction. The 5% band is an optional minimum aggregate change in target weights, inspired by [Novy-Marx and Velikov on trading costs](https://www.nber.org/papers/w20721). The fixed 5 and 20 bp runs replace modeled costs. Initial entry and terminal exit count. A 1% bar-volume limit, indicative half-spread, impact and delayed closes cannot substitute for fills. Read [the market data limitations](LIQUIDITY.md).

C131 was the only initial stress survivor. It combined equal weight with a tilt toward comparatively weak recent country ETF returns, reviewed every 63 sessions. From March 28, 2022 through December 24, 2026 the annualized price return was 6.11%, versus 5.09% for quarterly equal weight and 4.27% for buy and hold. Modeled costs were $624 versus $217 and $156 over the entire $100,000 simulation. Annual traded value was 1.77× portfolio value including entry and exit. Maximum drawdown reached 25.08%. Its grouped raw p was 0.209 against equal weight.

The [fragility check](../experiments/fragility.jsonl) changed the start date and kept the end fixed. C131 beat both controls on 34/63 offsets. Median annual advantage was 3.2 basis points and the range was −90 to +123 bp. Omitting EWZ erased the advantage. Offsets overlap and also change the available return history. The app now runs this timing diagnostic automatically on historical allocation stress survivors. No favorable offset feeds training.

As a sequence-risk illustration, subtracting one twelfth of 4% of starting wealth every 21 sessions left $107,872 from $100,000, versus $113,097 with the same net returns reversed. This brief hypothetical path omits inflation, tax, changing execution scale and withdrawal costs. It is not a sustainable withdrawal estimate. Provider closes have uncertain distribution adjustments. No verified total-return series, pension liabilities, spending needs, fund expenses, execution records or long-horizon solvency validation were available. See the SEC on [fees](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/updated) and [time horizon and diversification](https://www.investor.gov/introduction-investing/getting-started/asset-allocation).

## Reproduce

Use the locked environment. Only the synthetic challenge and tests run without the matching private price library. The following commands regenerate research exports without registering another family.

```sh
.venv/bin/pytest -q
.venv/bin/python -m experiments.reserve_challenge
.venv/bin/python -m experiments.calibrate
.venv/bin/python -m experiments.diagnose
.venv/bin/python -m experiments.allocation
.venv/bin/python -m experiments.fragility
.venv/bin/python -m triptych.autonomy check-link 131
```

Open Discovery → Allocations and double-click a row. The historical allocation is separate from any long/short equation in that study. Future tests shows H32. Read-only MCP exposes the new data through discovery_status and cross_market_evidence. New eligible daily price snapshots trigger a fresh allocation comparison. New v4 studies receive calibration diagnostics. The one-shot H32 contract does not roll over.
