"""Offline, read-only evidence. No account access or trade submission."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROLES = ("instructions", "broker", "custodian", "risk")


def stamp(value):
    d = datetime.fromisoformat(value)
    if d.tzinfo is None:
        raise ValueError("Timezone required")
    return d


def number(value, *, zero=False):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?", value
    ):
        raise ValueError("Expected an unsigned decimal string")
    d = Decimal(value)
    if not zero and not d:
        raise ValueError("Expected positive value")
    return d


def reconcile(instructions, broker):
    if (
        instructions["currency"] != "USD"
        or broker["currency"] != "USD"
        or broker["account"] != instructions["account"]
        or not broker["account"]
    ):
        raise ValueError("Wrong account or currency")
    if broker["environment"] != "live":
        raise ValueError("Live records required")
    orders = {}
    for order in instructions["orders"]:
        key = order["id"]
        if (
            not key
            or key in orders
            or order["side"] not in ("buy", "sell")
            or not order["symbol"]
        ):
            raise ValueError("Invalid instruction")
        if stamp(order["decision"]) > stamp(instructions["issued"]):
            raise ValueError("Decision after instructions")
        orders[key] = order
    if not orders:
        raise ValueError("No instructions")
    executions = set()
    cost = notional = fees = Decimal(0)
    rows = []
    for r in broker["orders"]:
        if r["id"] not in orders:
            raise ValueError("Unknown or duplicate order")
        o = orders.pop(r["id"])
        if (o["symbol"], o["side"]) != (r["symbol"], r["side"]):
            raise ValueError("Wrong instrument or side")
        benchmark = number(o["price"])
        requested = number(o["quantity"])
        filled = Decimal(0)
        for event in r["fills"]:
            if not event["id"] or event["id"] in executions:
                raise ValueError("Duplicate execution")
            executions.add(event["id"])
            if (
                not stamp(instructions["issued"])
                < stamp(event["at"])
                <= stamp(broker["issued"])
            ):
                raise ValueError("Execution outside signed interval")
            qty = number(event["quantity"])
            px = number(event["price"])
            fees += number(event["fee"], zero=True)
            filled += qty
            cost += (px - benchmark) * qty * (1 if o["side"] == "buy" else -1)
            notional += benchmark * qty
        state = r["status"]
        if filled > requested or not (
            (state == "filled" and filled == requested)
            or (state == "partial" and 0 < filled < requested)
            or (state in ("canceled", "rejected") and not filled)
        ):
            raise ValueError("Execution state disagrees with quantity")
        rows.append(state)
    if orders:
        raise ValueError("Missing order outcomes")
    return dict(
        status="matched signed records",
        orders=len(rows),
        executions=len(executions),
        complete=rows.count("filled"),
        partial=rows.count("partial"),
        unfilled=rows.count("canceled") + rows.count("rejected"),
        fees_usd=str(fees),
        executed_cost_bp=float((cost + fees) * 10000 / notional) if notional else None,
    )


def signed(base, role, public, checksum, now):
    # Only public keys pinned outside the incoming evidence folder are accepted.
    data = (base / (role + ".json")).read_bytes()
    if len(data) > 8000000:
        raise ValueError("Oversized export")
    with tempfile.TemporaryDirectory() as temp:
        allowed = Path(temp) / "allowed"
        allowed.write_text(f"{role} ssh-ed25519 {public}\n")
        subprocess.run(
            [
                "ssh-keygen",
                "-Y",
                "verify",
                "-f",
                str(allowed),
                "-I",
                role,
                "-n",
                "triptych-" + role,
                "-s",
                str(base / (role + ".json.sig")),
            ],
            input=data,
            check=True,
            timeout=10,
            capture_output=True,
        )
    doc = json.loads(data)
    if (
        doc["report"] != checksum
        or doc["role"] != role
        or not stamp(doc["issued"]) <= now < stamp(doc["expires"])
    ):
        raise ValueError("Wrong report, role or validity interval")
    return doc, sha256(data).hexdigest()


def inspect(base, trust, checksum, now=None):
    """Trust provisioning and institutional independence require an outside operator."""
    now = now or datetime.now(timezone.utc)
    out = dict(
        live_authorized=False, execution="absent", custody="absent", risk="absent"
    )
    if not trust.exists():
        return dict(**out, state="no independently pinned public keys")
    try:
        keys = json.loads(trust.read_bytes())
        if (
            set(keys) != set(ROLES)
            or len(set(keys.values())) != 4
            or not all(re.fullmatch(r"[A-Za-z0-9+/]{68}", x) for x in keys.values())
        ):
            raise ValueError("Expected distinct Ed25519 keys")
        instructions, ih = signed(
            base, "instructions", keys["instructions"], checksum, now
        )
        broker, bh = signed(base, "broker", keys["broker"], checksum, now)
        if broker["instructions_sha256"] != ih or stamp(broker["issued"]) < stamp(
            instructions["issued"]
        ):
            raise ValueError("Unlinked instructions")
        out["execution"] = reconcile(instructions, broker)
        cust, ch = signed(base, "custodian", keys["custodian"], checksum, now)
        if (
            cust["broker_sha256"] != bh
            or cust["account"] != broker["account"]
            or cust["decision"] != "reconciled"
            or stamp(cust["issued"]) < stamp(broker["issued"])
        ):
            raise ValueError("Custody mismatch")
        out["custody"] = "signed reconciliation"
        risk, _ = signed(base, "risk", keys["risk"], checksum, now)
        if (
            risk["custodian_sha256"] != ch
            or stamp(risk["issued"]) < stamp(cust["issued"])
            or risk["decision"] not in ("rejected", "reviewed")
        ):
            raise ValueError("Invalid review")
        out["risk"] = risk["decision"]
        out["state"] = "signed records only"
    except (
        OSError,
        TypeError,
        KeyError,
        ValueError,
        InvalidOperation,
        subprocess.SubprocessError,
    ):
        out["state"] = "missing, expired or inconsistent evidence"
    return out
