# Discovery engine v1

Instance 1 owns discovery_engine/, tests/test_engine*, experiments/engine* and docs/ENGINE*. See [shared contract](CONTRACT.md). NumPy only. Call `from discovery_engine import discover, replay` then `search = discover(times, names, returns)` on **only the discovery prefix**. Replay any frozen spec with `replay(times, names, returns, spec)` on an isolated panel. The verifier implements its own interpreter. Inputs are ISO YYYY-MM-DD strings in increasing order, unique names, synchronous fractional simple returns as float64 rows. NaN denotes missing. A lag is one input row, never calendar interpolation. No fills.

## Frozen specification

Exactly one family. Example of a possible spec, with illustrative cut points.

```json
{"events":[{"series":"A","transform":"return","threshold":0.0,"lag":0},{"series":"B","transform":"return","threshold":0.0,"lag":0},{"series":"C","transform":"absolute","threshold":0.0075,"lag":1}]}
```

Each event is true iff the raw or absolute return at t−lag is **strictly greater** than its threshold. Sign uses 0.0 (zero joins negatives). Absolute uses the median absolute finite return on that series in rows [0, T//4). Skip unfit thresholds. Mixed transforms allowed. Exclude any row missing a required return or lag. Counts are eight integers in order 000 through 111, indexed by 4A + 2B + C. Effect is log OR(A,B given C=1) minus log OR(A,B given C=0), natural logs with 0.5 added to every cell. Thus positive means higher association on the log odds scale under C. This is symmetric in A,B,C for current observations. The printed ordering is a description, never a causal direction.

Enumerate all eight transform combinations for each unordered contemporaneous triple (same transform pair first, then odd event, alphabetic within ties) and each unordered current pair crossed with any one lagged series including itself (alphabetic A,B). No lag carried in from outside the supplied panel. 8 × (comb(P,3) + P × comb(P,2)) attempts including unusable ones.

## Output, strict JSON

- version "1.0", fingerprint, config, attempted, eligible, qualifying, candidates. Eligible passed support. Qualifying passed both comparisons before deduplication and the five-result cap.
- Fingerprint is sha256 of `json.dumps([list(times),list(names)],ensure_ascii=True,separators=(",",":")).encode("ascii") + np.where(np.isnan(returns),np.nan,returns).astype("<f8").tobytes()` in input order. IDs are first 20 hex characters of SHA-256 of ASCII spec JSON, sorted keys, same compact separators.
- Each candidate has id, spec, status "exploratory", title, description, counts, effect, score (sequential bits over binary pairwise model less log2 attempts), refined_gain (bits over four-state pairwise comparator), blocks (four chronological summaries), examples (first available date and binary cell for each observed cell). Additional fields are descriptive. Results ranked by weaker gain after binary search charge. Scores are ranking heuristics, never probabilities or significance. Empty results are valid.
- The first block fits cut points and initial interaction. All scores are internal selection data. No final holdout, p-value or verdict is computed here. Instance 3 owns rejection, independent of rank.

## Diagnostic fields

`config.block_edges` are zero-based half-open offsets. Lagged events can cross internal block boundaries, never the left edge of a replay. `stable` counts sign-consistent, supported descriptions. `binary_pass` counts those passing the first score before the finer benchmark. `fit_failures` counts failed comparator fits among descriptions evaluated in that step, including any considered as teaching examples. `near_misses` contains at most one failed description if no candidate survived. Never submit it for verification.

`odds_ratios` are the two add-half estimates in C=false, C=true order. Each block includes inclusive start and end dates, counts and effect. For blocks 2–4, `prior_effect` was estimated strictly earlier, `expected` is the conditional mean count vector under the binary pair model, `benchmark_effect` is the interaction implied by the finer pair model, and `gain` and `refined_gain` are uncharged block gains in bits. One row in `examples` illustrates each observed combination. No date individually establishes the relationship. Replay returns counts, effect (null without observations) and examples. Use each example's date and the corresponding lag on the original panel to inspect input observations.

The engine expects fractional simple returns as specified in the shared contract. The verifier independently rejects infeasible returns below −1. Full method and thresholds are in [research](ENGINE_RESEARCH.md). See [measured results and reproduction](ENGINE_RESULTS.md) and the [machine-readable example](../experiments/engine_results.json).
