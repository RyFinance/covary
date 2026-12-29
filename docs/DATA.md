# The observation panel

Covary uses one UTF-8 CSV with the header `date` followed by 3–15 series. Series names are unique, at most 48 characters, and start with a word character or caret. Use letters, digits, spaces, underscores, dots, slashes, colons, carets, hyphens and plus signs. Keep between 640 return rows (641 price rows) and 50,000 input rows, under 32 MiB. Several thousand observations give the later check more room to estimate all eight cells in each group. Three series permit a search, but a contemporaneous triple then has no independent peer columns for sensitivity analysis.

- Put dates in increasing YYYY-MM-DD order, one synchronous observation per row. Duplicate dates or misaligned fields stop import. The actual observation time, adjustment policy and availability matter. Record them in `--source`. Use one frequency throughout.
- Prices must be positive. The import computes P[t] / P[t−1] − 1 and drops the first date. Adjust for splits or distributions before import if appropriate. Returns must be fractional simple returns of at least −1. Enter one percent as 0.01. The importer never guesses units.
- A blank, NA, N/A, NaN or ND marks missing data. A missing price invalidates both adjacent returns. A missing row must be supplied with its date and blank cells if it represents a period on your calendar. An omitted date simply extends the observation interval. No resampling or forward fill occurs.
- Keep a stable universe and document membership changes, delistings, stale prices, time zones, look-ahead adjustments and revisions. The application cannot infer point-in-time availability from a CSV. The chronology applies to row order. A return on the first later date can use the last early price, and the verifier skips the boundary region.
- A local file defaults to historical replay. Supply `--simulation` for simulated data. The report exposes series names, source description, thresholds, dates and aggregate evidence. Keep sensitive details out of source descriptions. The run folder also contains the full input.

## Rebuilding the example

The source is the Board of Governors of the Federal Reserve System, [H.10 country tables](https://www.federalreserve.gov/releases/h10/hist/). The Board describes the [New York noon buying rates](https://www.federalreserve.gov/releases/h10/about.htm) and its [reuse terms](https://www.federalreserve.gov/disclaimer.htm). This project has no affiliation with or endorsement by the Board.

The [provenance record](../triptych/data/h10.json) gives all 13 URLs, original quote units, inversion flags, retrieval time, response hashes and normalized CSV hash. AUD, EUR, GBP and NZD retain their original quotes. For the other nine we take reciprocals at 28 decimal digits of precision before parsing as binary64. Each return describes the change in USD per currency unit. This shared denominator is an important confounder. The panel covers 2000–2025 inclusive, omitting dates with no quotes in any of the 13 series and keeping individual gaps. It is a historical snapshot. Publication lag and data revisions preclude treating these values as a live information set.

To fetch another copy, use a new output directory from the repository root with Python and curl installed.

```sh
uv run --locked python scripts/fetch_h10.py runs/refetch
uv run --locked python -c "from pathlib import Path; print(Path('triptych/data/h10.csv').read_bytes() == Path('runs/refetch/h10.csv').read_bytes())"
```

Response pages change as observations and site markup are updated. Compare normalized CSV bytes before investigating raw response hashes. A different result could indicate corrections or source drift. Keep both vintages separate. The release demo always uses the bundled snapshot, even when offline.

## Connected daily panels

The local server fetches the historical daily close of each requested instrument from one provider per run. The browser does not query providers directly. Only the downloader has access to API keys. Discovery receives the same chronological prefix as it would for a CSV. The normalized prices, provider, request window, actual per-symbol date ranges and counts, fetch time and input hash stay with the saved run. Raw API responses are not retained. Do not redistribute licensed snapshots without permission.

London Strategic Edge uses the Vault 1d candle close, labeled by UTC date. Extended-hours trading may be included. Massive uses 1-day aggregates with adjusted=true and the UTC date of each provider bar start. Equity bars from the two providers can differ. No dividend or total-return adjustment is added by Covary. The downloader requests through the previous UTC date, with an additional day of delay for Massive US stocks. Watch the actual end date for publication delays. This is historical data, not streaming quotes.

The panel keeps weekdays for stocks and FX, and all days for crypto. Within the shared start and end dates it takes the union of dates with quotes. Missing closes stay blank. Dates missing from every series are omitted, so one row need not equal 24 hours. An individual symbol must supply 641 prices inside the shared date range. A common end over ten days old, duplicate daily bars, unexpected tickers, invalid prices or a failed symbol block the refresh. Provider limits can roll the earliest available date forward and change the training split. A newer run searches again and may select different candidates. No assertion of point-in-time universe membership, historical availability or independent confirmation follows from the refresh.

## Intraday prices

The desktop and web terminal request native 1m, 5m and 15m candle closes. London Strategic Edge uses a Vault timeframe. Massive uses adjusted minute aggregates. History is rolling calendar time, capped at 30, 150 or 450 days respectively. Actual coverage can be shorter. The cutoff is the preceding interval boundary after subtracting one minute from the UTC clock. It is exclusive. This removes unfinished intervals but cannot guarantee final vendor vintages. Labels are canonical UTC bar starts. A close becomes observable only after that bar ends and the vendor makes it available.

US stocks use regular XNYS sessions from exchange-calendars, including scheduled early closes and daylight saving changes. FX uses a Sunday 17:00 to Friday 17:00 America/New_York envelope, with no special holiday assumptions. Crypto uses every UTC interval. Within the intersection of first and last observations, absent quotes are blank even for gaps shared by every instrument. Returns require consecutive grid prices exactly one bar apart. The first bar after a break therefore has no return. Both the current and lagged events preserve these gaps. Each series needs 640 usable returns, which does not guarantee enough joint observations for inference.

Every search splits by row count. A boundary can fall mid-session. Neither that boundary nor a fresh download creates independent experimental units. Multiple windows can overlap. The prospective ledger continues to accept dates only. Run bundles captured before intraday support can reproduce with the previous daily verifier identifier in a temporary copy. The result explicitly identifies this compatibility path and all three restored records must still match their stored byte hashes. No prospective check accepts an old implementation.
