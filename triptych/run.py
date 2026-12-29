"""Bundle diagnostic runs without allowing discovery to observe later rows."""

import json
import platform
import tempfile
from datetime import datetime, timezone
from importlib import import_module, metadata
from pathlib import Path

import numpy as np

from .panel import Input, digest, parse

DIAGNOSTICS = {"consistent", "fragile", "not_replicated", "insufficient", "unsupported"}
RECORDS = ("search.json", "plan.json", "evaluation.json")


def encode(obj):
    return (
        json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)
        + "\n"
    ).encode()


def index(rows):
    result = {}
    for row in rows:
        key = row["id"]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("Missing or duplicate candidate ID.")
        result[key] = row
    return result


def validate(search, evaluation):
    candidates = index(search["candidates"])
    verdicts = index(evaluation["verdicts"])
    if candidates.keys() != verdicts.keys():
        raise ValueError("Every candidate requires one matching verdict.")
    if evaluation["mode"] != "diagnostic":
        raise ValueError("Expected diagnostic evaluation only.")
    if any(c["status"] != "exploratory" for c in candidates.values()):
        raise ValueError("Discovery returned a non-exploratory claim.")
    if any(
        v["status"] not in DIAGNOSTICS or not v["reason"] for v in verdicts.values()
    ):
        raise ValueError("Unknown or incomplete diagnostic verdict.")


def software():
    packages = {}
    for name in ("triptych", "discovery_engine", "verification"):
        root = Path(import_module(name).__file__).parent
        packages[name] = digest(
            encode(
                {
                    p.relative_to(root).as_posix(): digest(p.read_bytes())
                    for p in sorted(root.rglob("*.py"))
                }
            )
        )
    return dict(
        version=metadata.version("triptych-discovery"),
        python=platform.python_version(),
        numpy=np.__version__,
        platform=platform.system(),
        arch=platform.machine(),
        module_sha256=packages,
    )


def compute(data, panel, target, progress, observe=None):
    import discovery_engine
    import verification

    def record(name, value):
        path = target / name
        path.write_bytes(encode(value))
        return json.loads(path.read_bytes())

    progress(
        f"Searching {panel.split:,} observations across {len(panel.names)} series …"
    )
    search = record(
        "search.json",
        discovery_engine.discover(
            *panel.block(), **({"observe": observe} if observe else {})
        ),
    )
    progress(
        f"Freezing {len(search['candidates'])} candidates from {search['attempted']:,} attempted specifications …"
    )
    plan = record(
        "plan.json",
        verification.freeze(
            search,
            *panel.block(),
            provenance={"kind": data.kind, "source": data.source["source"]},
        ),
    )
    progress(
        f"Replaying independently on {len(panel.times) - panel.split:,} later observations …"
    )
    evaluation = record(
        "evaluation.json", verification.evaluate(plan, *panel.block(later=True))
    )
    # Reload the persisted records so an adapter cannot alter the displayed search or plan.
    search, plan = [json.loads((target / name).read_bytes()) for name in RECORDS[:2]]
    if (
        plan["report"] != search
        or evaluation["plan_id"] != plan["plan_id"]
        or evaluation["provenance"] != plan["provenance"]
        or evaluation["n_submitted"] != len(search["candidates"])
    ):
        raise ValueError(
            "Search, frozen plan and evaluation do not describe the same run."
        )
    validate(search, evaluation)
    return search, plan, evaluation


def run(data: Input, destination=None, progress=print, *, observe=None):
    from .report import render

    panel = parse(data)
    if panel.split < 320:
        raise ValueError(
            "Search needs at least 640 return rows (641 price rows) for four training blocks. Several thousand are recommended."
        )
    started = datetime.now(timezone.utc)
    if destination is None:
        destination = Path("runs") / started.strftime("%Y%m%d-%H%M%S-%f")
    destination = destination.absolute()
    if destination.exists():
        raise FileExistsError(
            f"Choose a new output directory. {destination} already exists."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)
        (stage / "input.csv").write_bytes(data.raw)
        search, plan, evaluation = compute(data, panel, stage, progress, observe)
        manifest = dict(
            schema=1,
            created=started.isoformat(),
            kind=data.kind,
            units=data.units,
            source=data.source,
            panel=panel.summary(),
            software=software(),
            sha256={
                name: digest((stage / name).read_bytes())
                for name in ("input.csv", *RECORDS)
            },
        )
        (stage / "report.html").write_text(
            render(manifest, search, plan, evaluation), encoding="utf-8"
        )
        manifest["sha256"]["report.html"] = digest((stage / "report.html").read_bytes())
        (stage / "manifest.json").write_bytes(encode(manifest))
        # Reserve the name without ever replacing an existing run. Manifest marks completion.
        destination.mkdir(mode=0o700)
        for name in ("input.csv", *RECORDS, "report.html", "manifest.json"):
            (stage / name).rename(destination / name)
    return destination, evaluation


def replay(directory, progress=print):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        raise ValueError("Unknown manifest version.")
    if not all(
        isinstance(manifest.get(k), dict)
        for k in ("sha256", "source", "panel", "software")
    ):
        raise ValueError("Invalid run manifest.")
    for name in ("input.csv", *RECORDS, "report.html"):
        if digest((directory / name).read_bytes()) != manifest["sha256"][name]:
            raise ValueError(f"Checksum mismatch for {name}. Run left untouched.")
    data = Input(
        (directory / "input.csv").read_bytes(),
        manifest["units"],
        manifest["kind"],
        manifest["source"],
    )
    panel = parse(data)
    if panel.summary() != manifest["panel"] or data.source["sha256"] != digest(
        data.raw
    ):
        raise ValueError("Panel metadata does not match the saved input.")
    if software() != manifest["software"]:
        progress("Software or platform differs. Exact reproduction may fail.")
    with tempfile.TemporaryDirectory() as temp:
        _, plan, ev = compute(data, panel, Path(temp), progress)
        # Reconstruct the previous daily build's identifiers only. All three
        # records must still match the original bytes, including the plan hash.
        prior = json.loads((directory / "plan.json").read_bytes())
        legacy = (
            prior["implementation"]
            == "683773e72feb167fd16faa7f10f6b725a9346a3ddbb8ee76f330cfd7c624f20e"
            and len(panel.times[0]) == 10
            and plan["implementation"] != prior["implementation"]
        )
        if legacy:
            plan["implementation"] = prior["implementation"]
            plan.pop("plan_id")
            plan["plan_id"] = digest(
                json.dumps(
                    plan, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode("ascii")
            )
            ev["plan_id"] = plan["plan_id"]
            for name, doc in (("plan.json", plan), ("evaluation.json", ev)):
                (Path(temp) / name).write_bytes(encode(doc))

        for name in RECORDS:
            if digest((Path(temp) / name).read_bytes()) != manifest["sha256"][name]:
                raise ValueError(
                    f"Recomputation differs at {name}. Original run preserved."
                )
    if legacy:
        progress(
            "Science records match after restoring the previous daily verifier build ID."
        )
        return "legacy"
    progress("Exact match for search, frozen plan and diagnostic evaluation.")
