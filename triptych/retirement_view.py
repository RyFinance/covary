"""Native long-horizon evidence inspector. All monetary examples scale from $100,000."""

from pathlib import Path
import zlib

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QDialog, QVBoxLayout, QTabWidget, QTextEdit
import sys
from verification import reconciliation
from . import pension
from .desktop import button, combo, label, populate, row, table


def assumptions(meta, evidence):
    return "\n".join(
        [
            "RECORD   /   " + meta["checksum"],
            "Published locally " + meta["created"],
            "",
            "External evidence   ·   " + evidence["state"],
            f"Broker   {evidence['execution']}",
            f"Custody   {evidence['custody']}",
            f"Risk review   {evidence['risk']}",
            "No authorization to trade or manage an account.",
            "",
            "ASSUMPTIONS   /   US dollars",
            "Beginning-of-year withdrawals rise with December CPI-U. Trading costs are 5 basis points each way.",
            "The ending balance is spendable after modeled liquidation costs and taxes, in start-year dollars.",
            "Tax and fee columns are cumulative nominal amounts before terminal liquidation.",
            "Deferred assumes 20% tax on withdrawals. Taxable assumes 15% gains and equity distributions, 20% interest.",
            "Income proxies are 2% for stocks and 3% for bonds. No loss offsets. Tax-aware sells overweight, low-tax holdings first.",
            "Allocation order is stocks, bonds, bills. Glide moves from 70% to 40% stocks over the selected horizon.",
            "",
            "LIMITS",
            "Rolling histories overlap. Counts do not estimate personal odds of success. US assets, annual observations, fixed tax assumptions.",
            "ETF performance uses a separate daily history with modeled costs. Actual fills, fund suitability and independent review require external evidence.",
        ]
    )


