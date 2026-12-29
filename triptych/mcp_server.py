"""Read-only stdio adapter. No network requests, mutation or discovery controls."""

from contextlib import closing
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from . import instances as jobs, autonomy, research_records, links
from .report import intraday_study
from .web import directory, history, workspace

server = FastMCP(
    "Covary",
    instructions="Local financial research. Start with instance_status and list_runs. Historical replay never establishes confirmation, causation, novelty or profitability.",
)
read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
Limit = Annotated[int, Field(ge=1, le=100)]
ROOT = jobs.ROOT


@server.tool(annotations=read)
def discovery_status(compact: bool = False) -> dict:
    """Use compact=True for heartbeat and research counts. Full mode includes learning, coverage, allocations, risks and forward tests."""
    if not (ROOT / autonomy.FILE).exists():
        return {"installed": False}
    with closing(autonomy.connect(ROOT, read=True)) as db:
        if compact:
            from .brief import summary

            result = summary(db)
            result["forward_tests"] = len(result.pop("plans"))
            return result
        from . import pension

        return dict(
            **research_records.status(db),
            retirement=pension.overview(ROOT / ".retirement"),
        )


@server.tool(annotations=read)
def model_comparison(
    feed: str = "", horizon: int = 0, performance: bool = False
) -> list[dict]:
    """Current daily panels. Development choice and historical returns after 5 bp. Horizons 1, 5, 20 or 0 for all. No forward evidence. Set performance=True for CAGR, annual returns, Sharpe, Sortino, volatility and Calmar."""
    from . import model_tests

    if not (ROOT / autonomy.FILE).exists():
        return []
    with closing(autonomy.connect(ROOT, read=True)) as db:
        records = [
            r
            for r in model_tests.records(db)
            if (not feed or feed.lower() in r["feed"].lower())
            and (not horizon or horizon == r["horizon"])
        ]
        if performance:
            from .performance import models

            models(db, records, {})
        return [
            dict(
                feed=r["feed"],
                horizon=r["horizon"],
                model=r["plan"].get("model", {}).get("name"),
                **{
                    k: round(v, 5)
                    for k, v in r["result"].items()
                    if k in ("momentum", "reversal", "delayed", "drawdown")
                },
                net=round(r["result"]["model"], 5) if r["result"] else None,
                problem=r["problem"] or r.get("metric_error"),
                **(
                    {
                        "performance": {
                            **{
                                name: r["stats"][name]
                                for name in (
                                    "cagr",
                                    "sharpe",
                                    "sortino",
                                    "vol",
                                    "calmar",
                                    "start",
                                    "end",
                                )
                            },
                            "annual_returns": {
                                year: y["total"]
                                for year, y in r["stats"]["years"].items()
                            },
                            "partial_years": [
                                year
                                for year, y in r["stats"]["years"].items()
                                if y["partial"]
                            ],
                        }
                    }
                    if "stats" in r
                    else {}
                ),
            )
            for r in records
        ]


@server.tool(annotations=read)
def retirement_evidence(
    years: int = 40,
    spending_percent: int = 4,
    annual_fee_bp: int = 10,
    band: bool = False,
) -> dict:
    """Historical CPI-adjusted withdrawal scenarios and C131 distribution sensitivity. No personal advice or orders."""
    from . import pension
    from verification import retirement, reconciliation
    from pathlib import Path

    if (
        years not in (30, 40)
        or spending_percent not in (3, 4, 5)
        or annual_fee_bp not in (10, 100)
    ):
        raise ValueError("Expected 30/40 years, 3/4/5 percent and 10/100 bp")
    base = ROOT / ".retirement"
    if not (base / "latest.json").exists():
        return {"status": "no report"}
    meta, data = pension.read(base)
    rows = [
        r
        for r in data["scenarios"]
        if r["years"] == years
        and r["spending"] == spending_percent / 100
        and r["expense"] == annual_fee_bp / 10000
        and r["band"] == (0.05 if band else 0)
    ]
    evidence = reconciliation.inspect(
        base / "external",
        Path.home() / ".config/triptych/review-keys.json",
        meta["checksum"],
    )
    return dict(
        source=meta,
        annual=data["annual"],
        etfs=data["etfs"],
        scenarios=retirement.summaries(rows),
        oversight=evidence,
        comparisons=[
            dict(
                period=r["period"],
                kind=r["kind"],
                start=r["start"],
                end=r["end"],
                modeled=r["cases"]["modeled"],
                reasons=r["reasons"],
                p_raw=r["test"]["p"],
                phase_wins=r["timing"]["wins"],
                valid_phases=r["timing"]["valid"],
            )
            for r in data["comparisons"]
        ],
        limits="Overlapping US histories. Terminal values are real liquidation multiples. Tax, expense and fill assumptions are hypothetical. No suitability or live authorization.",
    )


@server.tool(annotations=read)
def theory_log(
    limit: Limit = 20, before: int | None = None, search: str = ""
) -> list[dict]:
    """Browse adaptive and randomized experiments including losses. Use before to paginate by trial number."""
    with closing(autonomy.connect(ROOT, read=True)) as db:
        return research_records.recent(db, limit, before, search)


@server.tool(annotations=read)
def theory_evidence(trial: int) -> dict:
    """Read one frozen research trial including development failures, associations, controls and historical risk."""
    with closing(autonomy.connect(ROOT, read=True)) as db:
        return research_records.evidence(db, trial)


