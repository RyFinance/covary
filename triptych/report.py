"""Offline, printable evidence sheets. All inferences come from the two components."""

import json
from html import escape as h
from pathlib import Path
from string import Template

HERE = Path(__file__).parent
STATUS = {
    "consistent": "Consistent in replay",
    "fragile": "Fragile in replay",
    "unsupported": "Unsupported specification",
    "not_replicated": "Did not replicate",
    "insufficient": "Insufficient evidence",
}


def fmt(x):
    return "—" if x is None else f"{x:+.2f}".replace("-", "−")


def event(e):
    name = h(e["series"])
    when = " in the previous period" if e["lag"] else ""
    if e["transform"] == "absolute":
        return f"{name} moved more than {e['threshold']:.4%} in either direction{when}"
    return f"{name} rose{when}"


def rows(items):
    return "".join(
        f"<tr><th scope='row'>{h(str(label))}</th><td>{h(str(value))}</td></tr>"
        for label, value in items
    )


def bullets(items):
    return (
        "<ul>" + "".join(f"<li>{h(s)}</li>" for s in items) + "</ul>" if items else ""
    )


def agreement(counts, c):
    total = sum(counts[c::2])
    return (counts[c] + counts[6 + c]) / total if total else None


def headline(candidate):
    a, b, c = candidate["spec"]["events"]
    lo, hi = (agreement(candidate["counts"], i) for i in (0, 1))
    if (
        a["transform"] == b["transform"] == "return"
        and lo is not None
        and hi is not None
        and abs(hi - lo) > 0.001
    ):
        more = "more" if hi > lo else "less"
        if c["transform"] == "absolute" and not c["lag"]:
            return f"{h(a['series'])} and {h(b['series'])} aligned {more} often on larger {h(c['series'])} moves."
        return f"{h(a['series'])} and {h(b['series'])} aligned {more} often when {event(c)}."
    return h(candidate["title"])


def chart(candidate, v):
    blocks = candidate["blocks"]
    groups = v["groups"]
    if not groups:
        return ""
    samples = blocks + groups
    effects = [g["effect"] for g in samples if g["effect"] is not None]
    low, high = min(-0.1, *effects), max(0.1, *effects)
    span = high - low
    bottom = 14 - 72 * low / span
    bars = []
    for i, g in enumerate(samples):
        x = g["effect"]
        pct = 72 * (x or 0) / span
        start, end = g["start"] or "—", g["end"] or "—"
        color = "train" if i < len(blocks) else "test"
        if x is not None and x * candidate["effect"] < 0:
            color = "reverse"
        caption = f"{start} – {end}  ·  {sum(g['counts']):,} complete observations  ·  log interaction {fmt(x)}"
        label = start[5:10] if len(start) == 17 else start[:4]
        bars.append(f"""<button type="button" class="bar {color}" aria-label="{h(caption)}" aria-pressed="false">
        <span class="column" style="bottom:{bottom + min(pct, 0):.4f}%;height:{abs(pct):.4f}%"></span>
        <span class="value" style="{"bottom" if pct >= 0 else "top"}:{(bottom + pct if pct >= 0 else 100 - bottom - pct):.4f}%">{fmt(x)}</span>
        <span class="year">{h(label)}</span></button>""")
    matches = sum(
        g["effect"] is not None and g["effect"] * candidate["effect"] > 0
        for g in groups
    )
    return f"""<section class="plot">
    <div class="line"><h2>Did the pattern persist?</h2><span class="small">{matches} of {len(groups)} later groups matched the initial sign</span></div>
    <div class="bands"><span>Search</span><span>Later replay</span></div>
    <div class="chart" style="--zero:{bottom:.4f}%">{"".join(bars)}</div>
    <output aria-live="polite">Select a bar for dates, sample size and effect.</output>
    <p class="small">Bars show how much the log odds ratio changes when the third event (C) occurs versus when it does not. Zero means no change. Labels give the starting year or intraday month-day. Stripes mark the opposite sign.</p>
    </section>"""


