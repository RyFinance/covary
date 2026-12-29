"""Native research log with separate development and replay evidence."""

from contextlib import closing
from datetime import datetime, timezone
import sqlite3
import sys
import json
import time
import numpy as np
from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QSplitter,
    QWidget,
    QLineEdit,
    QTextEdit,
    QTabWidget,
)
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from discovery_engine import explore
from verification import economics
from . import autonomy as engine, research_records as records, instances, links
from .desktop import label, row, button, table, populate, INK, DIM, ERROR, Trace


def stamp(ts):
    return (
        datetime.fromtimestamp(ts, timezone.utc).strftime("%m-%d %H:%M:%S")
        if ts
        else "—"
    )


def percent(v):
    return f"{v:+.2%}" if v is not None else "—"


def hurdle(test):
    value = test["observed_t"]
    if value is None:
        return test["status"] + (
            " · need ≥80 days" if test["status"] == "too few days" else ""
        )
    return f"legacy t {value:+.2f}   ·   requires > {test['required_t']:.2f}"


def allocation_summary(row):
    r = row["report"]
    policy = r.get("policy")
    key = f"C{row['id']}"
    if not policy:
        return (key, row["target"], "—", "—", "—", "—", "—", r["status"])
    case = r["cases"]["modeled"]
    strategy = case.get("strategy", {})
    return (
        key,
        row["target"],
        policy["rule"] + " " + str(policy["interval"]),
        percent(strategy.get("annual")),
        percent(case.get("equal", {}).get("annual")),
        percent(strategy.get("drawdown")),
        f"${strategy['fees']:,.0f}" if strategy else "—",
        "check dates" if "timing" in r else r["status"],
    )


def reserve_detail(extra):
    if not extra or not extra.get("replay"):
        return []
    record = extra["replay"]
    if "error" in record:
        return ["", record["error"]]
    lines = []
    if a := record.get("allocation"):
        lines.extend(
            [
                "",
                "ALLOCATION   /   historical · $100k start",
                "Long only · price returns · no distributions added",
            ]
        )
        if p := a.get("policy"):
            lines.append(
                f"{p['rule']} · every {p['interval']} sessions · band {p['band']:.0%}"
            )
            lines.append("Annualized after simulated costs")
            lines.append("            Rule     Equal     Hold")
            for key, c in a["cases"].items():
                if "error" in c:
                    lines.append(key + " · " + c["error"])
                    continue
                lines.append(
                    f"{key:<9}"
                    + "".join(
                        f"{c[k]['annual']:>9.2%}" for k in ("strategy", "equal", "hold")
                    )
                )
            if r := a["cases"]["modeled"].get("strategy"):
                lines.extend(
                    [
                        f"{r['days']} days · ${r['fees']:,.0f} modeled trading costs",
                        f"{r['turnover']:.2f}× turnover/year incl. entry and exit",
                        f"Drawdown {r['drawdown']:.2%} · worst 5% mean {r['tail']:.2%}",
                    ]
                )
            if "p" in a["test"]:
                lines.append(f"Vs equal · raw p {a['test']['p']:.3f} · exploratory")
            if t := a.get("timing"):
                lines.append(
                    f"Beat both controls on {t['wins']}/{t['valid']} start dates."
                )
                lines.append(
                    f"Median advantage {t['median'] * 10000:+.1f} bp a year."
                    if t["median"] is not None
                    else "No usable dates"
                )
            lines.extend(a["reasons"])
        lines.append("Historical only · no retirement suitability assessment")
    lines.extend(["", "CALIBRATION   /   forecast lift vs self"])
    for m in record["forecasts"]:
        lines.append(
            f"{' − '.join(m['pair'])}   {percent(m['raw'])} → {percent(m['lift'])}   weight {m['scale']:.0%}"
        )
    lines.append("Zero weight reverts to the self model.")
    return lines


