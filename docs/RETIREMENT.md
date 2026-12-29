# Long-horizon evidence

**Keep this in research.** The [fixed protocol](RETIREMENT_PROTOCOL.md) and [reproduced results](../experiments/retirement.json) cover two separate histories. The US withdrawal study tests spending under a set of assumptions. The country ETF study checks an existing discovery. The latter has too few years for even one 30-year withdrawal test. No series was spliced or extrapolated to bridge this gap.

## Inspect and reproduce

Open **Discovery → Retirement**. Change the horizon, initial spending, annual expenses and rebalance trigger. Select an account and allocation to see every starting year, with early failures first. **Country ETF replay** shows the fixed rule, both benchmarks and timing shifts. Select a row for trading costs and delay stress. **Data and oversight** shows exclusions and independent evidence status. **Reproduce** hashes the archived inputs and repeats both studies offline.

Run these commands in the local checkout with the locked environment.

```sh
.venv/bin/python -m triptych.pension status
.venv/bin/python -m triptych.pension verify
.venv/bin/python -m experiments.retirement
.venv/bin/pytest -q tests/test_retirement.py
```

The export command checks reproduction before writing summaries. Full paths, raw data and private exports stay locally under `runs/.retirement`. Each successful vintage has its own compressed report, method digest and 18 input hashes. A checksum detects changed bytes but does not prevent a local operator rewriting the archive. Exact reproduction needs the archived bytes and matching code. Public data revisions can change fresh downloads.

The active research service checks for a due refresh on each unpaused cycle. Successful refreshes schedule the next request in 30 days. A failed attempt retains its directory and the last published report and retries after one day. A process killed mid-refresh may retry after an hour. The Mac must be awake, logged in and online to fetch. An explicit `.venv/bin/python -m triptych.pension refresh` creates a new vintage using the existing Massive credential with dividend access, public sources and curl. It makes network requests. The read-only MCP tool `retirement_evidence(years=40, spending_percent=4, annual_fee_bp=10, band=False)` returns 20 matched scenarios, ETF summaries and evidence status. Restart an older MCP session to list it.

## Annual US history