def evidence(c, v, alpha):
    a, b, context = c["spec"]["events"]
    labels = "".join(
        f"<div><b>{key}</b>{event(e)}</div>" for key, e in zip("ABC", (a, b, context))
    )
    raw = ""
    for i in (0, 1):
        for j in (0, 1):
            off = 4 * i + 2 * j
            values = [record["counts"][off + k] for record in (c, v) for k in (0, 1)]
            raw += (
                f"<tr><th scope='row'>{'Yes' if i else 'No'} / {'Yes' if j else 'No'}</th>"
                + "".join(f"<td>{n:,}</td>" for n in values)
                + "</tr>"
            )
    agree = ""
    if a["transform"] == b["transform"] == "return":
        values = [agreement(rec["counts"], k) for rec in (c, v) for k in (0, 1)]
        agree = (
            "<tr><th scope='row'>Aligned</th>"
            + "".join(
                "<td>—</td>" if x is None else f"<td>{x:.1%}</td>" for x in values
            )
            + "</tr>"
        )
    dates = " · ".join(h(e["cell"]) + " " + h(e["date"]) for e in c["examples"])
    proxy = rows(
        [
            (key.replace("_", " ").capitalize(), fmt(record["effect"]))
            for key, record in v["proxy_strata"].items()
        ]
    )
    proxy = f"<table>{proxy}</table>" if proxy else "<p>No usable peer comparison.</p>"
    return f"""<details><summary>Event definitions &amp; observed counts</summary>
    <div class="events">{labels}</div>
    <p>Price changes are simple returns. Zero counts as non-positive. Size cutoffs use the first quarter of the search period and stay fixed. Displayed thresholds are rounded.</p>
    <div class="scroll"><table class="counts"><thead><tr><th></th><th colspan="2">Search</th><th colspan="2">Later replay</th></tr>
    <tr><th>A / B</th><th>C no</th><th>C yes</th><th>C no</th><th>C yes</th></tr></thead>
    <tbody>{raw}{agree}</tbody></table></div>
    <p>Alignment means both rose or both were non-positive, where shown. The test compares log odds ratios, with ½ added to each cell. Raw percentages are descriptive. Missing triples are excluded.</p>
    <p class="mono">First search examples by ABC cell (1 = yes)<br>{dates}</p></details>
    <details><summary>Scoring, uncertainty &amp; common drivers</summary>
    <p>{h(c["description"])}</p>
    <table>{rows([("Binary gain after search charge", f"{c['score']:.2f} bits"), ("Gain against four-state model", f"{c['refined_gain']:.2f} bits"), ("Search log interaction, pooled", fmt(c["effect"])), ("Later log interaction, pooled", fmt(v["pooled_effect"])), ("Complete later observations", v["n_complete"])])}</table>
    <p>Search gains measure how much better a prior interaction described subsequent counts than pairwise models. These scores rank candidates. They are not probabilities.</p>
    <p>The separate check averages eight later group estimates with equal weight. Its {1 - alpha:.0%} simultaneous intervals use a two-sided t test with seven degrees of freedom and Bonferroni correction across submitted candidates. Dashes indicate unavailable estimates.</p>
    <h3>Peer sensitivity</h3><p>The verifier splits later observations by the median return and median absolute return of the other series. These pooled log interactions help identify sensitivity to shared moves. They cannot rule out a common driver.</p>{proxy}
    <p class="mono">Specification {h(c["id"])}</p></details>"""


def intraday_study(manifest, evaluation):
    """Only the exact archived snapshot can display this separate follow-up."""
    if manifest["kind"] != "historical" or len(evaluation["verdicts"]) != 1:
        return None
    study = json.loads((HERE / "data" / "intraday.study.json").read_bytes())
    if (
        manifest["sha256"]["input.csv"] == study["original_input"]
        and evaluation["plan_id"] == study["original_plan"]
        and evaluation["verdicts"][0]["counts"]
        == study["original_later"]["all"]["counts"]
    ):
        return study
    return None


def follow_up(manifest, evaluation):
    """Attach the published sensitivity check only to the exact demo and specification."""
    if manifest["kind"] != "historical" or len(evaluation["verdicts"]) != 1:
        return None
    study = json.loads((HERE / "data" / "h10.study.json").read_bytes())
    v = evaluation["verdicts"][0]
    if (
        manifest["sha256"]["input.csv"] == study["snapshot_sha256"]
        and manifest["units"] == "prices"
        and v["id"] == study["candidate"]
        and v["counts"] == study["counts"]
        and v["effect"] is not None
    ):
        return study
    return None


def article(c, v, number, ev, source, study):
    if v["status"] == "unsupported":
        return f'<article id="case-{number}"><h1>Unsupported candidate {number}</h1><p>{h(v["reason"])}</p></article>'
    interval = v["interval"]
    limits = " to ".join(map(fmt, interval)) if interval else "—"
    p = "—" if v["p_adjusted"] is None else f"{v['p_adjusted']:.3g}"
    a, b, condition = c["spec"]["events"]
    lead = h(c["description"])
    if a["transform"] == b["transform"] == "return":
        parts = []
        for rec, name in [(c, "In the search period"), (v, "In the later sample")]:
            low, high = [agreement(rec["counts"], i) for i in (0, 1)]
            if None not in (low, high):
                parts.append(
                    f"{name}, the two returns aligned {high:.1%} of the time when the condition held and {low:.1%} otherwise."
                )
        lead = " ".join(parts) or lead
        if condition["transform"] == "absolute" and not condition["lag"]:
            lead = f"The condition is that {event(condition)}. " + lead
    note = ""
    if study:
        basket = study["post_hoc"]["basket"]
        simulations = study["post_hoc"]["gaussian_prefix"]
        lo, _, hi = simulations["quantiles_025_50_975"]
        x, y = [agreement(rec["counts"], 1) for rec in (c, v)]
        u, w = [agreement(rec["counts"], 0) for rec in (c, v)]
        lead = (
            f"When the British pound moved more than {condition['threshold']:.4%} either way against the dollar, "
            f"the Norwegian krone and Swedish krona agreed on direction {x:.1%} of the time, versus {u:.1%} on quieter days. "
            f"In later data the figures were <strong>{y:.1%} and {w:.1%}</strong>."
        )
        note = f"""<section class="study"><h2>What changes without the dollar?</h2>
        <p>Using a basket of the ten other currencies as the reference reduced the later pooled log interaction
        from <strong>{basket["same_rows"]["effect"]:.2f} to {basket["basket_numeraire"]["effect"]:.2f}</strong>.
        Ordinary correlations could also produce a result this large. In {simulations["draws"]:,} simulated panels
        fitted to the early returns, the middle 95% of group means ranged from {lo:.2f} to {hi:.2f}.
        The observed mean was {v["effect"]:.2f}.</p>
        <p class="small">Published follow-up on this snapshot, performed after selection. These comparisons cannot establish a distinct market mechanism. Simulations use Gaussian returns and keep the chosen rule fixed.</p></section>"""
    warning = (
        " All rates share the US dollar. Broad dollar moves could explain the pattern."
        if "series" in source
        else " Shared market factors can produce this pattern."
    )
    return f"""<article id="case-{number}">
    <div class="hero"><div><div class="eyebrow">Exploratory candidate {number:02d}</div>
    <h1>{headline(c)}</h1><p class="lead">{lead}</p></div>
    <aside><h2>{STATUS[v["status"]]}</h2><p>{h(v["reason"])}{warning}</p>
{bullets(v["flags"])}
    <table>{rows([("Mean log interaction", fmt(v["effect"])), (f"{1 - ev['alpha']:.0%} interval", limits), ("Adjusted p", p)])}</table></aside></div>
    {chart(c, v)}
    {note}
    {evidence(c, v, ev["alpha"])}
    </article>"""