@server.tool(annotations=read)
def cross_market_log(limit: Limit = 20, before: int | None = None) -> list[dict]:
    """List cross-market studies separately from ordinary trial IDs. Includes unsuccessful studies."""
    with closing(autonomy.connect(ROOT, read=True)) as db:
        return links.log(db, limit, before)


@server.tool(annotations=read)
def cross_market_evidence(study: int) -> dict:
    """Read frozen symbolic expressions, regimes, calibration, long-only allocation and adversarial diagnostics."""
    with closing(autonomy.connect(ROOT, read=True)) as db:
        return links.evidence(db, study)


@server.tool(annotations=read)
def instance_status(limit: Limit = 20) -> list[dict]:
    """List recent instances, their market settings, phases, progress and last saved run."""
    if not (ROOT / ".instances.sqlite").is_file():
        return []
    with closing(jobs.database(ROOT, read=True)) as db:
        return jobs.instances(db, limit)


@server.tool(annotations=read)
def recent_tests(instance_id: str, limit: Limit = 20) -> list[dict]:
    """Most recent completed triples. Each covers eight binary specifications. Lag 1 uses the preceding bar for the third series."""
    if not (ROOT / ".instances.sqlite").is_file():
        return []
    with closing(jobs.database(ROOT, read=True)) as db:
        return jobs.recent(db, instance_id, limit)


@server.tool(annotations=read)
def instance_log(instance_id: str, limit: Limit = 20) -> list[dict]:
    """Worker phase history, including errors, saved run identifiers and skipped refreshes."""
    if not (ROOT / ".instances.sqlite").is_file():
        return []
    with closing(jobs.database(ROOT, read=True)) as db:
        return jobs.recent(db, instance_id, limit, events=True)


@server.tool(annotations=read)
def list_runs(limit: Limit = 20) -> list[dict]:
    """List saved diagnostics including simulations and searches with zero candidates."""
    return history(ROOT)[:limit] if ROOT.exists() else []


@server.tool(annotations=read)
def run_evidence(run_id: str) -> dict:
    """Read audited run provenance, search counts, rejected near misses and diagnostic verdicts."""
    data = workspace(directory(ROOT, run_id))
    m, s, e = data["manifest"], data["search"], data["evaluation"]
    return dict(
        kind=m["kind"],
        source=m["source"],
        panel=m["panel"],
        search={
            k: s[k]
            for k in (
                "attempted",
                "eligible",
                "stable",
                "binary_pass",
                "qualifying",
                "fit_failures",
            )
        },
        candidates=[
            dict(
                id=c["id"],
                description=c["description"],
                spec=c["spec"],
                score=c["score"],
            )
            for c in s["candidates"]
        ],
        near_misses=[
            dict(title=c["title"], reason=c["reason"]) for c in s["near_misses"]
        ],
        evaluation=e,
        post_hoc=intraday_study(m, e) or data["study"],
    )


@server.tool(annotations=read)
def forecast_evidence(
    run_id: str, target: str | None = None, chronos: bool = False
) -> dict:
    """Read saved forecast tests. Use target e.g. BTC/USD for fold and paired group details. Set chronos for the separate optional comparison."""
    from . import lab, challenge, adaptive

    folder = directory(ROOT, run_id)
    record = (challenge if chronos else lab).read(folder)
    if not record:
        return {"available": False, "run": run_id}
    rows = record.pop("jobs")
    panels = sum(1 for _ in lab.cohort(ROOT, record["kind"]))
    for job in rows:
        job["post_hoc_library_sensitivity"] = lab.sensitivity(job, panels)
    if target and target not in {j["target"] for j in rows}:
        raise ValueError("Unknown forecast target")
    if target:
        extra = adaptive.diagnostics(folder, dict(record, jobs=rows))
        for j, stress in zip(rows, extra):
            j.update(stress)
    if target:
        reports = [j for j in rows if j["target"] == target]
    else:
        reports = [
            {
                k: v
                for k, v in j.items()
                if k
                in (
                    "target",
                    "goal",
                    "horizon",
                    "choice",
                    "status",
                    "n",
                    "selected",
                    "skip",
                    "post_hoc_library_sensitivity",
                )
            }
            for j in rows
        ]
    return dict(record, available=True, jobs=reports)


@server.tool(annotations=read)
def forward_tests(run_id: str, limit: Limit = 5) -> dict:
    """Read locally timestamped crypto forecasts and outcomes. Never request or settle a forecast."""
    from .forward import history as receipts

    return dict(
        run=run_id,
        evidence="Local descriptive receipts only. No external custody or edge claim.",
        tests=receipts(directory(ROOT, run_id), limit),
    )


@server.tool(annotations=read)
def market_window(run_id: str, limit: Limit = 20) -> dict:
    """Read the final rows of a saved panel, including blanks. Intraday labels are UTC bar starts."""
    data = workspace(directory(ROOT, run_id))
    m = data["manifest"]
    return dict(
        kind=m["kind"],
        units=m["units"],
        series=m["panel"]["series"],
        dates=data["dates"][-limit:],
        points=data["points"][-limit:],
    )


if __name__ == "__main__":
    server.run(transport="stdio")
