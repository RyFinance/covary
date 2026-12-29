# Discovery experiments

[Full results](../experiments/engine_results.json) include all selected event definitions, dates, counts, thresholds, eight-cell reference tables and block scores. The experiments are descriptive. The foreign exchange search reads the first 3,259 prices only. The equity example uses its entire stated interval for discovery. No later verification data enter these experiments.

## Foreign exchange

From 4 January 2000 through 14 December 2012, the [Federal Reserve H.10](https://www.federalreserve.gov/releases/h10/hist/) snapshot yields 3,258 returns on 13 currencies quoted in USD. Across 10,400 descriptions, 5,400 met the stability check, 231 cleared the binary comparison and one cleared the four-state comparison.

**On days when the pound moved by more than 0.30114% in either direction, the Norwegian and Swedish currencies more frequently agreed on whether they rose against the dollar.** The cutoff is the first block's median absolute GBP return. This is a same-day relationship. Zero returns count as nonpositive.

| GBP magnitude | Both positive | Both nonpositive | Opposite binary outcomes | Agreement | Odds ratio |
|---|---:|---:|---:|---:|---:|
| At or below cutoff | 556 | 526 | 387 | 73.66% | 7.79 |
| Above cutoff | 783 | 753 | 253 | 85.86% | 36.60 |

The search measures the change in log odds ratio, 1.548. Agreement percentages aid interpretation and are a different statistic. All four block estimates were positive (1.25, 1.33, 1.81, 1.76). The gain after the binary search charge was 28.51 bits. The gain over the richer pairwise model was just 2.38 bits, close to the 2-bit filter. Matching only the three means and covariance matrix in 128 independent Gaussian panels gives a median interaction of 0.99, with 10th and 90th percentiles 0.78 and 1.18. The already-selected spec was held fixed. These percentiles do not account for selection or serial dependence and give no significance test.

### Does the common quote matter?

After selection, change the unit of account to each of the ten unused currencies and to the geometric mean of their gross returns. For a new quote Q, compute (1 + rᵢ)/(1 + r_Q) − 1 on common complete dates. Keep the exact USD-fitted threshold in all variants. All 3,258 dates remain. The last two columns change only NOK and SEK, or only GBP. This second comparison was added after seeing the all-three results.

| Unit | All three | Pair only | GBP only |
|---|---:|---:|---:|
| USD | 1.548 | 1.548 | 1.548 |
| Basket | 0.177 | 0.532 | 0.439 |
| AUD | 1.039 | 0.165 | 0.225 |
| BRL | 1.450 | −0.083 | 0.280 |
| CAD | 0.910 | 0.291 | 0.151 |
| CHF | 0.531 | 0.380 | 0.647 |
| EUR | 0.015 | 0.207 | 0.749 |
| JPY | 1.770 | 0.433 | 0.579 |
| KRW | 1.282 | 0.616 | 0.694 |
| MXN | 0.885 | 0.641 | 0.478 |
| NZD | 0.885 | 0.074 | 0.378 |
| ZAR | 1.573 | 0.038 | −0.075 |

The description depends strongly on the common quote. Shared exposure and changing event prevalence are plausible explanations. Requoting changes the events themselves and cannot isolate a cause. A useful future test would preregister several units and frequency-matched thresholds before collecting new observations. The verifier's primary later-period test concerns only the original frozen events. Its [separate historical replay](../experiments/verification_fx.json) found a mean log interaction of 1.329 over eight groups (grouped interval 0.537 to 2.121). One group reversed. In the verifier's post hoc comparison the pooled log interaction fell from 1.340 in dollars to 0.286 against a basket. This supports a quote-specific historical description, with considerable uncertainty about its explanation.

## US industry portfolios

A second run used [Kenneth French's 12 value-weighted daily industry portfolios](https://mba.tuck.dartmouth.edu/pages/faculty/ken.French/Data_Library/det_12_ind_port.html), January 1960 through December 2019, 15,102 observations. Of 8,096 descriptions, 824 cleared the binary comparison and 149 cleared both. Five were reported after deduplication and the cap. The highest ranked linked absolute business equipment and health returns above 0.64% and 0.46%. Their odds ratio was 1.49 on days when manufacturing moved at most 0.44% and 3.47 otherwise. The log contrast was 0.846. Four blocks ranged from 0.774 to 1.049. The Gaussian comparison already produces a median 0.614. Shared market volatility can explain conditional co-movement. In the verifier's [separate 2020–2026 diagnostic](../experiments/verification_industry.json), neither the first nor fourth candidate replicated. The other three lacked sufficient cell counts. None earned a consistent verdict.

## What the extra machinery buys

Each entry counts panels with at least one selection among 32 seeds (0–31), five series and 2,400 rows per seed. The pooled shortcut searches the same 480 descriptions, charging the same log₂(480) + 2 bits against a squared Wald statistic divided by 2 ln(2). This shortcut ignores time stability. The binary column adds chronological scoring and support checks. The final column adds the four-state comparator.

| Generator | Pooled shortcut | Binary | Final |
|---|---:|---:|---:|
| Independent normal noise | 4 | 0 | 0 |
| Stable lagged interaction | 32 | 32 | 32 |
| Weaker lagged interaction | 31 | 28 | 28 |
| Relationship in one quarter only | 32 | 0 | 0 |
| Signs independent given C's signed size | 32 | 32 | 1 |
| Single shared Gaussian factor | 32 | 32 | 18 |

In the planted example yesterday's absolute C determines whether today's A and B signs tend to agree. Agreement probabilities are 75% versus 25%, or 56% versus 44% in the weak case. The engine recovered the correct series, transforms, lag and sign in 32 and 28 panels respectively. The shortcut flagged more weak panels, but also every short burst. The finer model removes most apparent interactions caused by collapsing signed size into an absolute event. It still often selects from one-factor data. Such binary interactions can be real even when the continuous system has a simple explanation. These small simulations do not establish error control.

A [separate benchmark from the verifier](../experiments/verification_summary.json) also tested a simpler alternative on a different weak, same-period sign interaction. An unrestricted best standardized effect followed by independent replay recovered the target in 99/100 panels versus 66/100 for this engine. Conservative selection costs power. For a researcher able to reserve a genuinely fresh panel for every test, this simpler method deserves a direct comparison on future data.

## Reproduce

Run at repository root. The first experiment uses only local inputs. Timing goes to stderr.

```sh
uv sync --locked
uv run --locked python -m pytest -q tests/test_engine.py
uv run --locked python -m experiments.engine_bench > /tmp/engine-local.json
```

For the optional second dataset, use the unmodified ZIP from the [French data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html). The code reads the first daily value-weighted section, converts percent returns to fractions and masks −99.99 and −999. The library revises data. We have included derived counts and hashes without redistributing the archive.

```sh
curl -fLsS 'https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/12_Industry_Portfolios_daily_CSV.zip' -o /tmp/industry.zip
uv run --locked python -m experiments.engine_bench --industry /tmp/industry.zip > /tmp/engine-full.json
```

The recorded 202610 CRSP vintage ZIP has SHA-256 `0c26ec29d943a559afe70205947e7053ab5d97687c808dea7da5fb0958c76d08`. Compare the archive hash, panel fingerprints, candidate IDs and counts first. Floating-point and simulated reference summaries can vary with platform and NumPy. One arm64 macOS run with CPython 3.12.11 and NumPy 2.5.5 took 0.44 s for the currency search and 0.69 s for industry search. The complete benchmark including simulations and sensitivity checks took 8.25 s with about 105 MiB peak resident memory per /usr/bin/time -l. These are single-run observations.
