"""Native saved-run inspector. Long work runs in separate, offline processes."""

import sys
import json

from PySide6.QtCore import Qt, QProcess, QRectF
from PySide6.QtGui import QColor, QPainter, QFont
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QVBoxLayout,
    QSplitter,
    QWidget,
    QTextEdit,
    QComboBox,
    QHeaderView,
)
from . import adaptive, challenge, lab
from .desktop import label, row, table, populate, button, INK, SECONDARY, DIM


class Gains(QWidget):
    """Common zero line. Missing groups stay blank, even on short histories."""

    def __init__(self):
        super().__init__()
        self.values = []
        self.setFixedHeight(128)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#131313"))
        p.setFont(QFont("Menlo", 10))
        w = self.width() / 8
        mid = 54
        p.setPen(QColor("#555555"))
        p.drawLine(0, mid, self.width(), mid)
        extent = max([abs(v) for v in self.values if v is not None] + [1e-10])
        for i, v in enumerate(self.values):
            center = i * w + w / 2
            if v is not None:
                h = 38 * v / extent
                color = QColor(INK if v >= 0 else SECONDARY)
                p.fillRect(
                    QRectF(center - w * 0.3, min(mid, mid - h), w * 0.6, abs(h)), color
                )
                p.setPen(color)
                p.drawText(QRectF(i * w, 94, w, 15), Qt.AlignCenter, f"{v * 1000:+.1f}")
            p.setPen(QColor(DIM))
            p.drawText(
                QRectF(i * w, 110, w, 14),
                Qt.AlignCenter,
                str(i + 1) if v is not None else "—",
            )
        p.end()


class Calibration(QWidget):
    """Show both frequency and count so sparse predictions remain visible."""

    def __init__(self):
        super().__init__()
        self.bins = []
        self.setFixedHeight(130)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#131313"))
        p.setFont(QFont("Menlo", 10))
        w = (self.width() - 40) / 10
        for percent in (0, 50, 100):
            y = 91 - percent * 0.78
            p.setPen(QColor(DIM))
            p.drawText(
                QRectF(0, y - 7, 34, 14), Qt.AlignRight | Qt.AlignVCenter, f"{percent}%"
            )
            p.setPen(QColor("#333333"))
            p.drawLine(39, int(y), self.width(), int(y))
        p.setPen(QColor(DIM))
        p.drawText(QRectF(0, 96, 34, 14), Qt.AlignRight, "P")
        p.drawText(QRectF(0, 112, 34, 14), Qt.AlignRight, "N")
        for i in range(10):
            p.drawText(
                QRectF(40 + i * w, 96, w, 14), Qt.AlignCenter, f"{i * 10}–{i * 10 + 10}"
            )
        for b in self.bins:
            x = 40 + (b["bin"] + 0.5) * w
            for key, offset, color in [
                ("forecast", -0.24, "#858585"),
                ("observed", 0.02, INK),
            ]:
                height = 78 * b[key]
                p.fillRect(
                    QRectF(x + offset * w, 91 - height, w * 0.22, height), QColor(color)
                )
            p.setPen(QColor("#dedede"))
            p.drawText(QRectF(x - w / 2, 112, w, 14), Qt.AlignCenter, f"{b['n']:,}")
        p.end()

    def mouseMoveEvent(self, event):
        i = int((event.position().x() - 40) * 10 / (self.width() - 40))
        b = next((b for b in self.bins if b["bin"] == i), None)
        self.setToolTip(
            f"{b['n']:,} predictions   ·   mean {b['forecast']:.2%}   ·   observed {b['observed']:.2%}"
            if b
            else ""
        )


