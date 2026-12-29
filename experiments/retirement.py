"""Export historical scenario summaries from an offline reproduction. No account data."""

from pathlib import Path
import json

from triptych import pension
from verification.retirement import summaries


def export():
    pointer, data = pension.read(pension.ROOT / ".retirement", reproduce=True)
    rows = data["scenarios"]
    pairs = {}
    for row in rows:
        if row["account"] in ("taxable", "tax-aware"):
            key = tuple(
                row[k] for k in ("years", "spending", "expense", "policy", "band")
            )
            pairs.setdefault(key, {})[row["account"]] = row
    changes = dict(improved=0, equal=0, worsened=0)
    for pair in pairs.values():
        a, b = pair["tax-aware"], pair["taxable"]
        assert a["starts"] == b["starts"]
        diff = a["completed"] - b["completed"]
        changes["improved" if diff > 0 else "worsened" if diff < 0 else "equal"] += 1
    return dict(
        evidence="Retrospective, overlapping histories. No prospective claim or authorization.",
        units="Real terminal multiples of starting wealth. Shortfall year counts from 1. Rates are fractions.",
        source=pointer,
        withdrawal_order_changes_in_completed_count=changes,
        paths=sum(s["windows"] for s in rows),
        **{k: v for k, v in data.items() if k != "scenarios"},
        scenarios=summaries(rows),
    )


if __name__ == "__main__":
    report = export()
    Path(__file__).with_suffix(".json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(report["paths"], report["withdrawal_order_changes_in_completed_count"])
