# Five-minute stock association · historical diagnostic

Eight intraday searches on real US prices through 24 December 2026 attempted **12,896 specifications** in total. These overlap across instruments and windows. They represent eight inspections, not 12,896 independent trials. Seven searches submitted nothing. The other submitted one same-bar association. All eight records reproduced offline.

| Panel | Provider | Bar | First return date | Rows | Attempted | Submitted |
|---|---|---|---|---:|---:|---:|
| SPY QQQ DIA IWM | London Strategic Edge | 1m | Dec 15 | 2,939 | 224 | 0 |
| SPY QQQ DIA IWM | Massive | 5m | Nov 12 | 2,267 | 224 | 0 |
| SPY QQQ DIA IWM | London Strategic Edge | 15m | Jul 30 | 2,679 | 224 | 0 |
| SPY QQQ IWM TLT GLD USO EEM HYG | London Strategic Edge | 5m | Nov 9 | 2,501 | 2,240 | 0 |
| XLK XLF XLV XLE XLI XLY XLP XLU XLB | London Strategic Edge | 1m | Dec 15 | 2,939 | 3,264 | 0 |
| Eight stocks | London Strategic Edge | 1m | Dec 15 | 2,939 | 2,240 | 0 |
| Eight stocks | London Strategic Edge | 5m | Oct 28 | 3,125 | 2,240 | 1 |
| Eight stocks | London Strategic Edge | 15m | Jun 30 | 3,225 | 2,240 | 0 |

The stock sweep used AAPL MSFT AMZN GOOGL NVDA JPM XOM WMT. Windows differ to obtain usable samples. Absence of submissions at other frequencies does not test the same rule on identical dates. Rows include session boundaries whose returns were masked. The two missing DIA one-minute prices also invalidate adjacent returns.

## What changed

The algorithm selected the direction of GOOGL and NVDA and the absolute **same five-minute** change of AMZN. It learned a cutoff of 0.0986276073% in the first search quarter. Positive means strictly above zero. Agreement includes two nonpositive returns.

The search ended at 14:40 UTC on 25 November. After freezing the single submission, the verifier skipped 39 rows and used 1,504 complete observations over parts of 21 sessions. Of the remaining 1,524 rows, 20 were masked at session opens. Agreement was 511/691 (74.0%) above the AMZN cutoff and 510/813 (62.7%) otherwise. These are descriptive proportions. They are not hit rates for forecasts.

The specified test compares log odds ratios. The search effect was +1.624. The later eight-group mean was +0.902, with a model-based 95% interval of +0.276 to +1.528 and within-run adjusted p of 0.0113. Seven groups were positive and one was negative. The four peer-direction and peer-size strata retained the sign. **Consistent in historical replay** describes this one frozen family. It carries no guarantee across multiple searches. Multiplying the nominal p by eight as an illustrative run-level Bonferroni sensitivity gives 0.0903. The set of eight was not preregistered and the validity of each underlying test still depends on group assumptions. There is no formal experiment-wide error claim.

## Checks added after seeing the result

- Applied exactly the same rule, without estimating another cutoff, to an earlier quarter on Massive, from January through March 2026. These dates precede the sweep. Across 4,697 complete returns in 61 sessions, agreement was 69.6% versus 60.9%. The pooled log contrast was +0.768. Both feeds observe the same underlying equities.
- Split by New York clock time before 10:30, from 10:30 to before 15:00, and thereafter. Pooled log contrasts were positive in all three slices of each sample. A short session ends in the bucket its clock dictates. Omitting any one session left the original pooled estimate in [+0.896, +1.185] and the earlier quarter in [+0.740, +0.820]. These ranges are sensitivity measures, not confidence intervals.
- Fit separate linear regressions for GOOGL and NVDA using an intercept and simultaneous AAPL, MSFT, JPM, XOM and WMT returns on complete search rows only. In the later period, classified residual signs using zero and kept the original AMZN event. Agreement narrowed to **64.5% versus 61.3%**, with a pooled log contrast of +0.276 compared with +1.044 on raw returns. This changes the estimand. The reduction suggests sensitivity to common variation and cannot identify a mechanism.

These checks use the saved [aggregates and fingerprints](../triptych/data/intraday.study.json). Recompute with `uv run --locked python experiments/intraday_followup.py` from the checkout. The script uses the original local run if present and otherwise computes the earlier quarter only, requiring Massive access on first fetch. It caches the licensed quarter privately under `runs/.quarter-2026q1`. The original run is `instance-5e02b7502aa1-0001`. Check hashes before comparing provider vintages. No raw provider data are included in the repository.

## Interpretation

The simultaneous condition cannot be known in advance of the returns it describes. Several days per group may not approximate independent periods. Volatility, market news, trading intensity, tick size, and selection of surviving large firms remain alternatives. The post hoc checks cannot convert this into a sealed observation. No forecast, causality, trading value or novelty is claimed.

Prior work documents time-varying exposures in [Intraday Cross-Sectional Distributions of Systematic Risk](https://kellogg.northwestern.edu/academics-research/research/detail/2023/intraday-cross-sectional-distributions-of-systematic-risk/) and high-frequency correlations in [Dow Jones and Nasdaq data](https://www.sciencedirect.com/science/article/pii/S0378437108010200). [Harvey, Liu and Zhu](https://www.nber.org/papers/w20592) discuss testing burdens in financial research. A targeted literature search for this trio and conditioning rule is insufficient to establish priority.
