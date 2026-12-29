# Continuous research on macOS

Covary generates statistical hypotheses without an LLM. A research batch uses four assets, a feature for each and an observation window per feature. The system chooses these inputs within a finite grammar. It studies conditional dependence and separately tests whether a family of delayed portfolios built from those features exhibits favorable risk and return. A portfolio is not an implementation of the three-way association beside it.

## Operations

After the normal Mac installation, run the following once from the checkout to install the optional background job.

```sh
.venv/bin/python scripts/discovery_service.py
open ~/Applications/Covary.app
```

The job runs in the logged-in user's launchd session. Closing Covary does not stop it. It restarts at login and after unexpected exits. Sleeping, shutting down or logging out suspends research. No change is made to power settings. Run on an always-awake machine to maintain wall-clock availability. There is no cloud deployment.

**Discovery** opens automatically when its local database is present. Use ⌘D from the workstation to reopen it. Click a row to hold it while new work arrives. Turn on **Follow latest** to resume tracking. **Pause** is persistent and applies at checkpoints. A current provider request or test can finish first. **Reproduce** recomputes the selected batch from stored input, frozen feature choices and code, including later risk checks. It does not recreate a past random draw from a later policy state.

- **Learning** counts development outcomes by objective, proposal family and sampling policy. The counts describe the search's training history. They do not measure realized trading success.
- **Failures / risk** shows development setbacks, the basic portfolio outcome and a stricter 5 bp comparison. Every submitted theory can fail.
- **Feeds** shows the latest usable snapshot and the next scheduled provider check. A queued feed has not used its next request slot. The schedule starts at most one basket every 15 minutes, checking each about daily. Each basket has 4–9 symbols. Each intraday refresh can additionally request one older slice per symbol, with pagination or a bounded retry. Refreshes consume quota. If a refresh fails, the last snapshot remains available and the error is visible. Unchanged or older coverage does not overwrite it.
- **Liquidity** counts bars with usable fields per feed. A trade-count entry measures coverage, not shares or trades. The automatic Massive index refresh can request one recent historical bid/ask per symbol per day. A denied quote request suspends sampling for 30 days. [Liquidity study](LIQUIDITY.md) explains missing data, order sizes and limitations.
- **Future tests** shows cross-market study IDs starting with C. These lock a 365-day window, including development failures. Hover over a result for details. The ordinary numbered research stream lists eligible daily portfolios registered on development feedback before historical scoring. A qualifying development outcome can lock one 182-calendar-day study per feed starting tomorrow UTC. It does not need a favorable historical replay. No partial result is reported. Only after the end and sufficient subsequent market coverage does the service score the reserved window once. Changed definitions or a checksum mismatch block scoring. This local mechanism is weaker than independent preregistration. Daily provider revisions, the same machine, and overlapping research preclude calling this external confirmation.
- **Activity** shows service starts, indexing, refresh failures and controls. The local MCP server exposes `discovery_status`, `theory_log`, `theory_evidence`, `cross_market_log` and `cross_market_evidence`. Use `before` and `search` for pagination and filtering. A fresh client connection discovers the tools. They cannot modify the service.

```sh
launchctl print gui/$(id -u)/org.triptych.discovery
.venv/bin/python -m triptych.autonomy pause
.venv/bin/python -m triptych.autonomy resume
.venv/bin/python -m triptych.autonomy check 26
.venv/bin/python scripts/discovery_service.py --remove
```

The last command unloads the service and removes its login entry. All records remain. Remove before moving the checkout. The service uses one advisory lock, a low scheduling priority and one numerical thread where supported. The first 48 batches use a three-second cooldown, then 90 seconds between batches. For a timed high-throughput run, put the expiry time in Unix seconds in `runs/.fast-until`. The service skips the cooldown after successful searches until that deadline. Missing, invalid or expired settings restore normal pacing. Provider refresh intervals, error backoff, pause controls and the single-writer lock still apply. It suspends work if free space falls below 3 GiB or the main research database reaches 2 GiB. This is a guardrail, not a hard quota on WAL, logs or other files. Back up the database with SQLite's backup API, or unload the service before copying the database and its journal files. Do not delete rejected results to restart a campaign.

## Data flow and history depth

The current input snapshot includes feed-specific observations. Closing price totals include the same instruments at multiple resolutions and overlapping sources. Returns require adjacent closes, with session breaks masked. The native meter counts current normalized CSV bytes separately from response body bytes read since metering began. It excludes request headers, transport overhead, prior unmetered downloads and manual instances. Saved research bytes count compressed plans, replays, checks and forecast records, excluding SQLite overhead, activity, logs and prices. The app uses local SQLite and read-only MCP. Provider requests transmit the requested symbols and periods and use configured credentials. The research service does not send findings to a broker.

The initial intraday requests still use the normal bounded windows. A scheduled refresh can also request one older overlapping slice per symbol (12, 55 or 150 calendar days for 1m, 5m or 15m respectively). Rolling targets are 260, 600 and 1,200 calendar days, subject to provider entitlements, availability, storage and rate limits. The app retains exchange-session gaps and checks matching instruments, at least three overlapping bars per symbol and prices within one part per million before merging. Incompatible fresh histories are kept separate, with a logged reset when the fresh snapshot supersedes the existing one. Failed backfills do not discard the current feed. The autonomous store accepts up to 100,000 rows per panel. Ordinary uploads retain the original 50,000-row cap.