def details(j, extra, baseline, panels):
    if not j["n"]:
        return j.get("skip", "No complete forecast outcomes.")
    threshold = j["threshold"]
    lines = [
        f"{j['start']} → {j['end']}",
        f"{j['n']:,} paired / {j['possible']:,} sampled   ·   event {j['frequency']:.1%}",
        "Positive compounded return"
        if j["goal"] == "direction"
        else f"Absolute return above {threshold:.5%}",
        "",
        "MODEL              BRIER      HIT     MEAN P",
    ]
    for k, metrics in j["metrics"].items():
        lines.append(
            f"{k:<18} {metrics['brier']:.5f}   {metrics['accuracy']:5.1%}    {metrics['mean_probability']:5.1%}"
        )
    if "selected" in j:
        lines.extend(
            [
                f"Prefix pick      {j['selected']}",
                f"80% band covered {j['coverage80']:.1%} of returns",
            ]
        )
    if extra:
        lines.extend(["", "ADDED LATER   /   descriptive only"])
        for k, item in extra.items():
            n = sum(v is not None for v in item["groups"])
            pos = sum(v is not None and v > 0 for v in item["groups"])
            lines.append(f"{k:<18} {item['brier']:.5f}   Chronos wins {pos}/{n}")
            if interval := item.get("day_interval"):
                lines.append(
                    f"  Paired day 95% range {interval[0]:+.5f} to {interval[1]:+.5f}"
                )
                if not item["advantage_supported"]:
                    lines.append("  Gain uncertain against this baseline")
    c = j["comparisons"].get(baseline)
    if c:
        lines.extend(["", f"GAIN VS {baseline.upper()}   /   equal group weights"])
        if c["interval"]:
            lo, hi = c["interval"]
            lines.extend(
                [
                    f"{c['mean']:+.5f}    [{lo:+.5f}, {hi:+.5f}]",
                    f"Adjusted p {c['p_adjusted']:.4g}   ·   positive {c['positive']}/8",
                ]
            )
        else:
            lines.append("No interval. Sparse or constant comparison.")
    risk = lab.sensitivity(j, panels)
    if risk and panels > 1:
        lines.extend(
            [
                "",
                "CROSS-RUN SENSITIVITY   /   post hoc",
                f"Weakest required p   {risk['within']:.4g}",
                f"× {panels} saved panels     {risk['across']:.4g}",
                "Does not clear 5% across these panels."
                if risk["across"] > 0.05
                else "Still exploratory. Prior searches uncounted.",
            ]
        )
    if j["status"] == "insufficient":
        lines.append("Need 8 date groups with ≥10 outcomes and both classes overall.")
    if "folds" in j:
        lines.extend(["", "PREFIX            FOLD 1   FOLD 2   FOLD 3"])
        for name, values in sorted(j["folds"].items(), key=lambda pair: sum(pair[1])):
            lines.append(f"{name:<17} " + "  ".join(f"{v:.5f}" for v in values))
        if j.get("drivers"):
            lines.extend(["", "LARGEST STANDARDIZED WEIGHTS"])
            lines.extend(
                f"{term['feature']:<30} {term['weight']:+.5f}" for term in j["drivers"]
            )
    return "\n".join(lines)