def describe_link(rec):
    plan = rec.get("development", {})
    audit = rec.get("audit", {})
    lines = [
        f"C{rec['id']}   {rec['driver']} → {rec['target']}",
        rec["created"],
        "Historical · independent of the forward ledger",
    ]
    lines.extend(reserve_detail(rec.get("reserve")))
    if sensitivity := rec.get("historical_holm"):
        lines.extend(
            [
                "",
                "HOLM   /   32 historical checks",
                "Adjusted p · allocation "
                + f"{sensitivity['allocation']['adjusted']:.3f}",
                "Forecasts · "
                + " / ".join(f"{f['adjusted']:.3f}" for f in sensitivity["forecasts"]),
                "Reused history · separate from sealed tests.",
            ]
        )
    if rec["problem"]:
        lines.append(
            ("Recovered · " if rec["phase"] == "done" else "") + rec["problem"]
        )
    if not plan:
        return "\n".join(lines)
    lines.extend(
        [
            "",
            f"FIT   /   v{plan['version']}   ·   {plan['attempted']} specifications",
            f"{plan['rows']:,} aligned rows   ·   {plan['guard']} extra driver lag",
            f"Through {plan['train_end']}   ·   feedback to {plan['feedback_end']}",
            "Price terms use tanh(100 × return).",
            "Quiet / active split at median activity in the first half of training."
            if plan["version"] >= 3
            else "Quiet / active split at median training activity.",
            "Predict half the pair’s return difference two bars ahead.",
            "Development   ·   " + ("passed" if rec["passed"] else "rejected"),
            "Parent   ·   " + (f"C{rec['parent']}" if rec["parent"] else "none"),
            "",
            "FORECAST   /   reduction in squared error vs self",
        ]
    )
    screens = rec.get("screens", {})
    for j, m in enumerate(rec.get("forecasts", [])):
        lines.extend(
            [
                f"{' − '.join(m['pair'])}    {m['region']}   ·   {m['rows']:,} outcomes",
                m["expression"],
                f"{percent(m['lift'])}   ·   {m['contrast']['status']}",
                hurdle(screens["forecasts"][j])
                if j < len(screens.get("forecasts", []))
                else "",
                "",
            ]
        )
    lines.append("BLEND   /   " + (rec["verdict"] or rec["phase"]).upper())
    if plan["version"] == 2:
        lines.append("Skip predicted moves ≤ 10 bp.")
    elif plan["version"] >= 3:
        lines.append("Two walk-forward checks · entry above estimated round trip.")
        if plan["version"] == 4:
            lines.append("Includes price-only challenger fits.")
    if not rec["passed"]:
        lines.append("Diagnostic only · no development pass.")
    for m in rec.get("signals", []):
        lines.append(
            f"{m['weight']:.1%}    {' − '.join(m['pair'])}   ·   {m['region']}"
        )
        lines.append(f"  {m['expression']}   β {m['slope']:+.5f}")
    if "net" in audit:
        net = audit["net"]
        ratio = net["sharpe"]
        lines.extend(
            [
                "",
                f"{net['days']} days   ·   turnover {net['turnover']:.1f}×",
                "Total return by one-way cost",
                *(
                    f"  {k} bp    {percent(net['returns'][k])}"
                    for k in ("0", "2", "5", "10")
                ),
                "2 bp Sharpe (HAC)   "
                + ("withheld" if ratio is None else f"{ratio:.2f}"),
                f"2 bp drawdown   {net['drawdown']:.2%}",
                "",
                "CHALLENGES   /   5 bp   ·   daily mean",
                f"Blend {audit['daily_mean_5bp'] * 10000:+.2f} bp   ·   self {audit['self_mean_5bp'] * 10000:+.2f} bp",
                f"Delayed {audit['delayed_mean_5bp'] * 10000:+.2f} bp",
                f"Timing shifts matching or beating blend   {audit['placebo_at_least']}/{len(audit['placebo_means'])}",
            ]
        )
        if "beta" in audit:
            lines.append(f"Basket exposure   β {audit['beta']:+.3f}")
    for k, t in screens.get("portfolio", {}).items():
        lines.append(("Vs cash" if k == "cash" else "Vs self") + "   ·   " + hurdle(t))
    if screens:
        lines.extend(["", screens["assumptions"]])
    if execution := audit.get("execution"):
        lines.extend(["", "EXECUTION   /   " + execution["status"].upper()])
        if "sizes" in execution:
            lines.extend(
                [
                    f"{execution['quoted']}/{execution['orders']} order legs with observed bid/ask.",
                    "Fallback half-spread 5 bp · plus 1 bp and modeled impact.",
                    "Withhold above 1% of any bar’s volume.",
                ]
            )
            for size in execution["sizes"]:
                estimate = (
                    percent(size["net"]) if size["net"] is not None else "withheld"
                )
                lines.append(
                    f"${size['capital']:,}    {estimate}   ·   {size['mean_bp']:.1f} bp avg cost"
                    f"   ·   {size['peak']:.2%} peak volume"
                )
    lines.extend(["", *audit.get("reasons", []), "", rec["limits"]])
    return "\n".join(lines)


