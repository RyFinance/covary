# Independent evaluation record

**One historical currency association was consistent in replay. No industry association cleared the checks. No result establishes a new mechanism, a forecast, a trading opportunity or priority.** No prospective registry was opened. This report separates results under the [fixed rules](VERIFICATION_PROTOCOL.md) from later explanation checks. See [methods and limitations](VERIFICATION.md).

## Historical H.10 replay

[Discovery record](../experiments/engine_results.json) · [independent replay and explanation checks](../experiments/verification_fx.json) · [snapshot and source hashes](../triptych/data/h10.json)

The application lead had run a public diagnostic before the protocol commit. I saw the prefix description before locking the decision rules and inspected the replay output afterward. I independently reconstructed the counts and reran the prefix search and replay. Neither the split nor the public prices are secret. Treat the interval and p-value as model-based diagnostics. Repeating the computation adds no independent data.

From 3,258 daily USD-per-currency returns on 13 series through 14 December 2012, 10,400 attempted specifications produced 231 binary passes and one qualifying submission. The first quarter set the absolute GBP cutoff at 0.003011396760849716. Of 3,259 subsequent rows, 57 were embargoed, leaving 3,202 complete observations from 12 March 2013 through 31 December 2025. The Norwegian krone and Swedish krona moved as follows against the US dollar.

| Absolute same-day GBP change | Both positive | Both nonpositive | Different signs by this definition | Agreement | Smoothed odds ratio |
|---|---:|---:|---:|---:|---:|
| At or below cutoff | 554 | 595 | 428 | 72.86% | 7.22 |
| Above cutoff | 671 | 694 | 260 | 84.00% | 27.58 |

Agreement counts zero as nonpositive. It is descriptive. The actual statistic is a change in log odds ratio. The pooled estimate was 1.340, compared with 1.548 during discovery. The mean of eight later groups was 1.329, simultaneous 95% interval [0.537, 2.121], two-sided adjusted p = 0.0054 for the one submitted claim. Group estimates were 0.71, 1.22, 1.20, 0.93, −0.34, 2.21, 2.47 and 2.24. The reversal spans August 2019 to March 2021. The four coarse peer strata retained the sign but ranged from 0.51 to 2.19. Variation this large warrants caution about a constant underlying interaction. The result is **consistent** in the original binary representation.

### Exploratory challenges after seeing the replay

- Generate 2,000 independent panels of daily trivariate Gaussian returns using only the discovery means and covariance, with the same later group lengths and fixed events. The average group contrast was 1.003. The central 95% of simulated panel estimates spanned 0.625 to 1.363, including the observed 1.329. A second descriptive reference fitted separately to each later group's moments gave 0.697 to 1.372. The latter deliberately uses later data. Neither simulation models serial dependence, accounts for parameter uncertainty or repeats selection. These are explanatory comparisons, not null-test p-values.
- On identical dates, quote all three returns against the geometric basket of the ten remaining currencies. The pooled estimate falls from 1.340 to 0.286. Regress each log return on an intercept and the basket log return using prefix rows only, then apply those coefficients to later observations and transform residuals back with expm1. This gives 0.279. Both comparisons keep the original numerical threshold, so event membership and prevalence can change. Neither comparison isolates a cause.