class LabWindow(QDialog):
    def __init__(self, parent, folder):
        super().__init__(parent)
        self.folder = folder
        self.proc = None
        self.setWindowTitle("Forecast Lab   /   " + folder.name)
        self.resize(1190, 710)
        self.setMinimumSize(970, 560)
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItems(["Prefix models", "Chronos-3 Base"])
        self.mode.currentIndexChanged.connect(self.load)
        self.test = button("Test Chronos-3", self.launch, True)
        self.forward = button("Forward tests", self.open_forward)
        meta = json.loads((folder / "manifest.json").read_bytes())
        market = meta["source"].get("market", {})
        self.forward.setVisible(
            meta["kind"] == "historical"
            and market.get("asset") == "crypto"
            and market.get("interval") in ("1m", "5m", "15m")
        )
        self.live = None
        self.verify = button("Reproduce", lambda: self.start(True))
        layout.addLayout(
            row(
                self.mode,
                None,
                button("Audit library", self.audit),
                self.forward,
                self.verify,
                self.test,
            )
        )
        self.caption = label("")
        layout.addWidget(self.caption)
        split = QSplitter()
        layout.addWidget(split, 1)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)
        self.summary = label("", "section")
        left_layout.addWidget(self.summary)
        self.grid = table(
            ["TARGET", "EVENT", "+ BARS", "MODEL", "BRIER", "RESULT", "N"]
        )
        self.grid.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents
        )
        self.grid.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.grid.currentCellChanged.connect(self.inspect)
        left_layout.addWidget(self.grid)
        self.cal = Calibration()
        self.cal.setMouseTracking(True)
        a = label("■  FORECAST")
        a.setStyleSheet("color:" + SECONDARY)
        b = label("■  OBSERVED")
        b.setStyleSheet("color:" + INK)
        self.majority = label("")
        left_layout.addLayout(row(a, b, None, self.majority))
        left_layout.addWidget(self.cal)
        note = label(
            "BRIER   Mean squared probability error. Lower is better.\nHIT     Fraction correct at a 50% cutoff.\nRATE    Event frequency in training. History includes clock and calendar.\n\nHistorical replay only. No evidence of profit, causation or novelty."
        )
        note.setWordWrap(True)
        left_layout.addWidget(note)
        split.addWidget(left)
        right = QWidget()
        r = QVBoxLayout(right)
        r.setContentsMargins(8, 0, 0, 0)
        self.heading = label("", "heading")
        self.against = QComboBox()
        self.against.currentIndexChanged.connect(self.detail)
        r.addLayout(row(self.heading, None, label("VS"), self.against))
        self.plot = Gains()
        r.addWidget(self.plot)
        r.addWidget(
            label("GAIN × 1,000   ·   earlier → later   ·   above zero is better")
        )
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        r.addWidget(self.text)
        split.addWidget(right)
        split.setSizes([680, 480])
        split.setChildrenCollapsible(False)
        self.log = label("")
        self.log.setWordWrap(True)
        layout.addWidget(self.log)
        self.rows = []
        self.mode.setCurrentIndex(int(challenge.paths(folder).is_dir()))
        if not self.mode.currentIndex():
            self.load()
        if not self.rows and not lab.paths(folder).exists():
            self.start(False)

    def audit(self):
        kind = json.loads((self.folder / "manifest.json").read_bytes())["kind"]
        cohort = list(lab.cohort(self.folder.parent, kind))
        d = QDialog(self)
        d.setWindowTitle("Forecast audit   /   " + kind)
        d.resize(1160, 670)
        layout = QVBoxLayout(d)
        search = QLineEdit()
        search.setPlaceholderText("Filter by symbol, model, event, interval or result")
        counter = label("")
        layout.addLayout(row(counter, None, label(kind.upper())))
        layout.addWidget(search)
        grid = table(
            [
                "BAR",
                "RUN",
                "TARGET",
                "EVENT",
                "+ BARS",
                "MODEL",
                "N",
                "WITHIN RUN",
                "MAX p",
                "p × RUNS",
            ]
        )
        layout.addWidget(grid)
        note = label(
            "Double-click a test to inspect it. For gains only, MAX p is the weakest required adjusted comparison. The last column multiplies it by the saved panel count. This post hoc sensitivity misses deleted runs and earlier research."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        rows = []
        links = []
        for folder, m in cohort:
            for index, module in enumerate((lab, challenge)):
                try:
                    rec = module.read(folder) if m else None
                    if not rec:
                        if index:
                            continue
                        raise ValueError("Invalid record")
                    for i, j in enumerate(rec["jobs"]):
                        risk = lab.sensitivity(j, len(cohort))
                        rows.append(
                            [
                                m["source"].get("market", {}).get("interval", "1d"),
                                folder.name,
                                j["target"],
                                j["goal"],
                                j["horizon"],
                                j.get("choice", "—"),
                                j["n"],
                                j["status"],
                                f"{risk['within']:.4g}" if risk else "—",
                                f"{risk['across']:.4g}" if risk else "—",
                            ]
                        )
                        links.append((folder.name, index, i))
                except (OSError, ValueError, KeyError, TypeError):
                    rows.append(
                        [
                            "—",
                            folder.name,
                            "—",
                            "—",
                            "—",
                            module.VERSION,
                            "—",
                            "invalid",
                            "—",
                            "—",
                        ]
                    )
                    links.append(None)
        populate(grid, rows)

        def filter_rows(text):
            visible = 0
            for i, values in enumerate(rows):
                match = all(
                    w in " ".join(map(str, values)).casefold()
                    for w in text.casefold().split()
                )
                grid.setRowHidden(i, not match)
                visible += int(match)
            counter.setText(
                f"   {len(cohort)} panels    /    {visible} of {len(rows)} tests"
            )

        def inspect(i, _):
            if not links[i]:
                return
            key, mode, idx = links[i]
            d.accept()
            win = self.parent()
            win.select(None, key)
            win.open_lab()
            other = win.lab_windows[key]
            if not other.proc:
                other.mode.setCurrentIndex(mode)
                other.load()
                other.grid.setCurrentCell(idx, 0)

        filter_rows("")
        search.textChanged.connect(filter_rows)
        grid.cellDoubleClicked.connect(inspect)
        d.exec()

    def open_forward(self):
        from .forward_view import ForwardWindow

        if not self.live:
            self.live = ForwardWindow(self, self.folder)
        elif not self.live.proc:
            self.live.reload()
        self.live.show()
        self.live.raise_()
        self.live.activateWindow()

    def launch(self):
        if not lab.paths(self.folder).exists():
            self.mode.setCurrentIndex(0)
        else:
            self.mode.setCurrentIndex(1)
        if not self.rows:
            self.start(False)

    def start(self, check):
        if self.proc:
            return
        proc = self.proc = QProcess(self)
        self.test.setEnabled(False)
        self.mode.setEnabled(False)
        self.verify.setEnabled(False)
        self.log.setText(
            "Checking saved evidence…" if check else "Preparing forecast windows…"
        )
        proc.setProcessChannelMode(QProcess.MergedChannels)

        def output():
            lines = (
                bytes(proc.readAllStandardOutput())
                .decode(errors="replace")
                .strip()
                .splitlines()
            )
            if lines:
                self.log.setText(lines[-1][:360])

        def finish(code, *_):
            output()
            message = self.log.text()
            self.proc = None
            self.mode.setEnabled(True)
            proc.deleteLater()
            self.load()
            if code or check:
                self.log.setText(("Failed · " if code else "") + message)

        proc.readyReadStandardOutput.connect(output)
        proc.finished.connect(finish)
        proc.errorOccurred.connect(
            lambda err: finish(1) if err == QProcess.FailedToStart else None
        )
        module = "triptych.challenge" if self.mode.currentIndex() else "triptych.lab"
        proc.start(
            sys.executable,
            ["-I", "-u", "-m", module, str(self.folder)]
            + (["--check"] if check else []),
        )

    def load(self, *_):
        deep = bool(self.mode.currentIndex())
        self.grid.blockSignals(True)
        self.grid.setRowCount(0)
        self.grid.blockSignals(False)
        self.rows = []
        self.text.clear()
        self.majority.clear()
        self.cal.bins = []
        self.cal.update()
        self.plot.values = []
        self.plot.update()
        self.against.clear()
        self.heading.setText("Forecast detail")
        self.caption.setText(self.folder.name)
        self.verify.setEnabled(False)
        self.test.setVisible(True)
        self.test.setEnabled(True)
        self.test.setText(
            "Test Chronos-3" if lab.paths(self.folder).exists() else "Train models"
        )
        self.summary.setText("NO SAVED COMPARISON")
        self.log.setText("")
        try:
            rec = (challenge if deep else lab).read(self.folder)
            if not rec:
                self.text.setPlainText(
                    "Test Chronos-3 Base on this saved run.\n\nThe offline model reads 128 bars at a time and predicts the next return. All models are compared on the same set of up to 1,024 origins.\n\nThis optional test uses local compute and can take several minutes."
                    if deep
                    else "Train and freeze on the first half, then score the second half."
                )
                return
            self.panels = sum(1 for _ in lab.cohort(self.folder.parent, rec["kind"]))
            self.stats = adaptive.diagnostics(self.folder, rec)
            self.extra = [s.get("post_hoc_controls", {}) for s in self.stats]
            self.rows = rec["jobs"]
        except (ValueError, OSError, KeyError) as exc:
            self.log.setText(f"Cannot read comparison · {exc}")
            self.test.setEnabled(False)
            return
        self.verify.setEnabled(True)
        self.test.setEnabled(not deep)
        self.test.setVisible(not deep)
        self.test.setText(
            "Chronos saved"
            if deep
            else "View Chronos-3"
            if challenge.paths(self.folder).exists()
            else "Test Chronos-3"
        )
        self.caption.setText(
            f"{rec['kind'].upper()}    /    {self.folder.name}    /    {rec['family']} paired tests    /    95% family intervals within this run"
        )
        self.summary.setText(
            (
                f"{rec['runtime']['device'].upper()}    {rec['context']} BARS IN    /    1 OUT    /    {rec['origins']:,} SAMPLED ORIGINS"
                if deep
                else f"{rec['attempted']:,} PREFIX COMPARISONS    /    3 FOLDS    /    FROZEN THROUGH {rec['train_end']}"
            )
        )
        self.log.setText(
            "Intervals assume stable, weakly dependent groups. Overlapping panels and repeated runs are outside the adjustment."
        )
        rows = []
        for j in self.rows:
            loss = j.get("metrics", {}).get(j.get("choice"), {}).get("brier")
            rows.append(
                [
                    j["target"],
                    "up" if j["goal"] == "direction" else "size",
                    j["horizon"],
                    j.get("choice", "—"),
                    f"{loss:.5f}" if loss is not None else "—",
                    j["status"],
                    f"{j['n']:,}",
                ]
            )
        populate(self.grid, rows)
        for i, j in enumerate(self.rows):
            self.grid.item(i, 5).setForeground(
                QColor(
                    INK
                    if j["status"]
                    in ("history gain", "incremental gain", "challenger gain")
                    else SECONDARY
                    if j["status"] == "uncertain"
                    else DIM
                )
            )
        self.grid.setCurrentCell(0, 0)

    def inspect(self, index, *_):
        if not 0 <= index < len(self.rows):
            return
        j = self.rows[index]
        self.heading.setText(f"{j['target']}   /   {j['goal']}   +{j['horizon']}")
        self.cal.bins = self.stats[index].get("calibration", [])
        self.cal.update()
        if j["n"]:
            freq = j["frequency"]
            hit = j["metrics"][j["choice"]]["accuracy"]
            self.majority.setText(
                f"Hit {hit:.1%}   /   majority in hindsight {max(freq, 1 - freq):.1%}"
            )
        else:
            self.majority.clear()
        options = list(j.get("comparisons", {})) + list(self.extra[index])
        self.against.blockSignals(True)
        self.against.clear()
        self.against.addItems(options)
        self.against.setCurrentText(
            "history" if j.get("choice") not in ("rate", "history") else "rate"
        )
        self.against.blockSignals(False)
        self.detail()

    def detail(self, *_):
        index = self.grid.currentRow()
        if not 0 <= index < len(self.rows):
            return
        j = self.rows[index]
        base = self.against.currentText()
        extra = self.extra[index]
        self.plot.values = (
            (j.get("comparisons", {}) | extra).get(base, {}).get("groups", [])
        )
        self.plot.update()
        self.text.setPlainText(details(j, extra, base, self.panels))
