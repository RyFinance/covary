"""Freeze exploration, then independently measure binary three-way associations."""

from datetime import date, datetime, timezone
from hashlib import sha256
import json
from math import comb, isclose, isfinite, isqrt
from pathlib import Path

import numpy as np

from . import ledger as registry
from .statistics import assess, cells, effect, fit_proxy, table

VERSION = "1.0"
ALPHA = 0.05


def _json(obj):
    return json.dumps(
        obj, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(",", ":")
    )


def _digest(obj):
    return sha256(_json(obj).encode("ascii")).hexdigest()


def _implementation():
    return sha256(
        b"".join(
            Path(__file__).with_name(f).read_bytes()
            for f in ("__init__.py", "statistics.py", "ledger.py")
        )
    ).hexdigest()


def _dates(times):
    times = list(times)
    if (
        not times
        or any(
            type(t) is not str
            or len(t) != len(times[0])
            or (
                datetime.fromisoformat(t).strftime("%Y-%m-%dT%H:%MZ")
                if len(t) == 17
                else date.fromisoformat(t).isoformat()
            )
            != t
            for t in times
        )
        or any(a >= b for a, b in zip(times, times[1:]))
    ):
        raise ValueError("Expected strictly increasing ISO dates.")
    return times


def _panel(times, names, returns):
    times = _dates(times)
    names = list(names)
    panel = np.array(returns, dtype="<f8", copy=True)
    if (
        not names
        or any(type(s) is not str or not s.strip() for s in names)
        or len(names) != len(set(names))
        or panel.shape != (len(times), len(names))
        or np.isinf(panel).any()
        or (panel < -1).any()
    ):
        raise ValueError("Invalid names, shape or fractional returns.")
    panel[np.isnan(panel)] = np.nan
    fingerprint = sha256(
        _json([times, names]).encode("ascii") + panel.tobytes()
    ).hexdigest()
    return times, names, panel, fingerprint


