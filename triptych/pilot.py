"""Descriptive finite-family sensitivity over the same historical candidates.
No future observations, hard-coded study IDs or changes to legacy verdicts.
"""

from . import autonomy, reserve
from .panel import digest
from verification import family


def summary(db):
    row = db.execute(
        "SELECT contract,checksum FROM reserve_family WHERE id=1"
    ).fetchone()
    if not row or digest(row["contract"]) != row["checksum"]:
        return {}
    tests = []
    ids = []
    for member in autonomy.unpack(row["contract"])["members"]:
        ident = member["id"]
        ids.append(ident)
        data = reserve.history(db, ident)
        if not data or data["training"] != member["training"] or not data["replay"]:
            return {}
        report = data["replay"]
        forecasts = [r["test"] for r in report.get("forecasts", [])]
        allocation = report.get("allocation") or {}
        tests.extend(
            forecasts
            + [dict(p=1.0)] * (3 - len(forecasts))
            + [allocation.get("test", dict(p=1.0))]
        )
    results = family.assess(tests)
    return {
        ident: dict(
            forecasts=results[i * 4 : i * 4 + 3],
            allocation=results[i * 4 + 3],
            note="Historical sensitivity only. The 32 slots share previously inspected prices. No forward results.",
        )
        for i, ident in enumerate(ids)
    }
