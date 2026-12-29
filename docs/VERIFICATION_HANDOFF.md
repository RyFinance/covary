# Instance 3 • verification v1

See [integration](CONTRACT.md) for the application API, [discovery](ENGINE_HANDOFF.md) for the input contract and [methods](VERIFICATION.md) for interpretation. Python 3.11+ and NumPy. No discovery import or callback. No network. Pass the full engine report unchanged. Save the entire JSON plan and result even if empty.

`freeze(search,times,names,returns,*,provenance)` sees the prefix only. `provenance` must include nonempty source and kind historical or simulation for replay. `evaluate(plan,times,names,returns)` sees the disjoint suffix only. Its mode is diagnostic. Sealed prospective research uses a separate custodian and registry, outside the app.

Result keys include plan_id, mode, provenance, attempted, eligible, qualifying, n_submitted, alpha, embargo, method, limitations, fingerprint, start, end and verdicts. Match every verdict by id, display reason and flags. Never promote a near miss or omit an unsupported candidate. The only statuses in a diagnostic are

- unsupported — specification failed independent prefix checks
- insufficient — sparse cells or degenerate group variance
- not_replicated — simultaneous interval fails to establish the discovery direction
- fragile — signed test passes, but a half-period, pooled estimate or proxy stratum fails or cannot be evaluated
- consistent — signed test and sensitivity checks pass in a repeatable replay

Only a registered future run can return supported, limited to observed binary association. No trading, mechanism, novelty or forecast verdict.

effect is the mean of eight chronological log interactions. interval is its simultaneous two-sided grouped t interval. p_adjusted uses Bonferroni over every submission including ineligible ones. All may be null. pooled_effect is the same add-half formula applied to the aggregate counts in 000…111 order. n_complete equals their sum. groups contains dates, counts and estimates. proxy_strata, when computed, splits by direction and size of other series. missing_bounds is a worst-case range for the pooled log interaction, not an interval for the mean. The first floor(sqrt(n)) suffix rows are embargoed, lag restarts in every group.
