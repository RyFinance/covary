# ![Covary — Financial time series research. Ridges drawn from historical currency movements.](docs/banner.png)

**Covary** searches financial time series for pairs whose relationship changes with a third event. Choose a market feed or supply a table of prices. Covary freezes the candidates and checks them against later data.

Covary keeps the original Python module, service identifier, model cache and settings so existing installations can continue their research. The previous CLI name remains available as an alias.

## Mac workstation

Install the Apple command line tools and [uv](https://docs.astral.sh/uv/). From the repository root run

```sh
uv sync --locked --python 3.12
.venv/bin/python scripts/install_mac.py
open ~/Applications/Covary.app
```

The ad hoc signed macOS application uses Qt and the checkout's shared Python runtime. Keep this checkout, interpreter and virtual environment in place. Run the installer again if they move. The desktop uses local files and processes without a browser or listening port. [Covary.command](Covary.command) opens the app or launches the Qt workstation from source. For a direct launch use `uv run --locked covary desktop`.

### Research terminal

The left list groups daily models by holding period. Select a market to open its replay, annual results and risk summary. The list collapses for smaller windows. The top tabs also work with **1–6** from the results table, **F1–F6** or **⌘1–⌘6** on Mac. **/** and **⌘F** focus the search field. Press Return to leave search, use the arrow keys to inspect rows, then press Return for the record. Click headers to sort. Drag the divider to resize the annual results. The appearance button switches between light and dark themes. **⌘⇧C** copies filtered rows in their displayed order as tab-separated text.

- **F1 Models** compares all instruments in each daily feed over 1, 5 and 20 sessions. **Plan** shows the fitted parameters. **Starts** replays each possible rebalance offset. The lower table compares year-by-year results for the selected cost, delay and benchmark. The grid always shows the one-session delay with 5 bp per unit of turnover unless a column says otherwise.
- **Performance** ranks daily models by Sharpe. **Annual** lists compounded net returns by year. An asterisk marks a boundary year that may be incomplete. **Stress** retains the original cost and benchmark grid.
- CAGR uses elapsed calendar days and requires a year of history. Sharpe uses daily mean divided by sample standard deviation, annualized by √252. Sortino uses the root mean square of daily downside returns, with zero contribution from nonnegative days. Both use a zero hurdle. Annualized volatility and risk ratios require at least 63 sessions. Calmar divides CAGR by absolute maximum drawdown. Individual years reset their peak at the start of the year. A dash means unavailable.
- **F2 Trials** shows the separate four-instrument search, its eligibility checks and its historical replays. **Save** pins a trial to **F3 Saved**. Saved trials can span different markets and dates.
- **F4 Queue** shows coverage by market and family. Return opens that feed’s trials. **F5 Forward** shows registered windows. **F6 Log** shows recent service messages. The full ledger and manual tools are under **Tools**.
- **⌘N** opens a manual study. **⌘D** opens engine details. **⌘/** explains the columns and assumptions.

The model worker runs one pending daily feed and horizon per research cycle. It records a plan for each new data snapshot, then evaluates the separate later half. Development compares ridge, ridge with pairwise interactions and boosted stumps using the same ten trailing features, three expanding folds and labels ending before each validation boundary. The choice uses median net return at 5 bp. A losing model can still rank first. All instruments in a feed must have complete data. Visits to the same snapshot reuse its stored record.

Forecast targets are log returns relative to the cross-sectional mean, starting after a one-session execution delay. The portfolio takes opposing positions proportional to centered forecasts, normalizes gross exposure to one when possible and holds target weights between signals. Controls follow or fade five-session returns. Costs include turnover from maintaining target weights. The tests omit financing, borrow constraints and realized fills. Historical comparisons share observations, including across refreshes. They do not update the original policy or register forward trials.

- The F2 shortlist is an exploratory screen designed after seeing the history. Daily rules must have multiple possible rebalance starts, gain and beat simple reversal on every start at 5 basis points per unit of turnover, have a positive median at 10 basis points and remain positive with an extra bar of delay on the original schedule at 5 basis points. The weakest 5 basis point return determines the order. Offsets share observations. The screen never changes training, locked tests or saved grades. With no qualifying trial, the overview falls back to the latest completed one.
- For a small read-only MCP response, use `discovery_status(compact=True)`. Omit the argument for the full report. Use `model_comparison(feed="stocks", horizon=20)` for a filtered historical comparison.

### Study library

- **New study** (⌘N) accepts a provider, preset or custom symbols, lookback and refresh cadence. **Sweep all 3** creates separate 1m, 5m and 15m workers. Equity defaults use 12, 60 and 180 calendar days. Other markets use 4, 20 and 60. Provider quotas apply to each request. Start with one interval for low quotas.
- **Instances** shows the current stage of each local process. **Activity** lists downloads, errors and saved runs. **Tests** shows groups of eight binary descriptions. Double-click a row to inspect the exact events and where each stopped. Filter by lag, binary passes or qualification before deduplication. Pause, resume and stop apply at checkpoints. A provider request already underway can finish first.
- **Saved runs** includes unsuccessful searches. Filter by symbol, interval or source. Hover the price chart, use the last 120 or 500 bars, inspect evidence, or reproduce offline (⌘R). **Duplicate** starts a fresh one-time provider search. The [intraday research note](docs/INTRADAY.md) covers all eight initial searches including a same-bar stock association and its sensitivity to common exposures.
- **Once** is the default. Recurring instances can check every 15 minutes, hourly, every six hours or daily. They continue after the window closes until stopped, an error occurs, or the process ends. They do not restart after reboot. A newer common bar triggers another full diagnostic. Same-end revisions alone are skipped. The progress log is local to `runs/.instances.sqlite`. Each completed cycle gets a separate immutable run folder. Watch disk use on long campaigns.

### Autonomous discovery

**Cross-market** opens the [symbolic regression and portfolio studies](docs/CROSS_MARKET.md). Use **Data flow** for the number of prices, usable returns, missing observations, saved research and measured response bytes. See the [operating guide](docs/AUTONOMY.md) for automatic backfill depth and API usage.

**Retirement** opens [long-term withdrawal tests and country ETF replays](docs/RETIREMENT.md). Inspect every historical start, compare fees and tax assumptions and reproduce the saved study offline. The research service refreshes these inputs every 30 days with Massive dividend access.

**Allocations** compares long-only rules against passive controls after simulated costs. Double-click a row for rebalance timing, drawdown, fees and calibrated forecast errors. See the [fixed-family research report](docs/RESERVE.md) for the live H32 study and the limitations of historical evidence.

**Liquidity** shows the number of bars with volume, VWAP, trade counts and sampled bid/ask. Compare entry costs and capacity in a cross-market record. **Future tests** includes the separate year-long studies. Read the [paired model comparison and assumptions](docs/LIQUIDITY.md) before interpreting positive simulations.

Install the optional per-user research service with `.venv/bin/python scripts/discovery_service.py`. This enables automatic provider requests. The Mac app opens **Discovery** by default when its database exists. Press **⌘D** to inspect new expressions, feedback, failed experiments, simulated portfolios and reserved future windows. Pause and resume persist across restarts. The service covers US stocks, ETFs and FX only. It continues without the app while the Mac is awake and the user is logged in. See the [operator guide](docs/AUTONOMY.md), [experimental design](docs/AUTONOMY_PROTOCOL.md) and [fund readiness review](docs/FUND_REVIEW.md). No real orders are placed.

### Forecast Lab

Select a saved run and press **⌘L** to compare models of move direction and size. Opening this optional lab fits the smaller models on demand. The optional **Chronos-3 Base** test scores all assets at matching later timestamps. Intraday crypto panels also offer **Forward tests**, which log an entire future bar before it opens. See [setup and controls](docs/FORECAST_LAB.md), [protocol](docs/FORECAST_PROTOCOL.md) and [results and limitations](docs/FORECAST_RESULTS.md). The lab never changes the original association search or its evaluation.

### Read-only MCP

Register the following stdio command in a trusted local client. For Codex use

```sh
codex mcp add covary -- "$PWD/.venv/bin/python" -I -B -m triptych.mcp_server
```

The server reads this checkout's run library. It exposes `discovery_status`, `cross_market_log`, `cross_market_evidence`, `theory_log`, `theory_evidence`, `instance_status`, `instance_log`, `recent_tests`, `list_runs`, `run_evidence`, `forecast_evidence`, `forward_tests` and `market_window`. The last tool can return up to 100 rows of saved prices or returns, including user imports. Connect only clients authorized to see those records. No tool starts searches, changes plans, calls providers or opens a prospective ledger.

## Optional browser terminal

From the repository root, with [uv](https://docs.astral.sh/uv/) installed, run

```sh
uv run --locked covary app
```

The browser opens [the workspace](http://127.0.0.1:8731/) on your computer. Stop the server with Ctrl+C in its terminal. Use `--no-open` for headless use, `--port 0` to choose a free port, or `--runs PATH` for a different local run library.

- **Workspace** opens the latest complete run, or computes the bundled Federal Reserve example when the library is empty. Toggle symbols, hover over the plot or use the arrow keys. Price lines start at 100 at the first available observation in each view. Return lines show individual percentage changes. Chart controls affect only the display.
- **New run** fetches daily or intraday bars from London Strategic Edge or Massive. You can also use a CSV or a built-in dataset. Simulations let you try a planted interaction, a reversal and independent noise. The analysis uses the same discovery, freeze and replay functions as the CLI.
- **Run log** reopens saved analyses. **Reproduce** checks file integrity and recomputes the scientific records. **Export** downloads an HTML report, JSON evidence or the complete ZIP including input data.
- **Benchmarks** shows archived simulation and industry results. Rebuild the display extract with `uv run --locked python scripts/build_studies.py` after regenerating the research outputs.

Analysis runs locally without an LLM. Provider downloads require a key. Bundled examples, CSV analysis and reproduction work offline. The server listens only on IPv4 loopback. Use a trusted computer and a trusted run library. Other processes on the same machine can access the local service. Uploaded CSVs are saved in the selected library. Only complete run folders with simple letter, digit, hyphen, underscore and dot names appear in the log. Prospective custody stays outside the interactive app.

For a single offline HTML report without running the app, use `uv run --locked covary demo --open` or download [the complete example report](docs/covary.html).


## Automatic market data

Open **New run → Market data**. Choose **London Strategic Edge** or **Massive**, a preset or 3–15 custom symbols, and a start date or intraday lookback. Use **Fetch & run** to download closes and immediately search, freeze and replay the panel. Stock tickers use `AAPL`, FX uses `EUR/USD`, and crypto uses `BTC/USD`. Each series needs at least 641 prices in the shared range. Entitlements can shorten available history. For example, two years of US trading days are insufficient.

Set `LSE_API_KEY` or `MASSIVE_API_KEY` in the server environment. Alternatively put those assignments in a private local `.env` or point `COVARY_KEY_FILE` at an existing file. A gitignored `.triptych-key-file` in the launch directory can contain that file's path. The server reads only the provider-specific assignment and sends it in an HTTPS header to the corresponding provider. No credentials go to the browser or run bundle.

- **Daily sync** is selected by default for daily web runs and off for intraday web runs. While the app server runs, it checks for due feeds every five minutes and attempts each enabled feed once per UTC day at or after 06:00 UTC. Restarting after that time catches up. The server does not install a system service. Each refresh consumes provider requests. Pause individual feeds in the workspace.
- **Refresh data** fetches the requested history again, which can capture revisions. Changed prices create a new diagnostic run. Unchanged prices reuse the saved run. **Reproduce** instead recomputes from the original saved bytes without contacting the provider. Repeated diagnostics are never prospective confirmation.
- **Run log** lists feeds, last checks and saved analyses. On failure, the previous analysis stays available. Check the error in the latest run and retry manually. Watch settings are local to the run library in `.feeds.json`. Use one server per library. Check [data conventions](docs/DATA.md) before interpreting a panel or sharing provider data.

## What it found, and what could explain it

On 13 currencies from [Federal Reserve H.10](https://www.federalreserve.gov/releases/h10/hist/), Covary searched 10,400 specifications. One cleared both pairwise comparisons. **The Norwegian krone and Swedish krona agreed on direction more often on days when the pound moved substantially against the dollar.** The engine chose the currencies, event types and timing. Its initial median absolute GBP return set the dividing line near 0.3011%.

| Same-day NOK and SEK direction | Larger GBP moves | Smaller or equal GBP moves |
|---|---:|---:|
| Search, Jan 2000 – Dec 2012 | 85.9% | 73.7% |
| Later check, Mar 2013 – Dec 2025 | 84.0% | 72.9% |

Agreement counts both positive or both nonpositive. The formal statistic compares the two log odds ratios. After a 57-row gap, seven of eight later groups matched the original sign. The group mean was 1.33 with a model-dependent 95% interval of 0.54 to 2.12. Click the striped bar in the report to inspect the reversal from August 2019 to March 2021.

**A shared dollar exposure is a plausible explanation.** In a follow-up, changing the quote to a basket of the ten other currencies reduced the later pooled interaction from 1.34 to 0.29. Ordinary correlated Gaussian returns also produced values this large. The replay measures an association in thresholded observations. It establishes neither a new economic mechanism nor a trading opportunity.

The historical result is repeatable and open to inspection. An independently implemented verifier is different from a genuinely independent prospective sample. The application labels every run as diagnostic. In a [separate industry study](docs/VERIFICATION_RESULTS.md), none of five submitted candidates achieved consistency. Two failed to replicate and three had insufficient observations.

## Reproduce the run

With the repository downloaded or cloned, run these commands from its root. The first invocation installs the locked environment. Omit `--open` for headless use.

```sh
uv run --locked covary demo --output runs/example --open
uv run --locked covary replay runs/example
```

Or install the project into an active Python 3.11+ virtual environment.

```sh
python -m pip install .
covary demo --open
```

Each run uses a fresh folder under `runs/` by default. Explicit output directories must be new. The report works as a single HTML file with no external assets. **Export JSON** saves the evidence and provenance without the raw CSV. Share the complete folder for recomputation if your data rights allow it.

| Saved file | Purpose |
|---|---|
| `input.csv` | Exact source bytes |
| `search.json` | Search settings, counts, selected definitions, scores, examples and any failed teaching example |
| `plan.json` | Frozen family and independently checked prefix information |
| `evaluation.json` | Every verdict, reason, group estimate, uncertainty measure and sensitivity flag |
| `manifest.json` | Source, missingness, dates, split, software versions, implementation and file hashes |
| `report.html` | Local interactive report |

Replay checks file hashes, reruns the computation and compares all three scientific JSON records byte for byte. A new verifier source digest, library version or platform-specific floating-point difference may prevent an exact match. Keep the original checkout and lockfile. Checksums detect drift relative to a trusted manifest. They do not authenticate a publisher. The H.10 follow-up is a separately recorded [sensitivity study](experiments/verification_fx.json), attached only on a matching snapshot, candidate and later counts. [Reproduce it separately](docs/VERIFICATION_RESULTS.md).

## Try your own data

```sh
uv run --locked covary run prices.csv --units prices --source "Adjusted daily closes, same exchange calendar" --open
uv run --locked covary run changes.csv --units returns --source "Simulated fractional returns" --simulation
```

Use one synchronous date per row and 3–15 named series. This simulated excerpt illustrates the format.

```csv
date,A,B,C,D
2020-01-02,100,90,32,104
2020-01-03,101,91,31,102
2020-01-06,99,,33,105
```

Supply at least 641 price rows or 640 return rows. Prefer several thousand. Prices must be positive. Fractional simple returns use 0.01 for 1%. Missing cells stay missing. Dates must be unique and increasing. See [input details and snapshot reconstruction](docs/DATA.md) for calendar, quote and adjustment conventions.

## How to read the instrument

1. **Search.** Only the first half of returns goes to discovery. It tries combinations of direction and move size for two current series with a third event in the current or previous row. Four chronological blocks, support rules, two pairwise benchmarks and a search penalty determine which descriptions advance. A score in bits ranks a description. It has no significance interpretation.
2. **Freeze.** A separate implementation checks the prefix fingerprint, threshold rules, observed counts and effects. The application saves the plan before passing later returns to the evaluator. At most five deduplicated candidates advance. A failed selection remains outside the submitted family.
3. **Replay.** The verifier skips a boundary region, uses eight chronological groups and adjusts for all submitted candidates. It checks time stability and sensitivity to peer movements. The result can be consistent, fragile, not replicated, insufficient or unsupported. An empty report is a valid result.
4. **Challenge.** Look at the raw counts, negative groups, data availability and alternative explanations. Grouped inference relies on approximate independence and normality of long group estimates. Long-lived regimes can break it. A [stress test](docs/VERIFICATION_RESULTS.md) illustrates that failure. Repeated searches on public data cannot establish a fresh confirmation.

The search covers one precise family of three-event patterns. It misses many kinds of structure. A simpler screening approach recovered more weak planted interactions in one benchmark. A common factor can generate a stable binary interaction even when nothing exotic drives returns. See the [search method](docs/ENGINE_RESEARCH.md), [engine experiments](docs/ENGINE_RESULTS.md), [independent method and prospective custody](docs/VERIFICATION.md) and [adversarial results](docs/VERIFICATION_RESULTS.md).

## Related tools

[Alphalens](https://github.com/quantopian/alphalens) evaluates a supplied factor. [Qlib](https://github.com/microsoft/qlib) supports model training, backtesting and evaluation workflows. [STUMPY](https://stumpy.readthedocs.io/en/latest/) finds structures such as repeated subsequences and anomalies. [Datasette](https://datasette.io/) makes data easy to inspect and publish. Covary combines an autonomous search over a small event language, independent reconstruction of the candidates and a portable record of what survived or failed. It claims no priority for the underlying mathematical ideas.

## Build and test

```sh
uv run --locked pytest -q
uv build
```

Read the [integration contract](docs/CONTRACT.md), [discovery format](docs/ENGINE_HANDOFF.md) and [verifier format](docs/VERIFICATION_HANDOFF.md). The runtime consists of `triptych/` for ingestion, orchestration and presentation, `discovery_engine/` for the search and `verification/` for the separate audit and later test. Experiments remain outside the runtime.

Software is under the [MIT license](LICENSE). The [Board's reuse terms](https://www.federalreserve.gov/disclaimer.htm) apply to source material. Please retain the source attribution and distinguish transformed data from the original releases.
