# Forecast Lab

## Use the Mac app

Choose a completed instance or a saved run and press **⌘L**. The lab opens a separate native window tied to that snapshot. The first open fits the small models locally on demand. Automatic discovery does not invoke forecasting. **Test Chronos-3** runs the optional checkpoint once for that snapshot. Switch between the two saved experiments with the selector. A model comparison can take several minutes. Use **Reproduce** to refit the prefix and recalculate the losses, including losses from the saved quantiles when applicable.

Use **Audit library** to filter the saved tests by symbol, model, horizon, event, status or interval. Double-click a test to inspect it. For positive results, the weakest required adjusted comparison is shown alongside a post hoc multiplier for saved panels of the same type. This count includes saved prefix runs without a Chronos result and can change as the library changes. The underlying verdict is preserved.

Read an individual row from left to right.

- **Up** means a strictly positive compounded return. **Size** means an absolute return larger than the median fixed in the first quarter of training. A size forecast says nothing about which way prices will move. **+ bars** counts rows after the final observed bar. All bar times refer to the start of the quoted bar in UTC.
- **Brier** averages squared probability errors over complete cases. Smaller values are better. The accuracy column uses a 50% cutoff. The majority label shown in hindsight is a diagnostic of class imbalance. It uses future frequencies and is unavailable at decision time.
- The lower-left plot groups probabilities in ten fixed bins. Amber is the mean predicted probability. Green is the observed event fraction. N counts outcomes. Hover for values. Empty bins have no evidence. The groups can be very small.
- **VS** changes the reference in the upper-right plot. Each bar shows the reference loss minus the selected model loss in a consecutive group of whole UTC dates, times 1,000. A positive value favors the selected row. The interval gives equal weight to each of eight groups, whereas the table averages individual errors. Counts can differ by group. The two summaries can disagree.
- **Rate** is the fitted event frequency. **History** uses the target, weekday and intraday clock. **Lead** adds a named peer through the origin. **Joint** adds all peers. **Interactions** adds pairwise sign products. **Selected** is the prefix winner scored on the same sample as Chronos. Model weights apply to standardized features. An apparent lead can reflect a common exposure, delayed quotes, nonsynchronous closes or provider differences.
- **Abstained** means the rate won validation. **Insufficient** covers sparse or one-class panels. **No gain** indicates nonpositive average improvement over a required comparator. **Uncertain** means the apparent improvement did not clear the interval rule. A gain label only applies to the fixed comparison family for this snapshot. A challenger gain must clear rate, history and the prefix winner. The two additional rolling checks are descriptive and never influence selection.

The [protocol](FORECAST_PROTOCOL.md) specifies the statistical assumptions. Review the [empirical findings](FORECAST_RESULTS.md) before interpreting any win. Intraday rows can be highly dependent. The lab cannot establish execution, costs, net profit, causation or scientific priority. A saved replay, even on previously unseen local data, cannot certify independence from pretraining or prior research.

## Record a future observation

For intraday crypto panels, **Forward tests → Record future bar** requests 129 closed prices for every symbol from the same provider. A fresh upload is unnecessary. The original one-bar event thresholds remain fixed. Chronos predicts the single return in the third bar after the latest finalized close. It does not predict the compound return over those three bars. Two intervening bars leave time for collection and inference. Data carry a one-minute publication buffer. On 1m feeds the remaining time can be short. Stale, missing and late attempts are retained and excluded. Requests consume provider quota.

The receipt lists both event probabilities for every series, the two rolling estimates, the target UTC bar start and the earliest retrieval time. After close plus the buffer, **Score due tests** requests the two adjacent closes per symbol for every due panel and records its first complete outcome. Reopening a scored panel does not download it again. The app does not run an unattended trading or settlement service. Repeating the request for a given snapshot and target cannot replace an earlier attempt. Other snapshots can overlap. These are paper observations with a trusted local clock and filesystem. File checks do not provide third-party custody. Keep prospective confirmatory research in the separate verification workflow.

## Optional checkpoint

[Amazon Chronos-3 Base](https://huggingface.co/amazon/chronos-3-base) is a general time-series model. This integration pins revision `b65dbfd2bd25406babf520e5da5a13a5e94beca2`. The checkpoint is 946,782,092 bytes plus a 2,223-byte configuration. Python libraries, particularly PyTorch, are additional if absent. The [training inventory](https://huggingface.co/amazon/chronos-3-base/blob/b65dbfd2bd25406babf520e5da5a13a5e94beca2/TRAINING_DATA.md) states a 2025-01-15 cutoff. That statement has not been independently audited.

From the checkout after the standard Covary setup, install in a separate environment. Skip this step if the environment and checkpoint are already installed.

```sh
uv venv --python 3.12 .venv-chronos
uv pip install --python .venv-chronos/bin/python chronos-forecasting==3.0.0 torch==2.12.0 transformers==5.12.1
.venv/bin/python -I -m triptych.chronos_worker --install
```

The installer validates both SHA-256 hashes in the user's Library/Application Support/Triptych/models/chronos-3-base directory. It refuses to replace a mismatched file silently. The worker verifies the files again, loads local safetensors with hub access disabled and receives only a window tensor. It runs PyTorch float16 on Apple MPS, delegating the upstream float64 scale statistics and int64 position reduction to CPU. The alternative CPU path uses float32. Different machines and library builds may produce different quantiles. The original run used an isolated environment with access to preinstalled Python libraries on an M4 Mac. The optional wheel was 179,610 bytes. The core app never imports PyTorch.

Each input has 128 bars by all assets at one origin. Cross-learning between origins and context upsampling are disabled. The model can use other assets at the same origin. For 99 equally spaced quantiles, count quantiles strictly above zero and add 0.5 for the unobserved upper tail, then divide by 100. For a size event count quantiles with absolute value above threshold, add 1 for two tails and divide by 100. These discretized estimates can be imperfect near ties and extreme tails. Coverage uses the sorted 10th and 90th percentiles. The rolling comparisons use the unrounded returns.

## Reproduction

Use the installed project environment from the checkout. Replace the argument to either module with a complete saved run folder. The fixed crypto snapshot requires London Strategic Edge access on first fetch. Provider revisions can change the input hash. Raw quotes and weights remain local.

```sh
.venv/bin/python -m experiments.crypto_snapshot
run=runs/crypto-5m-2026q4-through-dec24
.venv/bin/python -I -m triptych.lab "$run"
.venv/bin/python -I -m triptych.challenge "$run"
.venv/bin/python -I -m triptych.challenge "$run" --check
.venv/bin/python -m experiments.forecast_bench
.venv/bin/python -m experiments.chronos_bench
.venv/bin/python -m experiments.forecast_report
.venv/bin/pytest -q
```

The last report builder requires all nine original panels. It stops when one is unavailable. To run a new future test explicitly, use `python -m triptych.forward "$run"` and later `python -m triptych.forward "$run" --score` in the project environment.

The sibling directories `runs/.forecasts`, `runs/.chronos` and `runs/.forward` contain fits, scores, quantiles and future receipts. Preserve them alongside the original run when backing up. They are separate from the original association report and browser export. New clients of the read-only MCP server can retrieve `forecast_evidence` for a run, optionally filtered by target and Chronos mode, and `forward_tests` for the local record. Neither can trigger training, fetching or scoring.