def describe(rec):
    r = rec["recipe"]
    items = [
        f"#{rec['id']}    {rec['feed']}    {rec['objective'].upper()}",
        "",
        "EXPRESSION   /   trailing bars",
    ]
    for n, op, w in r["terms"]:
        items.append(f"{n}  {op}({w})")
    for op in dict.fromkeys(t[1] for t in r["terms"]):
        items.append(f"{op}   {explore.FORMULAS[op]}")
    items.append("Event cuts use transformed values, not price moves.")
    if rec["problem"]:
        items.extend(["", rec["problem"]])
    if not rec.get("coaching"):
        return "\n".join(items)
    c = rec["coaching"]
    s = rec["search"]
    items.extend(
        [
            "",
            f"LEARNING   /   {r['arm']}    parent {r['parent'] or '—'}",
            f"Family before test    {r['prior'][0]} gains  {r['prior'][1]} misses",
            f"Feedback              {rec['lesson']}",
            f"Structure             {c['structure']['reason']}",
            f"Portfolio             {c['economics']['status']}",
            "",
            f"SEARCH   /   frozen through {rec['train_end']}",
            f"{s['attempted']} tried  ·  {s['eligible']} eligible  ·  {s['stable']} stable",
            f"{s['binary_pass']} binary  ·  {s['qualifying']} qualified  ·  {rec['submitted']} sent",
        ]
    )
    for miss in s["near_misses"]:
        items.extend(["", miss["title"], miss["reason"]])
    if "association" not in rec:
        return "\n".join(items)
    ev = rec["association"]
    items.extend(["", "LATER ASSOCIATIONS   /   historical"])
    if not ev["verdicts"]:
        items.append("No association submitted.")
    desc = {a["id"]: a for a in s["candidates"]}
    for v, check in zip(ev["verdicts"], rec["sensitivity"]["association"]):
        items.extend([v["status"].upper(), desc[v["id"]]["title"], v["reason"]])
        if v["p_adjusted"] is not None:
            items.append(
                f"Within-run p {v['p_adjusted']:.4g}  ·  effect {v['effect']:+.3f}"
            )
        if shuffle := rec.get("time_shuffle", {}).get(v["id"]):
            items.append(
                f"Time shuffles as extreme   {shuffle['as_extreme']}/{shuffle['usable']} usable of {shuffle['draws']}   ·   descriptive only"
            )
        if check["p_sensitivity"] is not None:
            items.append(f"Across-search sensitivity p {check['p_sensitivity']:.4g}")
        if check["residual"] is not None and check["raw"] is not None:
            items.append(
                f"Peer adjustment {check['raw']:+.3f} → {check['residual']:+.3f}"
            )
        else:
            items.append("External peer adjustment unavailable")
        items.extend(v["flags"])
    e = rec["economics"]
    test = rec["sensitivity"]["portfolio"]
    items.extend(["", "5 BP STRESS   /   " + test["status"].upper()])
    for k in ("cash", "reversal"):
        if k in test:
            contrast = test[k]
            message = f"vs {k}    {contrast['status']}"
            if "p_sensitivity" in contrast:
                message += f"   p × trials {contrast['p_sensitivity']:.4g}"
            items.append(message)
    pick = rec["strategy"]["winner"]
    items.extend(
        [
            "",
            "PORTFOLIO   /   separate from associations",
            f"{e['status'].upper()}   ·   12 training variants",
        ]
    )
    if pick:
        items.append(f"{pick['policy']}   ·   update every {pick['hold']} bars")
    if "net" in e:
        m = e["net"]
        ratio = f"{m['sharpe']:.2f}" if m["sharpe"] is not None else "withheld"
        items.extend(
            [
                f"{m['days']} days   ·   turnover {m['turnover']:.1f}×",
                f"Sharpe (HAC) {ratio}   ·   drawdown {m['drawdown']:.2%}",
                f"Worst day {m['worst']:.2%}   ·   {m['positive_blocks']}/8 positive blocks",
                "Cost per one-way trade  /  total return",
            ]
        )
        items.extend(
            f"  {k:>2} bp    {percent(v)}"
            for k, v in sorted(m["returns"].items(), key=lambda kv: int(kv[0]))
        )
        items.extend(
            [
                f"Fade at 2 bp       {percent(e['control']['returns']['2'])}",
                f"Delay at 2 bp      {percent(e['delayed']['returns']['2'])}",
            ]
        )
        if gate := rec.get("schedule"):
            items.extend(["", "REBALANCE STARTS   /   5 BP", gate["status"].upper()])
            if "starts" in gate:
                count = len(gate["starts"])
                items.extend(
                    [
                        f"Median {percent(gate['median'])}   ·   worst {percent(gate['worst'])}",
                        f"Profitable {gate['profitable']}/{count}   ·   beat reversal {gate['wins']}/{count}",
                        "Historical simulation only. Execution unverified.",
                    ]
                )
            else:
                items.append(gate["reason"])
        control = rec["simple_control"]
        items.extend(
            [
                "",
                "POST HOC   /   5 BP TOTAL RETURNS",
                f"Trained rule       {percent(m['returns']['5'])}",
            ]
        )
        if "net" in control:
            items.append(
                f"Follow every bar   {percent(control['net']['returns']['5'])}"
            )
            items.append(
                f"Follow gross       {percent(control['net']['returns']['0'])}"
            )
            items.append(f"Follow turnover    {control['net']['turnover']:.1f}×")
        else:
            items.append("Follow unavailable · " + control["reason"])
    else:
        items.append(e["reason"])
    items.extend(
        [
            "",
            rec["limits"],
            "",
            f"Input    {rec['sha'][:24]}",
            f"Plan     {rec['plan_id'][:24]}",
        ]
    )
    return "\n".join(items)