Use the [NYU annual data](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html) for US stocks with dividends, ten-year Treasury bond returns and three-month bills. Check each against published cumulative wealth allowing for displayed rounding. The 2025 bond return was 7.80% while successive wealth values implied 8.289%. The full row was quarantined. This is an internal consistency check on a single compilation. Deflate with December-to-December [BLS CPI-U via FRED](https://fred.stlouisfed.org/series/CPIAUCNS). Final revised inflation approximates purchasing power. A live indexed payout would need a release lag.

The December 27, 2026 vintage contains 97 complete years from 1928 through 2024. Each scenario starts with $100,000, pays the first withdrawal from cash, buys the allocation and maintains initial consumption in real dollars at the start of subsequent years. The model deducts 5 bp per dollar traded and annual expenses after returns. Annual reset trades to target, while the band resets when any absolute weight gap exceeds five percentage points. The glide target declines linearly over the horizon. Ending wealth includes liquidation expenses and applicable tax. Balance drawdown includes spending and uses annual observations. Tax and cost totals are nominal and exclude terminal liquidation. A completion requires every withdrawal, with no required bequest.

- Sheltered has no tax. Deferred grosses up each withdrawal for a flat 20% tax and reduces spendable terminal wealth accordingly. Starting balances are equal before withdrawal tax.
- Taxable uses average basis with a 15% levy on positive realized gains and stock distributions and 20% on interest. Income proxies are 2% of opening equity, 3% of opening bonds and positive bill returns. They represent assumed components of total return. Only reinvested net income increases basis. Losses earn no credits.
- Tax-aware uses the same assumptions and sells overweight assets in ascending order of immediate gain tax per dollar before selling the remainder proportionally. Rebalancing funds its own taxes and costs. This changes exposures inside a band.

These are stylized sensitivities. No jurisdiction-specific tax brackets, account eligibility, required distributions, personalized spending, pension or liability matching, mortality, medical shocks, currency conversion or intra-year shortfalls are modeled. See [Investor.gov on retirement account rules](https://www.investor.gov/introduction-investing/investing-basics/investment-accounts/tax-advantaged-accounts/retirement-savings/individual-retirement-accounts-iras).

The 480 scenarios cover 30,240 **overlapping** paths. Only 68 distinct starts support 30 years and 58 support 40. The 60/40 sheltered annual reset with 4% initial spending and 10 bp annual expenses funded 64/68 and 49/58 respectively. The 1966 start missed the 25th withdrawal. At 100 bp, 35/58 completed 40 years. At 10 bp with the same spending and horizon, both taxable variants funded 36/58. Across 120 matched settings, selling overweight positions first raised completion counts in 16, lowered them in 15 and tied in 89. The initial 360 scenarios retained every shortfall year after the additional experiment. Arithmetic differences in ending multiples were below 7e-14. These counts cannot estimate an individual's odds.

## Daily country ETF history

For EWJ, EWG, EWU, EWC, EWA, EWZ, EWT and EWH, require all 4,776 NYSE sessions from January 2, 2008 through December 24, 2026. Compare Yahoo Finance split-adjusted prices, adjusted close and corporate actions with [Massive dividends](https://massive.com/docs/rest/stocks/corporate-actions/dividends). Reconstruct the vendor's backward adjustment separately. Maximum daily absolute gross-return residual was below 0.000001. Use closing price plus ex-date split-adjusted payout divided by previous close for gross total return. Cash is assumed reinvested at the ex-date close, ignoring payment lag, withholding and reinvestment friction.

Of 286 ticker and ex-date totals, five needed issuer checks. The [EWT](https://www.ishares.com/us/products/239686/ishares-msci-taiwan-etf-ewt) December 2021 total included capital gains. The [EWZ](https://www.ishares.com/us/products/239612/) December 2026 total disagreed materially with Massive. Three smaller discrepancies involved [EWA](https://www.ishares.com/us/products/239607/EWA) and [EWH](https://www.ishares.com/us/products/239657/EWH). The review tab and export retain both vendor values and the issuer's amount. These dated overrides are manually reviewed. Unknown discrepancies beyond rounding block publication.

The [original C131](RESERVE.md) and its original provider remain unchanged. This cross-check switches the signal and payoff together between price and reinvested returns, including the two passive controls. It cannot attribute a difference solely to dividend income. The same 63-session reversal rule uses completed history and delayed execution. Compare simulated trading costs with 5 bp, 20 bp and a further session of delay.

| Reinvested period after warm-up | Rule annualized | Equal weight | Hold | Rule drawdown | Offsets beating both |
|---|---:|---:|---:|---:|---:|
| April 2008 – December 2016 | 0.88% | 0.74% | 0.40% | −58.41% | 42/63 |
| March 2022 – December 2026 | 10.18% | 9.69% | 8.96% | −23.33% | 18/63 |
| April 2008 – December 2026 | 5.93% | 5.26% | 5.04% | −58.41% | 58/63 |

At 20 bp the early rule trailed equal weight. In the matched recent period the median offset trailed the stronger passive control by 18.8 bp per year. The full-history grouped raw p against equal weight was 0.0793. It ignores selection and repeated inspection. The phases overlap, their end date stays fixed, and the eight funds are known survivors. Neither longer history nor a second feed creates a fresh holdout. The sealed prospective tests remain separate.

## External records

No broker export, pinned institutional keys, custody reconciliation or independent risk review was supplied. This release only verifies evidence offline. It cannot place trades or authorize an account.

Provision `~/.config/triptych/review-keys.json` outside the incoming folder, mapping instructions, broker, custodian and risk to four distinct bare OpenSSH Ed25519 public key bodies. Obtain them independently. Each role supplies `runs/.retirement/external/<role>.json` plus a detached OpenSSH signature with suffix `.json.sig` under namespace `triptych-<role>`. Every document includes role, report (the published checksum), issued and expires (timezone-aware ISO timestamps). Linked hashes are lowercase SHA-256 of the exact predecessor bytes.

1. Instructions supply account, USD currency and orders with id, symbol, side (buy or sell), quantity, decision price in price, and decision timestamp.
2. Broker supplies account, USD currency, environment live, instructions_sha256 and every order id, symbol, side, status and fills. Fill fields are id, at, quantity, price and fee. Monetary values and quantities are decimal strings. Filled, partial, canceled and rejected quantities must reconcile. A canceled remainder after a fill is partial. Cost in basis points includes signed execution shortfall and fees on filled notional at decision prices. Missed opportunities are excluded.
3. Custodian supplies broker_sha256, matching account and decision reconciled. Risk supplies custodian_sha256 and decision reviewed or rejected.

Signatures authenticate the supplied bytes against configured keys. They cannot prove who controls the keys, that decisions were recorded before execution, that statements cover the whole account, or that the reviewer is independent. Real custody, risk limits, broker routing and supervision remain external. The tests generate ephemeral keys and synthetic records only.