def _audit(candidate, names, panel):
    spec = candidate["spec"]
    events = spec["events"]
    if (
        set(spec) != {"events"}
        or type(events) is not list
        or len(events) != 3
        or _digest(spec)[:20] != candidate["id"]
    ):
        raise ValueError
    for i, e in enumerate(events):
        if (
            set(e) != {"series", "lag", "transform", "threshold"}
            or type(e["lag"]) is not int
            or e["lag"] not in ([0, 1] if i == 2 else [0])
            or e["transform"] not in ("return", "absolute")
            or type(e["threshold"]) not in (float, int)
        ):
            raise ValueError
        x = panel[: len(panel) // 4, names.index(e["series"])]
        threshold = 0.0
        if e["transform"] == "absolute":
            if not np.isfinite(x).any():
                raise ValueError
            threshold = float(np.nanmedian(np.abs(x)))
        if threshold != e["threshold"]:
            raise ValueError
    if len({(e["series"], e["lag"]) for e in events}) != 3:
        raise ValueError
    counts = table(cells(events, names, panel))
    if (
        counts.tolist() != candidate["counts"]
        or not counts.sum()
        or type(candidate["effect"]) not in (float, int)
        or not isfinite(candidate["effect"])
        or not isclose(effect(counts), candidate["effect"], abs_tol=1e-10)
        or abs(effect(counts)) < 1e-10
    ):
        raise ValueError
    return dict(
        id=candidate["id"],
        spec=spec,
        effect=effect(counts),
        proxy_cutoff=fit_proxy(events, names, panel),
    )


def _provenance(p):
    if p.get("kind") not in ("historical", "simulation", "prospective"):
        raise ValueError("Unknown provenance kind.")
    required = ["source"]
    if p["kind"] == "prospective":
        required += [
            "custodian",
            "calendar_policy",
            "availability",
            "universe",
            "search_history",
            "vintage",
            "registration_reference",
        ]
    if any(type(p.get(k)) is not str or not p[k].strip() for k in required):
        raise ValueError(f"Document the following fields: {required}")


def freeze(report, times, names, returns, *, provenance):
    """Run on trusted prefix only. Archive the entire report including failures."""
    report, provenance = json.loads(_json([report, provenance]))
    _provenance(provenance)
    times, names, panel, fingerprint = _panel(times, names, returns)
    p = len(names)
    expected = 8 * (comb(p, 3) + p * comb(p, 2))
    candidates = report["candidates"]
    counts = [report[k] for k in ("attempted", "eligible", "qualifying")]
    if (
        report.get("version") != "1.0"
        or report.get("fingerprint") != fingerprint
        or type(candidates) is not list
        or any(type(n) is not int for n in counts)
        or not expected == counts[0] >= counts[1] >= counts[2] >= len(candidates)
    ):
        raise ValueError(
            "Search version, prefix fingerprint or family accounting mismatch."
        )
    audited = []
    seen = set()
    for candidate in candidates:
        cid = candidate.get("id")
        if type(cid) is not str or not cid or cid in seen:
            raise ValueError("Every submission needs a unique string id.")
        seen.add(cid)
        try:
            audited.append(_audit(candidate, names, panel))
        except (KeyError, ValueError, TypeError, IndexError, OverflowError):
            audited.append(
                dict(
                    id=cid,
                    issue="Specification, ID, cut point, counts or effect failed prefix audit.",
                )
            )
    plan = dict(
        version=VERSION,
        implementation=_implementation(),
        report=report,
        provenance=provenance,
        names=names,
        train_start=times[0],
        train_end=times[-1],
        train_rows=len(times),
        family=audited,
    )
    return {**plan, "plan_id": _digest(plan)}


def _check(plan):
    copy = json.loads(_json(plan))
    pid = copy.pop("plan_id")
    if pid != _digest(copy) or copy["implementation"] != _implementation():
        raise ValueError("Plan or implementation changed since freeze.")
    return {**copy, "plan_id": pid}


def _today():
    return datetime.now(timezone.utc).date().isoformat()


def register(plan, times, *, ledger):
    """Before opening data, reserve a future calendar and spend a family number."""
    plan = _check(plan)
    times = _dates(times)
    if (
        plan["provenance"]["kind"] != "prospective"
        or len(times[0]) != 10
        or len(plan["train_end"]) != 10
        or times[0] <= _today()
        or plan["train_end"] > _today()
    ):
        raise ValueError("Reserve only a prospective, disjoint later period.")
    return registry.register_entry(
        ledger, plan["plan_id"], _json(plan), _json(times), times[0], times[-1]
    )


def evaluate(plan, times, names, returns, *, ledger=None):
    """Evaluate exactly the frozen family. No discovery code is loaded here."""
    plan = _check(plan)
    sealed = plan["provenance"]["kind"] == "prospective"
    if sealed != (ledger is not None):
        raise ValueError("Only prospective plans require and accept a ledger.")
    pid = plan["plan_id"]
    number, calendar = (
        registry.consume(ledger, pid, _json(plan), _today()) if sealed else (None, None)
    )
    try:
        times, names, panel, fingerprint = _panel(times, names, returns)
        if (
            names != plan["names"]
            or len(times[0]) != len(plan["train_end"])
            or times[0] <= plan["train_end"]
            or (sealed and _json(times) != calendar)
        ):
            raise ValueError("Calendar, split or series order inconsistent with plan.")
        alpha = ALPHA / (number * (number + 1)) if sealed else ALPHA
        size = len(plan["family"])
        verdicts = [
            assess(c, times, names, panel, size, alpha, sealed) for c in plan["family"]
        ]
        limitations = [
            "Association among observed binary events only. No predictive, causal, economic or novelty claim.",
            "Grouped inference assumes long, weakly dependent periods with approximately normal estimates and a common effect.",
            "Market proxies cannot exclude latent factors, threshold artifacts, selection or changes in data availability.",
        ]
        if len(times[0]) == 17:
            limitations.append(
                "Intraday seasonality, spread effects and dependence within sessions may invalidate grouped inference. No correction across intervals or runs."
            )
        if not sealed:
            limitations.insert(
                0,
                "Replay can be repeated. No independent confirmation or error guarantee across replays.",
            )
        search = plan["report"]
        result = dict(
            version=VERSION,
            plan_id=pid,
            mode="sealed" if sealed else "diagnostic",
            provenance=plan["provenance"],
            family_number=number,
            alpha=alpha,
            attempted=search["attempted"],
            eligible=search["eligible"],
            qualifying=search["qualifying"],
            n_submitted=size,
            verdicts=verdicts,
            fingerprint=fingerprint,
            start=times[0],
            end=times[-1],
            embargo=isqrt(len(times)),
            limitations=limitations,
            method="Eight chronological groups, two-sided t(7), Bonferroni across all submissions",
        )
        encoded = _json(result)
    except Exception as error:
        if sealed:
            registry.record(ledger, pid, "failed", type(error).__name__)
        raise
    if sealed:
        registry.record(ledger, pid, "complete", encoded)
    return result