class Retirement(QDialog):
    def __init__(self, parent, root):
        super().__init__(parent)
        self.root = root
        self.base = root / ".retirement"
        self.setWindowTitle("Retirement research")
        self.resize(1110, 715)
        layout = QVBoxLayout(self)
        self.header = label("", "section")
        self.verify = button("Reproduce", self.check)
        layout.addLayout(
            row(self.header, None, button("Reload", self.load), self.verify)
        )
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        from PySide6.QtWidgets import QWidget

        panel = QWidget()
        self.tabs.addTab(panel, "Withdrawals")
        controls = QVBoxLayout(panel)
        self.horizon = combo([(f"{y} years", y) for y in (30, 40)])
        self.spend = combo([(f"{x}% spending", x / 100) for x in [4, 3, 5]])
        self.fee = combo([("0.10% fees", 0.001), ("1.00% fees", 0.01)])
        self.band = combo([("Annual reset", 0.0), ("5 point band", 0.05)])
        controls.addLayout(
            row(
                self.horizon,
                self.spend,
                self.fee,
                self.band,
                None,
                label("Real USD   ·   $100,000 start"),
            )
        )
        self.grid = table(
            ["MIX", "ACCOUNT", "COMPLETED", "FIRST MISS", "MEDIAN END", "LOWEST END"]
        )
        self.paths = table(
            ["START", "END", "SPENDING", "REAL END", "BALANCE DD", "TAX", "COSTS"]
        )
        controls.addWidget(self.grid, 3)
        self.caption = label("", "section")
        controls.addWidget(self.caption)
        controls.addWidget(self.paths, 2)
        self.etfs = table(
            [
                "C131",
                "RETURN BASIS",
                "FROM",
                "TO",
                "RULE / YR",
                "EQUAL",
                "HOLD",
                "DRAWDOWN",
                "PHASE WINS",
            ]
        )
        replay = QWidget()
        comparisons = QVBoxLayout(replay)
        comparisons.addWidget(self.etfs, 3)
        self.detail = label("", "section")
        self.detail.setWordWrap(True)
        comparisons.addWidget(self.detail)
        self.costs = table(
            [
                "EXECUTION",
                "RULE / YR",
                "EQUAL",
                "HOLD",
                "RULE COSTS",
                "EQUAL COSTS",
                "HOLD COSTS",
            ]
        )
        comparisons.addWidget(self.costs, 2)
        self.etfs.currentCellChanged.connect(self.show_costs)
        self.tabs.addTab(replay, "Country ETF replay")
        self.review = QTextEdit()
        self.review.setReadOnly(True)
        self.tabs.addTab(self.review, "Data and oversight")
        self.note = label("")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.data = None
        self.proc = None
        for c in (self.horizon, self.spend, self.fee, self.band):
            c.currentIndexChanged.connect(self.refresh)
        self.grid.currentCellChanged.connect(self.inspect)
        self.tabs.currentChanged.connect(self.context_note)
        self.load()

    def context_note(self, *_):
        self.note.setText(
            [
                "Completed means every planned withdrawal was funded. Select a row to inspect each start year. Overlapping windows are historical scenarios.",
                "Select a period to compare modeled execution costs on $100,000. Phase wins count offsets beating both passive controls. These histories overlap.",
                "Read-only research. A signed statement cannot establish institutional independence.",
            ][self.tabs.currentIndex()]
        )

    def load(self):
        try:
            meta, self.data = pension.read(self.base)
        except (ValueError, OSError, KeyError, zlib.error):
            self.data = None
            self.tabs.setEnabled(False)
            self.header.setText(
                "No readable history · check the next scheduled refresh"
            )
            self.verify.setEnabled(False)
            return
        self.checksum = meta["checksum"]
        self.tabs.setEnabled(True)
        self.verify.setEnabled(not self.proc)
        annual = self.data["annual"]
        etfs = self.data["etfs"]
        self.header.setText(
            f"{annual['first']}–{annual['last']}   ·   {len(self.data['scenarios'])} scenarios   ·   {etfs['payouts']} reconciled distributions through {etfs['end']}"
        )
        external = reconciliation.inspect(
            self.base / "external",
            Path.home() / ".config/triptych/review-keys.json",
            meta["checksum"],
        )
        review = assumptions(meta, external)
        review += "\n\nSOURCES   /   NYU total returns, BLS CPI-U via FRED, Yahoo prices, Massive payouts, iShares exceptions"
        for issue in annual["excluded"]:
            review += f"\nExcluded {issue['year']} · {issue['reason']}"
        for d in etfs["exceptions"]:
            review += f"\n{d['day']} {d['symbol']}   Massive {d['massive']:.6f}   Chart {d['chart']:.6f}   Issuer {d['issuer']:.6f}"
        state = pension.overview(self.base).get("refresh", {})
        review += "\nLast refresh state   " + state.get("status", "unknown")
        self.review.setPlainText(review)
        values = []
        for r in self.data["comparisons"]:
            c = r["cases"]["modeled"]
            t = r["timing"]
            returns = (
                [f"{c[k]['annual']:+.2%}" for k in ("strategy", "equal", "hold")]
                if "strategy" in c
                else ["—"] * 3
            )
            values.append(
                (
                    r["period"],
                    "Distributions reinvested"
                    if r["kind"] == "total"
                    else "Price only",
                    r["start"],
                    r["end"],
                    *returns,
                    f"{c['strategy']['drawdown']:.2%}" if "strategy" in c else "—",
                    f"{t['wins']}/{t['valid']}",
                )
            )
        self.etfs.blockSignals(True)
        populate(self.etfs, values)
        for i, r in enumerate(self.data["comparisons"]):
            t = r["timing"]
            text = "\n".join(
                r["reasons"]
                + [
                    f"Unavailable phases {len(t['errors'])}",
                    "Grouped p (unadjusted) " + str(round(r["test"]["p"], 4)),
                ]
            )
            for col in range(self.etfs.columnCount()):
                self.etfs.item(i, col).setToolTip(text)
        self.etfs.selectRow(len(values) - 1)
        self.etfs.blockSignals(False)
        self.show_costs(len(values) - 1)
        self.refresh()
        self.context_note()

    def show_costs(self, i, *_):
        if not self.data or not 0 <= i < len(self.data["comparisons"]):
            return
        r = self.data["comparisons"][i]
        t = r["timing"]
        gap = (
            f"{t['median'] * 10000:+.1f} bp"
            if t["median"] is not None
            else "unavailable"
        )
        self.detail.setText(
            f"{r['period']}   ·   {r['kind']}   ·   median phase advantage {gap} / yr   ·   raw p {r['test']['p']:.4f}   ·   "
            + (", ".join(r["reasons"]) or "Historical replay only")
        )
        rows = []
        for key, name in (
            ("modeled", "Modeled"),
            ("5bp", "5 bp"),
            ("20bp", "20 bp"),
            ("delayed", "Extra session"),
        ):
            c = r["cases"][key]
            if "error" in c:
                rows.append((name, "unavailable", *["—"] * 5))
                continue
            fields = [c[k] for k in ("strategy", "equal", "hold")]
            rows.append(
                (
                    name,
                    *(f"{x['annual']:+.3%}" for x in fields),
                    *(f"${x['fees']:,.0f}" for x in fields),
                )
            )
        populate(self.costs, rows)

    def refresh(self, *_):
        if not self.data:
            return
        settings = [
            c.currentData() for c in (self.horizon, self.spend, self.fee, self.band)
        ]
        self.rows = [
            r
            for r in self.data["scenarios"]
            if [r[k] for k in ("years", "spending", "expense", "band")] == settings
        ]
        index = (
            max(0, self.grid.currentRow())
            if hasattr(self, "loaded")
            else next(
                i
                for i, r in enumerate(self.rows)
                if r["policy"] == "60/40" and r["account"] == "sheltered"
            )
        )
        self.loaded = True
        self.grid.blockSignals(True)
        populate(
            self.grid,
            [
                (
                    r["policy"],
                    r["account"],
                    f"{r['completed']}/{r['windows']}",
                    f"year {r['earliest_shortfall']}"
                    if r["earliest_shortfall"]
                    else "—",
                    money(r["median"]),
                    money(r["worst"]),
                )
                for r in self.rows
            ],
        )
        index = min(index, len(self.rows) - 1)
        self.grid.selectRow(index)
        self.grid.blockSignals(False)
        self.inspect(index)

    def inspect(self, i, *_):
        if not 0 <= i < len(self.rows):
            return
        r = self.rows[i]
        self.caption.setText(
            f"{r['policy']}   ·   {r['account']}   ·   each historical start, earliest shortfall first"
        )
        order = sorted(
            range(r["windows"]), key=lambda j: r["first_shortfall"][j] or 999
        )
        populate(
            self.paths,
            [
                (
                    r["starts"][j],
                    r["starts"][j] + r["years"] - 1,
                    f"missed year {r['first_shortfall'][j]}"
                    if r["first_shortfall"][j]
                    else "funded",
                    money(r["real_terminal"][j]),
                    f"{r['balance_drawdown'][j]:.1%}",
                    money(r["through_final_year_tax"][j]),
                    money(r["through_final_year_cost"][j]),
                )
                for j in order
            ],
        )

    def check(self):
        self.verify.setEnabled(False)
        self.note.setText(
            "Checking all frozen inputs and repeating the retirement simulations…"
        )
        self.checking = self.checksum
        self.proc = QProcess(self)
        self.proc.finished.connect(self.finish)
        self.proc.start(
            sys.executable,
            ["-I", "-B", "-m", "triptych.pension", "verify", "--root", str(self.root)],
        )

    def finish(self, code, *_):
        self.note.setText(
            "Exact match for historical simulations and input hashes."
            if code == 0
            and self.checksum
            == self.checking
            == pension.overview(self.base).get("checksum")
            else "Verification failed. Original evidence preserved."
        )
        self.verify.setEnabled(True)
        self.proc.deleteLater()
        self.proc = None


def money(n):
    return f"${n * 100000:,.0f}"