def empty(search):
    note = "No specification cleared the search criteria. The verifier received an empty family."
    if search["eligible"] == 0:
        note = "No specification had enough usable observations across all four search blocks. Check coverage and variation in the input."
    extra = ""
    for miss in search["near_misses"]:
        extra += f"""<h3>Failed selection · never replayed</h3><p>{h(miss["title"])}</p>
        <p>Failed at {h(miss["reason"])}. Binary gain after search charge {miss["score"]:.2f} bits. Four-state gain {miss["refined_gain"]:.2f} bits.</p>"""
    return f'<article class="empty"><h1>No candidates advanced</h1><p>{note}</p>{extra}</article>'


def render(manifest, search, plan, evaluation):
    panel = manifest["panel"]
    source = manifest["source"]
    candidates = search["candidates"]
    verdicts = {v["id"]: v for v in evaluation["verdicts"]}
    nav = ""
    if len(candidates) > 1:
        links = "".join(
            f'<a href="#case-{i}">{i:02d} · {h(STATUS[verdicts[c["id"]]["status"]])}</a>'
            for i, c in enumerate(candidates, 1)
        )
        nav = f'<nav aria-label="Candidates">{links}</nav>'
    study = follow_up(manifest, evaluation)
    articles = "".join(
        article(c, verdicts[c["id"]], i, evaluation, source, study)
        for i, c in enumerate(candidates, 1)
    ) or empty(search)
    stages = [
        ("Specifications attempted", "attempted"),
        ("Enough observations", "eligible"),
        ("Stable across blocks", "stable"),
        ("Passed binary comparison", "binary_pass"),
        ("Passed both comparisons", "qualifying"),
        ("Model fit failures", "fit_failures"),
    ]
    flow = rows(
        [(label, f"{search[key]:,}") for label, key in stages]
        + [("Submitted after filtering", len(candidates))]
    )
    software = manifest["software"]
    bundle = dict(
        run=manifest,
        search=search,
        plan=plan,
        evaluation=evaluation,
        published_follow_up=study,
    )
    payload = json.dumps(bundle, ensure_ascii=True, allow_nan=False).replace(
        "<", r"\u003c"
    )

    def read(name):
        return (HERE / name).read_text(encoding="utf-8")

    return Template(read("sheet.html")).substitute(
        title=h(source["title"]),
        source=h(source["source"]),
        dates=f"{panel['start']} — {panel['end']}",
        mode="Simulated data"
        if manifest["kind"] == "simulation"
        else "Historical replay",
        summary=f"{search['attempted']:,} specifications · {len(candidates)} candidate{'s' if len(candidates) != 1 else ''}",
        nav=nav,
        articles=articles,
        flow=flow,
        train=f"{panel['start']} – {panel['search_end']} ({panel['split']:,} rows)",
        test=f"{panel['replay_start']} – {panel['end']} ({panel['rows'] - panel['split']:,} rows)",
        embargo=evaluation["embargo"],
        limitations=bullets(evaluation["limitations"]),
        series=h(" · ".join(panel["series"])),
        units=h(manifest["units"]),
        missing=sum(panel["missing"]),
        convention=h(" ".join(source.get(k, "") for k in ("units", "calendar"))),
        gap=panel["max_gap_days"],
        sha=manifest["sha256"]["input.csv"],
        plan_id=h(plan["plan_id"]),
        version=h(software["version"]),
        python=h(software["python"]),
        numpy=h(software["numpy"]),
        styles=read("sheet.css"),
        script=read("sheet.js"),
        payload=payload,
    )