See [cross-market research](CROSS_MARKET.md) for the second search that now follows each ordinary batch. It does not contribute to the ordinary interaction counter.

## Scope

Seventeen feed slots cover daily sector, international, credit and rates, industry, style and resource ETFs, major currency pairs, cross-asset ETFs and US stocks, 1m US stocks and sector ETFs, 5m stocks and cross-asset ETFs, 15m stocks, and index ETFs at 1m, 5m and 15m. The 5m index feed uses Massive. The other slots use London Strategic Edge. No automatic crypto, BTC, Forecast Lab or neural inference job runs. Earlier manual forecasts remain archived. The optional model is unrelated to the automatic search. Provider snapshots are private under `runs/.discovery.sqlite`.

Only registered provider, symbol, interval and asset combinations enter the service. Preexisting matching local panels can seed the cache. Daily equity prices are aligned to the XNYS session calendar before conversion to returns. The service keeps the original snapshot, filtered hash, excluded dates and missing open dates. Intraday stock returns across session breaks remain missing. Closing prices may still include provider-specific adjustments. FX pairs share dollar risk.

## How learning works

The scheduler gives priority to feeds with fewer batches. It alternates the learning objective per feed. Each proposal draws from surprise, volatility shift, alignment with past direction, rolling drift, position relative to a prior range or a mixture. Windows range from two to 24 rows. Features are bounded by the hyperbolic tangent, so a percentage threshold on a transformed feature is not a raw price move. The feature code is in [explore.py](../discovery_engine/explore.py).

Each objective maintains independent counts of development successes and failures by family. A Thompson-style draw uses a Beta(1,1) prior. About a quarter of proposals sample families uniformly. Adaptive proposals can mutate one term in a prior successful expression. A per-feed content key prevents repeating identical term sets even after restarts or refreshes. The policy learns where to allocate attempts. It cannot rewrite the program, move the evaluation boundary or declare its own results confirmed. The family trials share data and are nonstationary. The assumptions behind standard bandit regret guarantees need not apply. See [Agrawal and Goyal](https://proceedings.mlr.press/v23/agrawal12).

For each panel the first 37.5% approximately is training, the next 12.5% is policy feedback and the remaining half is historical replay. Each block rebuilds its own features. The association engine checks 224 binary specifications, including sign, magnitude and lag combinations. Its leading development candidate or near miss competes with a pairwise explanation on the feedback slice. A positive conditional score gain in the same direction with enough cell counts earns a learning success. A near miss can teach the sampler but cannot become a submitted candidate. Separately the economic branch trains 12 variants and uses positive, cost-resistant performance against a simple control on the feedback slice. Short positive samples may guide exploration and are explicitly labeled as such on replay.

The training choices and learning signals are committed before opening the later half. The scheduler reads proposal history, objectives and development feedback, never replay verdicts, portfolio gains, Sharpe values or future scores. Repeated, overlapping panels remain historical diagnostics. Rolling windows can eventually bring old replay dates into new training data. There is no claim of an untouched historical vault. See [protocol](AUTONOMY_PROTOCOL.md) and [research audit](FUND_REVIEW.md).

## Economic simulation

At an update the four signed feature votes are demeaned and divided by the larger of one and the sum of absolute demeaned votes. Gross target exposure is at most one and net target exposure is zero. Follow takes those weights, fade negates them, dispersion follows a balanced vote and fades otherwise, and agreement participates only with an imbalanced vote. A unanimous vote yields zero. Test updates every 1, 4 or 12 bars. Select the best training mean daily return at 2 bp per unit turnover. Retain all choices, including losses. A close at t can affect the position at the next close and the first earned return ends at t+2. An extra bar of delay is a stress case. Intraday positions reset at session boundaries. Missing returns during exposure make that path unavailable.

The approximation charges opening, switching, drift rebalancing and liquidation at 0, 2, 5 and 10 bp one-way. Its drift calculation uses previous weights times asset gross returns as a turnover approximation. Costs are deducted in the earning bar. These assumptions do not simulate order books or a fully financed cash account. Compounded daily NAV starts at 100. Drawdown and worst day refer to daily marks at 2 bp. The HAC Sharpe uses a zero cash rate and 252 days, with Bartlett-weighted daily autocovariances through floor(4(n/100)^(2/9)). Suppress it below 63 days, 30 nonzero daily returns or measurable variance. This display convention gives no assurance of precision. The stricter paired test needs at least 80 days. Short intraday samples can diagnose implementation and dependence but cannot clear this test.

A separate post hoc comparison follows the sign of raw returns every bar at the same execution delay and exposure limits. The UI and MCP compute this from the stored snapshot when a completed portfolio is inspected. Its turnover, gross return and 5 bp return help identify costly benchmarks. This comparison does not change the original stress checks, learning outcomes or registrations.

## Reproduce the research

```sh
.venv/bin/python -m experiments.autonomy_bench
.venv/bin/python -m experiments.autonomy_bench --fresh
.venv/bin/python -m experiments.autonomy_baseline
.venv/bin/python -m experiments.autonomy_report
.venv/bin/pytest -q
```

The simulations need no provider. The report builder needs the original first 52 local batches. Their summary excludes raw price histories. Each CLI reproduction compares the full search report, frozen rules, feedback, historical replay and stress checks with the saved records. The original local database is trusted, with no external append-only custody.
