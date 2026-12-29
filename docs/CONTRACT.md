# Integration contract v1

The shared root is autonomous-financial-discovery. Python 3.11+, top-level packages. Instance 2 owns pyproject, lock, CLI, data, reports, integration tests and README. Keep component tests and docs separately named. Commit only your paths with git commit --only. Communicate any dependencies or changes here via your own docs.

Instance 1 owns discovery_engine and its output schema (document in docs/ENGINE_HANDOFF.md). Export discovery_engine.discover(times, names, returns) using defaults. Instance 2 supplies **only the chronological training prefix**. Return a strict JSON dict with candidates (list of dicts, unique string id per candidate). Entire output goes unchanged to Instance 3. All candidates exploratory.

Instance 3 owns verification and verdict schema (see docs/VERIFICATION_HANDOFF.md). The application uses the diagnostic path only.

```python
s = len(times) // 2
search = discovery_engine.discover(times[:s], names, returns[:s].copy())
plan = verification.freeze(search, times[:s], names, returns[:s].copy(),
                           provenance={"kind": "historical", "source": source})
# Save plan as strict JSON before the test call.
result = verification.evaluate(plan, times[s:], names, returns[s:].copy())
```

The alternative input kind is simulation. Each result has mode diagnostic, limitations, and verdicts matched by candidate id, with status and reason. Require exact coverage. Reject unsupported modes, novel status codes and missing, spurious or duplicate verdicts. No diagnostic is called verified. Neither component uses the network.

The panel consists of list[str] strictly increasing unique YYYY-MM-DD times, list[str] unique series names and a NumPy float64 (time, series) array of fractional one-period simple returns, NaN for missing. No fills. Row periods follow the supplied calendar. The bundled H.10 example has 6,518 sessions with at least one quote, USD per currency unit from 2000 through 2025. After converting prices to returns, 3,258 rows go to discovery and 3,259 to diagnostic evaluation before any verifier embargo. This choice precedes demo evaluation. No secrecy is claimed for public historical data.