The simpler explanations are serious. A large movement in a shared dollar component can align the signs of both currencies while also raising the magnitude of the pound move. Thresholding a multivariate Gaussian can produce this effect with no special three-way term in the continuous density. The [H.10 release](https://www.federalreserve.gov/RELEASES/H10/About.HTM) reports daily observations at a later publication date. It does not make the same-day events actionable. The panel is a retrospective selection of currencies in a single downloaded vintage.

### Prior art and priority

A targeted search covered NOK, SEK and GBP co-movement, currency base choice, conditional correlation under volatility, binary pairwise maximum entropy and higher-order interaction. [Currency common factors](https://www.nber.org/papers/w14082), [quote-dependent FX correlation networks](https://www.sciencedirect.com/science/article/pii/S0378437119303887), [conditional co-movement under volatility changes](https://www.nber.org/papers/w7267) and [pairwise models of financial markets](https://arxiv.org/abs/1210.8380) already address adjacent mechanisms. They do not need to state this exact cutoff to undermine a novelty claim. The search is neither exhaustive nor a priority review. The appropriate public claim is autonomous identification of a quotation-sensitive historical association.

## Historical US industry replay

[All five verdicts](../experiments/verification_industry.json) · [training specifications](../experiments/engine_results.json) · [French industry definitions](https://mba.tuck.dartmouth.edu/pages/Faculty/ken.french/Data_Library/det_12_ind_port.html)

The engine searched 15,102 daily value-weighted observations in 1960–2019. Of 8,096 attempts, 824 cleared the binary screen, 149 qualified and five survived deduplication and the cap. I used the identical archive and all later rows from 2 January 2020 through 30 October 2026. The same decision rules applied. This second dataset was added after the FX review. It is a separate historical example, with possible revisions and changing portfolio membership. The 41-row embargo left 1,676 observations from 3 March 2020. All five submissions count toward the adjustment.

| Absolute-return events A / B / C | Prefix pooled | Minimum group cell | Later group mean and simultaneous interval | Result |
|---|---:|---:|---|---|
| BusEq / Hlth / Manuf | 0.846 | 6 | 0.197 [−1.044, 1.438] | Did not replicate |
| Money / Other / Shops | 0.831 | 3 | Withheld | Insufficient |
| Hlth / Manuf / Money | 0.650 | 2 | Withheld | Insufficient |
| Hlth / NoDur / Shops | 0.737 | 8 | 0.202 [−0.613, 1.017] | Did not replicate |
| Manuf / Other / Shops | 0.769 | 3 | Withheld | Insufficient |

Both evaluable adjusted p-values equal 1 after capping. Each lost direction in at least one market stratum. Sparse cases have descriptive counts and pooled effects in JSON. Absence of adequate support does not establish a zero effect.

## Controlled discovery trials

[Generator and searches](../experiments/verification_bench.py) · [all 1,100 trials](../experiments/verification_trials.jsonl) · [counts and Wilson intervals](../experiments/verification_summary.json)

Each world used 100 independently seeded panels, five series, 2,000 search and 2,000 later rows. Each search attempted 480 specifications, totaling 528,000 engine attempts. The simple comparator always submits the largest absolute pooled contrast divided by its nominal independent-row standard error over the same grammar. It uses that statistic for ranking only. Both use identical later tests. The engine's first submission retains its full family correction. The baseline has only one submission. “Any” counts panels with at least one consistent diagnostic. The first and simple columns also count consistent diagnostics per panel. Empty panels count as zero throughout.

| Simulated world | Engine submitted | Any | First | Simple |
|---|---:|---:|---:|---:|
| Independent Gaussian noise | 0 | 0 | 0 | 0 |
| Independent Gaussian AR(1), coefficient 0.85 | 7 | 0 | 0 | 1 |
| One correlated pair, correlation 0.7 | 0 | 0 | 0 | 5 |
| Hidden binary driver | 100 | 100 | 92 | 92 |
| Selective observation | 100 | 95 | 95 | 95 |
| Weak parity | 66 | 66 | 66 | 99 |
| Strong parity | 100 | 100 | 100 | 100 |
| Lagged sign and magnitude | 100 | 100 | 100 | 100 |
| Strong parity disappears | 100 | 1 | 1 | 1 |
| Strong parity reverses | 100 | 0 | 0 | 0 |
| Single Gaussian common factor | 64 | 54 | 51 | 84 |

**Where complexity helps and hurts.** In pure noise and the correlated-pair control the engine abstained. A separate largest absolute sign-correlation baseline identified the planted pair in 100/100 pair panels, a useful finding outside this engine's objective. For sign parity, the B sign equals the product of A and C signs with probability 0.68 (strong) or 0.56 (weak). The lagged version uses whether previous absolute C exceeds the population median. Exact series, transforms and lag were required for recovery. Both triple methods recovered and retained the correct strong and lagged targets in 100/100. Under weak parity the engine recovered and retained 66/100 (95% Wilson interval 56.3–74.5%) versus 99/100 (94.6–99.8%) for the simple search. The engine abstained on 34. With a post-split switch to 0.50 or 0.32, it retained 1 or 0 respectively. There is no general superiority demonstrated. Zero outcomes in 100 runs still allows a Wilson upper endpoint of about 3.7%.

**Where interpretation fails.** In the hidden-state world signs are conditionally independent with positive probability 0.88 in the high state and 0.25 otherwise. The high state occurs one quarter of the time. Every panel produced consistency. In the Gaussian common-factor world, each series is 0.8 times one shared normal plus 0.6 times independent noise. More than half of panels yielded consistency. These worlds can have actual binary interactions without direct three-way drivers. In the availability world, independent data lose C on 55% of negative sign products. Every engine submission carries a missingness warning, yet 95 panels have stable observed associations. Even the relaxed completion bounds include zero in only 53 panels. A stable observation process can produce reproducible bias. Never generalize these outputs to a full universe or an unexplained mechanism.

## Supplemental calibration after the main trials

[Calibration script](../experiments/verification_calibration.py) · [per-seed indicators](../experiments/verification_calibration.json)

To exercise the test even when the engine abstains, force five overlapping, prespecified positive sign triples per panel, with 500 seeds, 2,000 rows and a 5% family budget. Under independent noise, 23/500 panels had any two-sided Bonferroni rejection, and 11/500 also passed direction and sensitivity. Under independent persistent sign chains (flip probability 0.075), the corresponding counts were 11 and 7. In 481 panels at least one triple was too sparse. Conservative abstention limits the inference one can draw from that low rate.

**Deliberate failure.** Give ABC a hidden, symmetric parity regime that switches with probability 1/2,000 each row. The long-run unconditional sign interaction is zero, but individual histories have a real, persistent local association. The grouped test rejected in 275/500 panels and gave positive consistency in 141/500. The weak-dependence approximation fails on this horizon. The procedure cannot establish invariance across unseen regimes. Require longer independent histories covering regime transitions before making a broad persistence claim. These supplemental checks did not alter the frozen decisions.

## Reproduction

Run from the project root. The recorded environment used macOS arm64, Python 3.12.11 and NumPy 2.5.5. The scripts regenerate the corresponding JSON artifacts in experiments/. Use a separate copy when preserving a signed release. Simulations are synthetic. Dates in fixtures are row labels.

```sh
uv sync --locked
uv run --locked python -m pytest -q tests/test_verification.py
uv run --locked python -m experiments.verification_bench
uv run --locked python -m experiments.verification_calibration
uv run --locked python -m experiments.verification_fx
uv run --locked python -m experiments.verification_industry /path/to/industry.zip
```

The final command requires the identical [French archive vintage](ENGINE_RESULTS.md#reproduce) whose SHA-256 is recorded in engine_results.json. It refuses different bytes. Raw industry data are not redistributed. The H.10 snapshot is bundled. Compare input hashes, candidate IDs and integer tables before comparing floating-point results. Code changes alter the plan digest. All benchmark seeds, including misses, are retained. Any future method tuned using this record needs new independent observations.