def curve(panel, rec):
    if "net" not in rec.get("economics", {}):
        return None
    times, names, x = panel.block(later=True)
    recipe = rec["recipe"]
    pick = rec["strategy"]["winner"]
    f = explore.compile_panel(recipe, times, names, x)[2]
    w = economics.positions(f, pick["policy"])
    gross, turnover, idx, n = economics.path(
        times, engine.inputs(recipe, names, x), w, pick["hold"]
    )
    y = np.expm1(
        np.bincount(idx, weights=np.log1p(gross - turnover * 0.0002), minlength=n)
    )
    nav = 100 * np.cumprod(1 + y)
    return dict(
        manifest=dict(units="prices", source={}, panel={"split": 0}),
        value_label="NAV",
        dates=sorted({t[:10] for t in times}),
        points=nav[:, None].tolist(),
    )


class EvidenceHeadings(QSyntaxHighlighter):
    """Give evidence sections hierarchy without changing copied text."""

    def highlightBlock(self, text):
        heading, separator, _ = text.partition("   /   ")
        if separator and heading.isupper():
            style = QTextCharFormat()
            style.setForeground(QColor(INK))
            style.setFontWeight(QFont.Bold)
            self.setFormat(0, len(heading), style)


class Discovery(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Autonomous discovery")
        self.resize(1320, 810)
        self.root = instances.ROOT
        self.proc = None
        self.cache = None
        self.pages = [None]
        self.rows = []
        self.current = None
        layout = QVBoxLayout(self)
        self.health = label("")
        self.cross = button("Cross-market", self.switch_mode)
        self.cross.setCheckable(True)
        self.pause = button("Pause", self.toggle)
        self.follow = button("Follow latest", lambda: self.refresh(True))
        self.follow.setCheckable(True)
        self.follow.setChecked(True)
        self.check = button("Reproduce", self.verify)
        layout.addLayout(
            row(
                self.health,
                None,
                button("Retirement", self.open_retirement),
                self.cross,
                self.follow,
                self.pause,
                self.check,
            )
        )
        self.info = label("", "section")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        split = QSplitter()
        layout.addWidget(split, 1)
        left = QWidget()
        a = QVBoxLayout(left)
        a.setContentsMargins(0, 0, 8, 0)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Symbol, trial family, feed, failure, mutation…")
        self.find.textChanged.connect(self.reset)
        self.prev = button("Newer", lambda: self.page(False))
        self.next = button("Older", lambda: self.page(True))
        a.addLayout(row(self.find, self.prev, self.next))
        self.grid = table(["#", "EXPRESSION", "FEED", "POLICY", "LEARNED", "REPLAY"])
        self.grid.setWordWrap(False)
        self.grid.currentCellChanged.connect(self.choose)
        self.grid.cellClicked.connect(lambda *_: self.follow.setChecked(False))
        self.grid.verticalHeader().setDefaultSectionSize(42)
        a.addWidget(self.grid, 3)
        tabs = QTabWidget()
        a.addWidget(tabs, 2)
        self.flow_label = label("")
        self.flow_label.setWordWrap(True)
        layout.addWidget(self.flow_label)
        self.intake = table(["FEED", "FIRST BAR", "DAYS", "PRICES", "RETURNS", "GAPS"])
        self.liquid = table(
            ["FEED", "OBSERVED UTC", "OHLCV", "VWAP", "TRADE COUNT", "BID/ASK"]
        )
        self.allocations = table(
            [
                "ID",
                "HISTORY",
                "RULE / DAYS",
                "ANN.",
                "EQUAL",
                "DRAWDOWN",
                "COST",
                "REPLAY",
            ]
        )
        self.allocations.cellDoubleClicked.connect(self.inspect_allocation)
        self.stats = table(["GOAL", "FAMILY", "DRAW", "TRIALS", "GAINS", "MISSES"])
        self.misses = table(["STAGE", "OUTCOME", "COUNT"])
        self.feeds = table(["BASKET", "THROUGH · UTC", "NEXT CHECK", "STATE"])
        self.future = table(["#", "FEED", "START", "END EXCL.", "STATE", "RESULT"])
        self.activity = table(["UTC", "EVENT"])
        for title, t in [
            ("Data flow", self.intake),
            ("Allocations", self.allocations),
            ("Liquidity", self.liquid),
            ("Learning", self.stats),
            ("Failures / risk", self.misses),
            ("Feeds", self.feeds),
            ("Future tests", self.future),
            ("Activity", self.activity),
        ]:
            tabs.addTab(t, title)
        split.addWidget(left)
        right = QWidget()
        b = QVBoxLayout(right)
        b.setContentsMargins(8, 0, 0, 0)
        self.title = label("", "section")
        b.addWidget(self.title)
        self.plot = Trace()
        b.addWidget(self.plot, 1)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.headings = EvidenceHeadings(self.detail.document())
        b.addWidget(self.detail, 3)
        split.addWidget(right)
        split.setSizes([855, 445])
        split.setChildrenCollapsible(False)
        self.message = label(
            "Research only   /   Replay never trains the search. Repeated history can inflate Sharpe. No orders."
        )
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self.refresh(True)

    def inspect_allocation(self, row, *_):
        key = self.allocations.item(row, 0).text()
        self.follow.setChecked(False)
        if not self.cross.isChecked():
            self.cross.click()
        self.find.setText(key)

    def open_retirement(self):
        from .retirement_view import Retirement

        if not hasattr(self, "retirement"):
            self.retirement = Retirement(self, self.root)
        else:
            self.retirement.load()
        self.retirement.show()
        self.retirement.raise_()
        self.retirement.activateWindow()

    def switch_mode(self):
        self.current = None
        self.find.clear()
        self.find.setPlaceholderText(
            "Driver, target feed, C number or verdict…"
            if self.cross.isChecked()
            else "Symbol, trial family, feed, failure, mutation…"
        )
        self.reset()

    def reset(self):
        self.pages = [None]
        self.refresh(True)

    def page(self, older):
        if older and self.rows:
            self.pages.append(self.rows[-1]["id"])
        elif len(self.pages) > 1:
            self.pages.pop()
        self.follow.setChecked(False)
        self.refresh(True)

    def toggle(self):
        with closing(engine.connect(self.root)) as db:
            value = not engine.paused(db)
            db.execute("UPDATE daemon SET paused=?", (int(value),))
            engine.note(db, "Pause requested" if value else "Resume requested")
        self.refresh(True)

    def refresh(self, force=False):
        if not force and not self.isVisible():
            return
        if not (self.root / engine.FILE).exists():
            self.health.setText("Service absent · see docs/AUTONOMY.md")
            self.pause.setEnabled(False)
            return
        try:
            with closing(engine.connect(self.root, read=True)) as db:
                service = dict(db.execute("SELECT * FROM daemon").fetchone())
                active = bool(
                    service["heartbeat"]
                    and time.time()
                    - datetime.fromisoformat(service["heartbeat"]).timestamp()
                    < 180
                )
                state = (
                    "OFFLINE"
                    if not active
                    else "PAUSED"
                    if service["paused"]
                    else "ACTIVE"
                )
                self.pause.setText("Resume" if service["paused"] else "Pause")
                self.health.setText(
                    f"{state}   ·   {service['phase']}   ·   Next {stamp(service['next'])[-8:]} UTC"
                    if state == "ACTIVE"
                    else state
                )
                if not force and self.cache == service["heartbeat"]:
                    return
                self.cache = service["heartbeat"]
                data = records.status(db)
                if self.follow.isChecked():
                    self.pages = [None]
                cross = self.cross.isChecked()
                read = links.log if cross else records.recent
                rows = read(db, 101, self.pages[-1], self.find.text())
        except (OSError, sqlite3.Error) as exc:
            self.health.setText(str(exc))
            return
        counts = data["counts"]
        self.info.setText(
            f"{counts['batches']:,} batches    ·    {counts['interactions'] or 0:,} association tests    ·    {counts['portfolios'] or 0:,} portfolio tests    ·    {counts['submissions'] or 0} associations submitted"
        )
        if cross:
            log = data["cross_market"]
            self.info.setText(
                f"{log['studies']:,} studies    ·    {log['fits']:,} equation fits    ·    {log['blends']} multi-pair blends    ·    {log['passed']} development passes    ·    {log['leads']} research leads"
            )
        self.grid.setHorizontalHeaderLabels(
            ["ID", "DRIVER → TARGET", "FITS", "PAIRS", "DEV", "REPLAY"]
            if cross
            else ["#", "EXPRESSION", "FEED", "POLICY", "LEARNED", "REPLAY"]
        )
        self.next.setEnabled(len(rows) > 100)
        self.prev.setEnabled(len(self.pages) > 1)
        self.rows = rows[:100]
        values = []
        for r in self.rows:
            if cross:
                values.append(
                    [
                        f"C{r['id']}",
                        f"{r['driver']}  →  {r['target']}\n{r['created'][5:19].replace('T', ' ')} UTC",
                        r["attempts"] or "—",
                        r["components"] or "—",
                        "—"
                        if r["passed"] is None
                        else "passed"
                        if r["passed"]
                        else "rejected",
                        r["verdict"] or r["phase"],
                    ]
                )
                continue
            terms = r["terms"]
            symbols = " ".join(t[0] for t in terms)
            windows = "·".join(str(t[2]) for t in terms)
            verdict = r["verdict"] or "—"
            if "," in verdict:
                parts = verdict.split(", ")
                verdict = f"{parts.count('consistent')}/{len(parts)} consistent"
            if r["risk"] == "exploratory" and r["grade"]:
                r["risk"] = r["grade"]
            values.append(
                [
                    r["id"],
                    symbols + "\n" + r["family"] + "  " + windows,
                    r["feed"],
                    r["objective"] + "\n" + r["arm"],
                    r["lesson"] or r["phase"],
                    verdict + "\n" + (r["risk"] or "—"),
                ]
            )
        self.grid.blockSignals(True)
        populate(self.grid, values)
        for i, r in enumerate(self.rows):
            self.grid.item(i, 5).setForeground(
                QColor(
                    INK
                    if r.get("submitted")
                    or r.get("grade") == "research lead"
                    or r.get("passed")
                    else DIM
                )
            )
        idx = (
            0
            if self.follow.isChecked()
            else next(
                (i for i, r in enumerate(self.rows) if r["id"] == self.current), 0
            )
        )
        self.grid.setCurrentCell(idx, 0)
        self.grid.blockSignals(False)
        self.choose(idx)
        vol = data["volume"]
        traffic = (
            f"{vol['requests']:,} requests · {vol['body_bytes'] / 1e6:.2f} MB received"
            if vol["since"]
            else "Network meter awaiting refresh"
        )
        self.flow_label.setText(
            f"{vol['symbols']} instruments   /   {vol['quotes']:,} prices  →  {vol['usable']:,} returns   /   {vol['saved_bytes'] / 1e6:.2f} MB saved research   /   {traffic}"
        )
        self.flow_label.setToolTip(
            vol["units"] + " Since " + str(vol["since"] or "next scheduled fetch")
        )
        flow = data["intake"]
        entries = [
            (
                r["name"],
                r["first"][:10],
                r["sessions"],
                f"{r['quotes']:,}",
                f"{r['usable']:,}",
                f"{r['slots'] - r['usable']:,}",
            )
            for r in flow
        ]
        entries.insert(
            0,
            (
                "TOTAL",
                f"{sum(r['bytes'] for r in flow) / 1e6:.2f} MB · current inputs",
                "—",
                f"{sum(r['quotes'] for r in flow):,}",
                f"{sum(r['usable'] for r in flow):,}",
                f"{sum(r['slots'] - r['usable'] for r in flow):,}",
            ),
        )
        populate(self.intake, entries)
        populate(self.allocations, [allocation_summary(r) for r in data["allocations"]])
        for i, r in enumerate(data["allocations"]):
            self.allocations.item(i, 7).setToolTip(
                "Double-click for historical controls and cost stress. Starting capital $100,000."
            )

        fields = ("bars", "vwap", "counts", "quotes")
        tape = data["liquidity"]
        access = data["quote_access"]
        quote_state = access[0]["state"] if access else "quote sample pending"
        populate(
            self.liquid,
            [
                (
                    "TOTAL BARS",
                    quote_state,
                    *(f"{sum(r[k] for r in tape):,}" for k in fields),
                )
            ]
            + [
                (
                    r["feed"],
                    r["created"][:19].replace("T", " "),
                    *(f"{r[k]:,}" for k in fields),
                )
                for r in tape
            ],
        )
        populate(
            self.stats,
            [
                (
                    r["objective"],
                    r["family"],
                    r["arm"],
                    r["n"],
                    r["wins"],
                    r["n"] - r["wins"],
                )
                for r in data["learning"]
            ],
        )
        populate(
            self.misses,
            [(r["objective"], r["lesson"], r["n"]) for r in data["losses"]]
            + [("portfolio replay", r["risk"], r["n"]) for r in data["risk"]]
            + [("5 bp stress", r["grade"], r["n"]) for r in data["stress"]],
        )
        populate(
            self.feeds,
            [
                (
                    r["name"],
                    r["end"] or "pending",
                    stamp(r["due"]) if r["due"] else "queued",
                    r["error"] or ("cached" if r["end"] else "pending"),
                )
                for r in data["feeds"]
            ],
        )
        for i, feed in enumerate(data["feeds"]):
            if feed["error"]:
                self.feeds.item(i, 3).setForeground(QColor(ERROR))
        populate(
            self.future,
            [
                (
                    r["trial"],
                    r["feed"],
                    r["start"],
                    r["end"],
                    r["status"],
                    json.loads(r["result"])["status"] if r["result"] else "withheld",
                )
                for r in data["paper"]
            ]
            + [
                (
                    f"C{r['id']}",
                    r["driver"] + " → " + r["target"],
                    r["start"],
                    r["end"],
                    r["status"],
                    r["result"]["status"] if r["result"] else "withheld",
                )
                for r in data["annual"]
            ],
        )
        if family := data["family"]:
            result = family["result"]
            i = self.future.rowCount()
            self.future.insertRow(i)
            from PySide6.QtWidgets import QTableWidgetItem

            for c, value in enumerate(
                (
                    "H32",
                    "Holm · 24 forecasts + 8 allocations",
                    family["start"],
                    family["end"],
                    family["status"],
                    result["status"] if result else "withheld",
                )
            ):
                self.future.setItem(i, c, QTableWidgetItem(value))
            tip = "One joint evaluation at 5% · no interim scores."
            if result:
                tip = result.get("reason") or "\n".join(
                    f"{m['target']} · adjusted p "
                    + " / ".join(f"{s['adjusted']:.4g}" for s in m["screens"])
                    for m in result["results"]
                )
            self.future.item(i, 5).setToolTip(tip)
        for i, r in enumerate(data["annual"], start=len(data["paper"])):
            result = r["result"]
            detail = "Sealed · no interim scoring"
            if result:
                detail = result.get("reason") or "\n".join(
                    [result["economics"]["verdict"], *result["economics"]["reasons"]]
                    + [
                        f"{f['expression']} · {percent(f['lift'])} · {f['contrast']['status']}"
                        for f in result["forecasts"]
                    ]
                )
            self.future.item(i, 5).setToolTip(detail)
        populate(
            self.activity, [(r["at"][11:19], r["message"]) for r in data["activity"]]
        )

    def choose(self, index, *_):
        if not 0 <= index < len(self.rows):
            self.current = None
            self.detail.clear()
            self.title.setText("No matching trials")
            self.plot.data = None
            self.plot.update()
            self.check.setEnabled(False)
            return
        self.current = self.rows[index]["id"]
        with closing(engine.connect(self.root, read=True)) as db:
            if self.cross.isChecked():
                rec = links.evidence(db, self.current)
                self.plot.setVisible(False)
                self.title.setText(
                    f"C{self.current}   /   CROSS-MARKET   ·   HISTORICAL"
                )
                desc = describe_link(rec)
                if desc != self.detail.toPlainText():
                    self.detail.setPlainText(desc)
                self.check.setEnabled(not self.proc and rec["phase"] == "done")
                return
            rec, panel = records.read_trial(db, self.current)
            self.plot.data = curve(panel, rec)
        self.plot.setVisible(bool(self.plot.data))
        self.plot.update()
        self.title.setText(
            f"#{self.current}   /   {rec['created'][11:19]} UTC   /   "
            + ("REPLAY NAV · 2 BP" if self.plot.data else "NO COMPLETE PATH")
        )
        desc = describe(rec)
        if desc != self.detail.toPlainText():
            self.detail.setPlainText(desc)
        self.check.setEnabled(not self.proc and rec["phase"] == "done")

    def verify(self):
        if self.proc or not self.current:
            return
        proc = self.proc = QProcess(self)
        ident = str(self.current)
        cross = self.cross.isChecked()
        self.check.setEnabled(False)
        self.follow.setChecked(False)
        proc.setProcessChannelMode(QProcess.MergedChannels)

        def finish(*_):
            lines = (
                bytes(proc.readAllStandardOutput())
                .decode(errors="replace")
                .splitlines()
            )
            self.message.setText(
                ("C" if cross else "#")
                + f"{ident}   "
                + (lines[-1] if lines else "Unable to check")
            )
            self.proc = None
            self.check.setEnabled(True)
            proc.deleteLater()

        proc.finished.connect(finish)
        proc.start(
            sys.executable,
            [
                "-I",
                "-m",
                "triptych.autonomy",
                "check-link" if cross else "check",
                ident,
            ],
        )
