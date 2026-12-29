"""Local Qt research workstation. Workers and evidence survive closing the window."""

import sys
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QProcess
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QAction,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QButtonGroup,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import instances as jobs, markets
from .report import intraday_study, agreement, STATUS
from .web import directory, history, workspace

INK = "#eeeeee"
SECONDARY = "#aaaaaa"
DIM = "#a2a2a2"
ERROR = "#ee9e94"
STYLE = """
QWidget {background:#101010;color:#e2e2e2;font:13px "Helvetica Neue";}
QLabel#heading {font:bold 16px "Helvetica Neue";}
QLabel#sub {font:11px Menlo;color:#b1b1b1;}
QLabel#section {font:12px Menlo;color:#dddddd;padding:5px 0;}
QPushButton,QComboBox,QSpinBox,QLineEdit {
  border:1px solid #393939;background:#1c1c1c;border-radius:4px;min-height:27px;padding:0 10px;
}
QLineEdit,QSpinBox {background:#141414;selection-background-color:#565656;}
QPushButton:hover,QComboBox:hover {background:#292929;border-color:#565656;}
QPushButton:checked {color:#fff;background:#373737;border-color:#696969;}
QPushButton:pressed {background:#444;}
QPushButton:disabled {color:#777;border-color:#292929;background:#171717;}
QPushButton#primary:enabled {background:#ebebeb;color:#111;border-color:#ebebeb;font-weight:bold;}
QPushButton#primary:hover:enabled {background:#fff;}
QLineEdit:focus,QPushButton:focus,QComboBox:focus,QSpinBox:focus {border-color:#aeaeae;}
QListWidget,QTableWidget,QTextEdit {
  border:0;background:#131313;outline:0;alternate-background-color:#181818;
  selection-background-color:#363636;selection-color:#fff;font:12px Menlo;
}
QListWidget::item {border-bottom:1px solid #272727;padding:8px;}
QListWidget::item:hover,QTableWidget::item:hover {background:#252525;}
QListWidget::item:selected,QTableWidget::item:selected {background:#383838;color:#fff;}
QListWidget::item:selected {border-left:2px solid #ddd;}
QHeaderView::section {border:0;border-bottom:1px solid #373737;padding:5px 7px;background:#1d1d1d;color:#b7b7b7;font:11px Menlo;}
QTableWidget::item {padding:0 4px;}
QTabWidget::pane {border:0;}
QTabBar::tab {padding:8px 11px;border-bottom:2px solid #292929;color:#aaa;}
QTabBar::tab:hover {color:#eee;}
QTabBar::tab:selected {border-color:#eee;color:#fff;}
QSplitter::handle {background:#292929;width:1px;height:1px;}
QProgressBar {border:0;background:#252525;max-height:2px;}
QProgressBar::chunk {background:#d2d2d2;}
QScrollBar:vertical {width:8px;background:#131313;}
QScrollBar:horizontal {height:8px;background:#131313;}
QScrollBar::handle {background:#474747;min-height:24px;min-width:24px;border-radius:3px;}
QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0;}
QTextEdit {padding:9px; color:#d4d4d4;}
QToolTip {color:#eee;background:#222;border:1px solid #444;padding:4px;}
"""


def label(text, kind="sub"):
    q = QLabel(text)
    q.setTextFormat(Qt.PlainText)
    q.setObjectName(kind)
    return q


def button(text, method, primary=False):
    q = QPushButton(text)
    q.clicked.connect(method)
    q.setAutoDefault(False)
    if primary:
        q.setDefault(True)
    if primary:
        q.setObjectName("primary")
    return q


def combo(items):
    q = QComboBox()
    for title, value in items:
        q.addItem(title, value)
    return q


def row(*widgets):
    layout = QHBoxLayout()
    for w in widgets:
        if w is None:
            layout.addStretch()
        else:
            layout.addWidget(w)
    return layout


class Setup(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("New instance")
        self.setMinimumWidth(510)
        layout = QFormLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        self.source = combo(
            [
                (v["name"] + ("" if v["configured"] else "  ·  missing key"), k)
                for k, v in markets.catalog()["providers"].items()
            ]
        )
        self.preset = combo(
            [("US index ETFs", "index")]
            + [(v[0], k) for k, v in markets.PRESETS.items()]
        )
        self.asset = combo(
            [("US stocks / ETFs", "stocks"), ("FX", "fx"), ("Crypto", "crypto")]
        )
        self.symbols = QLineEdit()
        self.intervals = QButtonGroup(self)
        bar_row = QHBoxLayout()
        for iv in ("1m", "5m", "15m", "1d", "sweep"):
            b = QPushButton(iv if iv != "sweep" else "Sweep all 3")
            b.setAutoDefault(False)
            b.setProperty("interval", iv)
            b.setCheckable(True)
            self.intervals.addButton(b)
            bar_row.addWidget(b)
            b.setChecked(iv == "1m")
        self.preset.addItem("Custom", "custom")
        self.symbols.textEdited.connect(
            lambda _: self.preset.setCurrentIndex(self.preset.findData("custom"))
        )
        self.days = QSpinBox()
        self.days.setSuffix(" calendar days")
        self.cadence = combo(
            [
                ("Once", 0),
                ("Every 15 minutes", 15),
                ("Hourly", 60),
                ("Every six hours", 360),
                ("Daily", 1440),
            ]
        )
        self.hint = label("")
        self.hint.setWordWrap(True)
        for k, v in [
            ("Provider", self.source),
            ("Preset", self.preset),
            ("Market", self.asset),
            ("Symbols", self.symbols),
            ("Bars", bar_row),
            ("Lookback", self.days),
            ("Refresh", self.cadence),
        ]:
            layout.addRow(k, v)
        layout.addRow(self.hint)
        layout.addRow(
            row(
                None,
                button("Cancel", self.reject),
                button("Start search", self.submit, True),
            )
        )
        self.preset.currentIndexChanged.connect(self.choose)
        self.intervals.buttonClicked.connect(self.adjust)
        self.asset.currentIndexChanged.connect(self.adjust)
        self.choose()

    def choose(self):
        if self.preset.currentData() == "custom":
            return
        _, asset, symbols = markets.PRESETS.get(
            self.preset.currentData(), ("", "stocks", "SPY QQQ DIA IWM")
        )
        self.asset.setCurrentIndex(self.asset.findData(asset))
        self.symbols.setText(symbols)
        self.adjust()

    def adjust(self):
        iv = self.intervals.checkedButton().property("interval")
        self.days.setEnabled(iv != "sweep")
        self.days.setSpecialValueText("Automatic by interval" if iv == "sweep" else "")
        self.days.setRange(
            642 if iv == "1d" else 1,
            10000 if iv == "1d" else 30 * markets.INTERVALS.get(iv, 1),
        )
        self.days.setValue(
            1 if iv == "sweep" else 1800 if iv == "1d" else self.default_days(iv)
        )
        self.hint.setText(
            (
                "Three separate workers · "
                + "/".join(str(self.default_days(iv)) for iv in markets.INTERVALS)
                + " calendar days. "
                if iv == "sweep"
                else "Use 3–15 symbols and at least 640 usable returns. "
            )
            + "Recurring searches continue after closing the window. Each check uses provider quota."
        )

    def default_days(self, iv):
        return (
            12 if self.asset.currentData() == "stocks" else 4
        ) * markets.INTERVALS.get(iv, 1)

    def submit(self):
        self.jobs = []
        provider = self.source.currentData()
        iv = self.intervals.checkedButton().property("interval")
        try:
            if not markets.credential(provider):
                raise ValueError(f"Set {markets.KEYS[provider]} in the local key file.")
            for interval in markets.INTERVALS if iv == "sweep" else [iv]:
                days = (
                    self.default_days(interval) if iv == "sweep" else self.days.value()
                )
                self.jobs.append(
                    markets.spec(
                        dict(
                            provider=provider,
                            asset=self.asset.currentData(),
                            symbols=self.symbols.text(),
                            interval=interval,
                            days=days,
                            start=(
                                markets.now().date() - timedelta(days=days)
                            ).isoformat(),
                        )
                    )
                )
            self.accept()
        except ValueError as exc:
            self.hint.setText(str(exc))


class Trace(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self.data = None
        self.cursor = None
        self.index = 0
        self.span = 0

    def mouseMoveEvent(self, e):
        self.cursor = e.position().x()
        self.update()

    def leaveEvent(self, e):
        self.cursor = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#131313"))
        font = QFont("Menlo")
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(DIM))
        if not self.data:
            p.drawText(
                self.rect(), Qt.AlignCenter, "Waiting for a complete research record"
            )
            p.end()
            return
        data = self.data
        is_price = data["manifest"]["units"] == "prices"
        iv = data["manifest"]["source"].get("market", {}).get("interval")
        dates = data["dates"][-self.span :]
        vals = [r[self.index] for r in data["points"][-self.span :]]
        good = [v for v in vals if v is not None]
        if not good:
            p.drawText(self.rect(), Qt.AlignCenter, "No observations in this range")
            p.end()
            return
        left, right, top, bottom = 12, self.width() - 95, 32, self.height() - 26
        low, high = min(good), max(good)

        def x(i):
            return left + (right - left) * i / max(1, len(vals) - 1)

        def y(v):
            return bottom - (bottom - top) * (v - low) / (high - low or 1)

        for n in range(5):
            val = low + n * (high - low) / 4
            p.setPen(QColor("#303030"))
            p.drawLine(left, int(y(val)), right, int(y(val)))
            p.setPen(QColor(DIM))
            p.drawText(right + 8, int(y(val)) + 4, f"{val:.6g}")
        at = (
            len(vals) - 1
            if self.cursor is None
            else max(
                0,
                min(
                    len(vals) - 1,
                    round((self.cursor - left) * (len(vals) - 1) / (right - left)),
                ),
            )
        )
        value = vals[at] if vals[at] is not None else "gap"
        if data.get("value_label") == "NAV" and vals[at] is not None:
            value = f"{vals[at]:.3f}"
        p.drawText(
            12,
            18,
            f"{dates[at]}   {data.get('value_label', 'Close' if is_price else 'Return')}  {value}",
        )
        p.drawText(12, self.height() - 7, dates[0])
        p.drawText(
            right - p.fontMetrics().horizontalAdvance(dates[-1]),
            self.height() - 7,
            dates[-1],
        )
        split = data["manifest"]["panel"]["split"] - len(data["dates"]) + len(vals)
        if split > 0:
            p.setPen(QPen(QColor(SECONDARY), 1, Qt.DashLine))
            p.drawLine(int(x(split)), top, int(x(split)), bottom)
            p.drawText(int(x(split)) + 6, top + 12, "REPLAY")
        path = QPainterPath()
        pen = False
        for i, v in enumerate(vals):
            if v is None:
                pen = False
                continue
            if pen and iv and dates[i][:10] != dates[i - 1][:10]:
                pen = datetime.fromisoformat(dates[i]) - datetime.fromisoformat(
                    dates[i - 1]
                ) == timedelta(minutes=markets.INTERVALS[iv])
            (path.lineTo if pen else path.moveTo)(x(i), y(v))
            pen = True
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(INK), 1.1))
        p.drawPath(path)
        if self.cursor is not None:
            p.setPen(QPen(QColor(DIM), 1, Qt.DotLine))
            p.drawLine(int(x(at)), top, int(x(at)), bottom)
        p.end()


def table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(24)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    return t


def populate(t, rows):
    t.setRowCount(len(rows))
    for r, values in enumerate(rows):
        for c, v in enumerate(values):
            item = QTableWidgetItem(str(v))
            item.setToolTip(str(v))
            if c == 0:
                item.setForeground(QColor(DIM))
            if c >= 2 and isinstance(v, int):
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(r, c, item)


def entries(widget, items):
    widget.blockSignals(True)
    for i, (key, title, color) in enumerate(items):
        if i >= widget.count():
            widget.addItem(QListWidgetItem())
        item = widget.item(i)
        if item.text() != title or item.data(Qt.UserRole) != key:
            item.setData(Qt.UserRole, key)
            item.setText(title)
            item.setForeground(QColor(color))
            item.setToolTip(title + "\n" + key)
    while widget.count() > len(items):
        widget.takeItem(widget.count() - 1)
    widget.blockSignals(False)


class Workstation(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Research workspace")
        self.resize(1320, 820)
        self.db = jobs.database()
        self.worker = self.run_id = self.last_seq = None
        self.workers = {}
        self.library = []
        self.checker = None
        self.mtime = None
        self.frame = QWidget()
        self.setCentralWidget(self.frame)
        outer = QVBoxLayout(self.frame)
        outer.setContentsMargins(14, 10, 14, 10)
        self.status = label("")
        self.lab_button = button("Forecast Lab", self.open_lab)
        self.lab_windows = {}
        outer.addLayout(
            row(
                self.status,
                None,
                button("Discovery", self.open_discovery),
                self.lab_button,
                button("+  New instance", self.setup, True),
            )
        )
        split = QSplitter()
        outer.addWidget(split)

        def pane(width):
            w = QWidget()
            w.setMinimumWidth(width)
            split.addWidget(w)
            layout = QVBoxLayout(w)
            layout.setContentsMargins(7, 9, 7, 2)
            return layout

        left = pane(225)
        self.active = QListWidget()
        self.saved = QListWidget()
        for q in (self.active, self.saved):
            q.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left.addWidget(label("INSTANCES", "section"))
        left.addWidget(self.active, 4)
        left.addWidget(label("SAVED RUNS   /   UTC", "section"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter symbol, source, interval…")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.filter_library)
        left.addWidget(self.filter)
        left.addWidget(self.saved, 5)
        self.active.itemClicked.connect(lambda i: self.select(i.data(Qt.UserRole)))
        self.saved.itemClicked.connect(lambda i: self.select(None, i.data(Qt.UserRole)))
        self.active.itemActivated.connect(self.active.itemClicked)
        self.saved.itemActivated.connect(self.saved.itemClicked)
        mid = pane(520)
        self.title = label("Research", "heading")
        self.pause = button("Pause", self.toggle)
        self.stop = button("Stop", lambda: self.command("stop"))
        self.clone = button("Duplicate", self.duplicate)
        mid.addLayout(row(self.title, None, self.clone, self.pause, self.stop))
        self.info = label("")
        self.info.setWordWrap(True)
        mid.addWidget(self.info)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        mid.addWidget(self.progress)
        self.instrument = QComboBox()
        self.range = combo([("All bars", 0), ("Last 500", 500), ("Last 120", 120)])
        self.chart = Trace()
        self.instrument.currentIndexChanged.connect(self.redraw)
        self.range.currentIndexChanged.connect(self.redraw)
        self.caption = label("")
        mid.addLayout(row(self.instrument, self.range, None, self.caption))
        mid.addWidget(self.chart, 4)
        self.tabs = QTabWidget()
        self.tests = table(
            ["UTC", "Series A / B / C", "C lag", "Eligible", "Stable", "Passed"]
        )
        self.groups = []
        self.scope = combo(
            [
                ("All tests", "all"),
                ("Binary passes", "binary_pass"),
                ("Qualified", "qualifying"),
                ("Same bar", "same"),
                ("Previous bar", "lagged"),
            ]
        )
        self.scope.currentIndexChanged.connect(self.filtered)
        self.tabs.setCornerWidget(self.scope)
        self.tests.cellDoubleClicked.connect(self.inspect)
        self.events = table(["UTC", "Activity", "Cycle"])
        self.stages = table(["Stage", "Filter", "Remaining"])
        self.tests.setToolTip(
            "Each group tests eight sign or magnitude combinations. Passed counts those clearing both search benchmarks, before deduplication."
        )
        self.tabs.addTab(self.tests, "Tests")
        self.tabs.addTab(self.events, "Activity")
        self.tabs.addTab(self.stages, "Search stages")
        mid.addWidget(self.tabs, 5)
        self.foot = label("")
        self.foot.setWordWrap(True)
        mid.addWidget(self.foot)
        right = pane(265)
        right.addWidget(label("EVIDENCE   /   REPLAY", "section"))
        self.evidence = QTextEdit()
        self.evidence.setReadOnly(True)
        right.addWidget(self.evidence)
        self.verify = button("Reproduce", self.reproduce)
        self.folder = button("Show files", self.reveal)
        right.addLayout(row(self.verify, self.folder))
        split.setSizes([255, 710, 320])
        split.setChildrenCollapsible(False)
        menu = self.menuBar().addMenu("Research")
        for name, key, fn in [
            ("New instance", "Ctrl+N", self.setup),
            ("Discovery", "Ctrl+D", self.open_discovery),
            ("Forecast Lab", "Ctrl+L", self.open_lab),
            ("Reproduce", "Ctrl+R", self.reproduce),
            ("Show files", "Ctrl+O", self.reveal),
            ("Close window", "Ctrl+W", self.close),
            ("Quit Covary", "Ctrl+Q", QApplication.quit),
        ]:
            a = QAction(name, self)
            a.setShortcut(key)
            a.triggered.connect(fn)
            menu.addAction(a)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.refresh() if self.isVisible() else None)
        self.timer.start(250)
        self.refresh()
        self.select(
            next(iter(self.workers), None),
            None if self.workers or not self.library else self.library[0]["key"],
        )

    def filter_library(self):
        terms = self.filter.text().casefold().split()
        for i, m in enumerate(self.library):
            self.saved.item(i).setHidden(not all(t in m["index"] for t in terms))

    def setup(self):
        d = Setup(self)
        if d.exec():
            self.start(d.jobs, d.cadence.currentData())

    def open_discovery(self):
        from .discovery_view import Discovery

        if not hasattr(self, "research"):
            self.research = Discovery(self)
        self.research.refresh(True)
        self.research.show()
        self.research.raise_()
        self.research.activateWindow()

    def open_lab(self):
        from .lab_view import LabWindow

        key = self.run_id
        if not key:
            return
        if key not in self.lab_windows:
            self.lab_windows[key] = LabWindow(self, directory(jobs.ROOT, key))
        dialog = self.lab_windows[key]
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def duplicate(self):
        opts = (
            self.workers[self.worker]["options"]
            if self.worker
            else self.chart.data["manifest"]["source"]["market"]
        )
        self.start([opts], 0)

    def start(self, options, cadence):
        active = [
            w["options"]
            for w in self.workers.values()
            if w["stage"] not in jobs.FINISHED
        ]
        if any(o in active for o in options) or len(active) + len(options) > 6:
            QMessageBox.warning(
                self,
                "Active search",
                "This market set is active or the six-worker limit would be exceeded.",
            )
            return
        keys = [jobs.launch(self.db, o, cadence) for o in options]
        self.refresh()
        self.select(keys[0])
        self.tabs.setCurrentIndex(1)

    def command(self, action):
        if self.worker:
            jobs.control(self.db, self.worker, action)
            self.refresh()

    def toggle(self):
        self.command(
            "run" if self.workers[self.worker]["control"] == "pause" else "pause"
        )

    def select(self, worker, run=None):
        self.worker = worker
        self.last_seq = None
        self.groups = []
        self.scope.setCurrentIndex(0)
        self.scope.setVisible(bool(worker))
        self.tests.setRowCount(0)
        self.events.setRowCount(0)
        self.foot.setText("")
        self.tabs.setTabVisible(0, bool(worker))
        self.tabs.setTabVisible(1, bool(worker))
        self.tabs.setTabVisible(2, not worker)
        self.tabs.setCurrentIndex(
            (0 if self.workers[worker]["done"] else 1) if worker else 2
        )
        self.title.setText("Research")
        self.info.setText("Start a new instance to fetch market data.")
        self.stages.setRowCount(0)
        self.run_id = None
        self.chart.data = None
        self.chart.update()
        self.instrument.clear()
        self.caption.clear()
        self.evidence.setPlainText(
            "No saved result yet.\n\nThe first half goes to discovery. Replay starts after the candidate family is frozen."
        )
        self.verify.setEnabled(False)
        self.lab_button.setEnabled(False)
        self.folder.setEnabled(False)
        self.clone.setEnabled(bool(worker))
        self.progress.setValue(0)
        for q, key in [(self.active, worker), (self.saved, run)]:
            q.setCurrentRow(
                next(
                    (i for i in range(q.count()) if q.item(i).data(Qt.UserRole) == key),
                    -1,
                )
            )
        if run:
            self.show_run(run)
        self.refresh()

    def refresh(self):
        self.workers = {w["id"]: w for w in jobs.instances(self.db)}
        count = sum(w["stage"] not in jobs.FINISHED for w in self.workers.values())
        self.status.setText(f"LOCAL    {count} OPEN    {markets.now():%H:%M:%S} UTC  ")
        rows = []
        for key, w in self.workers.items():
            opt = w["options"]
            stage = w["stage"]
            color = (
                ERROR
                if stage in ("failed", "interrupted")
                else INK
                if stage not in jobs.FINISHED
                else "#dedede"
            )
            rows.append(
                (
                    key,
                    f"{opt.get('interval', '1d'):>3}  {opt['provider'].upper()}   {stage.upper()}\n{key[:6]}  {' '.join(opt['symbols'][:3])}",
                    color,
                )
            )
        entries(self.active, rows)
        mtime = jobs.ROOT.stat().st_mtime_ns
        if mtime != self.mtime:
            self.library = history(jobs.ROOT)
            self.mtime = mtime
            for m in self.library:
                try:
                    folder = directory(jobs.ROOT, m["key"])
                    manifest = json.loads((folder / "manifest.json").read_bytes())
                    ev = json.loads((folder / "evaluation.json").read_bytes())
                    n = len(ev["verdicts"])
                    title = m["title"].replace("London Strategic Edge", "LSE")
                    prefix = (
                        "SIM"
                        if m["kind"] == "simulation"
                        else m["created"][5:16].replace("T", " ")
                    )
                    m["label"] = f"{prefix}   {n} submitted\n{title}"
                    m["index"] = " ".join(
                        [
                            m["key"],
                            title,
                            m["title"],
                            m["kind"],
                            *manifest["panel"]["series"],
                            *[v["status"] for v in ev["verdicts"]],
                        ]
                    ).casefold()
                except (KeyError, TypeError, ValueError, OSError):
                    m["label"] = m["title"] + " · check record"
                    m["index"] = m["label"].casefold()
            entries(
                self.saved,
                [
                    (
                        m["key"],
                        m["label"],
                        "#cecece",
                    )
                    for m in self.library
                ],
            )
            self.filter_library()
            if not self.worker and self.run_id:
                self.saved.setCurrentRow(
                    next(
                        (
                            i
                            for i, m in enumerate(self.library)
                            if m["key"] == self.run_id
                        ),
                        -1,
                    )
                )
        w = self.workers.get(self.worker)
        enabled = bool(w and w["stage"] not in jobs.FINISHED and w["control"] != "stop")
        self.stop.setEnabled(enabled)
        self.pause.setEnabled(enabled)
        if not w:
            return
        selected_index = list(self.workers).index(self.worker)
        if self.active.currentRow() != selected_index:
            self.active.setCurrentRow(selected_index)
        self.pause.setText("Resume" if w["control"] == "pause" else "Pause")
        opt = w["options"]
        self.title.setText(
            f"{self.worker[:6]}   /   {opt['provider'].upper()}   {opt.get('interval', '1d')}   ·   {w['stage'].upper()}"
        )
        self.info.setText(
            "   ".join(opt["symbols"])
            + "\n"
            + w["message"]
            + (
                " · stop pending"
                if not enabled
                and w["control"] == "stop"
                and w["stage"] not in jobs.FINISHED
                else ""
            )
        )
        self.progress.setMaximum(max(1, w["total"]))
        self.progress.setValue(w["done"])
        if w["run"] and self.run_id != w["run"]:
            self.show_run(w["run"])
        if self.last_seq and self.last_seq[2:] == (
            w["done"],
            w["updated"],
            w["stage"],
            w["cycle"],
        ):
            return
        tests = jobs.recent(
            self.db, self.worker, max(1, w["total"] // 8), cycle=w["cycle"]
        )
        events = jobs.recent(self.db, self.worker, 100, events=True)
        seq = (
            tests[0]["seq"] if tests else 0,
            events[0]["seq"] if events else 0,
            w["done"],
            w["updated"],
            w["stage"],
            w["cycle"],
        )
        if self.last_seq != seq:
            was_empty = not self.tests.rowCount()
            self.last_seq = seq
            self.groups = tests
            populate(
                self.tests,
                [
                    (
                        t["utc"][11:19],
                        " / ".join(t["series"]),
                        t["lag"],
                        t["eligible"],
                        t["stable"],
                        t["qualifying"],
                    )
                    for t in tests
                ],
            )
            self.filtered()
            populate(
                self.events,
                [(t["utc"][11:19], t["message"], t["cycle"]) for t in events],
            )
            self.foot.setText(
                f"Cycle {w['cycle']}  ·  {w['done']:,} / {w['total']:,} specifications  ·  {len(tests)} groups\nDouble-click a group for all 8 tests. Lag 1 uses the previous bar."
            )
            if tests and was_empty:
                self.tabs.setCurrentIndex(0)

    def filtered(self):
        key = self.scope.currentData()
        for i, t in enumerate(self.groups):
            shown = (
                key == "all"
                or (key == "lagged" and t["lag"] == 1)
                or (key == "same" and t["lag"] == 0)
                or t.get(key, 0) > 0
            )
            self.tests.setRowHidden(i, not shown)

    def inspect(self, index, column):
        test = self.groups[index]
        if "variants" not in test:
            QMessageBox.information(
                self, "Test group", "This older instance saved group totals only."
            )
            return
        d = QDialog(self)
        d.setWindowTitle("Test group · " + test["utc"])
        d.resize(660, 390)
        layout = QVBoxLayout(d)
        layout.addWidget(
            label(
                f"Cycle {test['cycle']}   /   C lag {test['lag']}   /   before selection",
                "section",
            )
        )
        grid = table(["Variant", *test["series"], "Search outcome"])
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(grid)
        rows = []
        for i, state in enumerate(test["variants"]):
            event = [
                "positive"
                if bit == "0"
                else (f"|r| > {cut:.3%}" if cut is not None else "unavailable")
                for bit, cut in zip(f"{i:03b}", test["magnitude_cuts"])
            ]
            rows.append([test["done"] - 7 + i, *event, state])
        populate(grid, rows)
        note = label(
            "Thresholds use the first search quarter. Each row shows the filter that stopped the test or qualification before deduplication. The third column of events uses the indicated lag."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addLayout(row(None, button("Close", d.accept)))
        d.exec()

    def show_run(self, key):
        try:
            d = workspace(directory(jobs.ROOT, key))
        except (ValueError, KeyError, OSError) as exc:
            self.evidence.setPlainText(f"Cannot load record. {exc}")
            return
        self.run_id = key
        self.lab_button.setEnabled(True)
        self.chart.data = d
        m, s, e = d["manifest"], d["search"], d["evaluation"]
        p = m["panel"]
        self.instrument.clear()
        self.instrument.addItems(p["series"])
        if s["candidates"]:
            self.instrument.setCurrentText(
                s["candidates"][0]["spec"]["events"][0]["series"]
            )
        self.caption.setText(f"{p['rows']:,} rows  ·  {m['kind'].upper()}")
        self.redraw()
        self.verify.setEnabled(self.checker is None)
        self.folder.setEnabled(True)
        self.clone.setEnabled(
            bool(self.worker or m["source"].get("market"))
            and not m["source"].get("fixed_window")
        )
        if not self.worker:
            self.title.setText(
                m["source"]["title"].replace("London Strategic Edge", "LSE")[:44]
            )
            self.info.setText(
                "   ".join(p["series"]) + "\n" + p["start"] + " → " + p["end"]
            )
            self.progress.setMaximum(1)
            self.progress.setValue(1)
            populate(
                self.stages,
                [
                    (n, k, v)
                    for n, (k, v) in enumerate(
                        [
                            ("Specifications", s["attempted"]),
                            ("Eligible", s["eligible"]),
                            ("Stable", s["stable"]),
                            ("Binary benchmark", s["binary_pass"]),
                            ("Refined benchmark", s["qualifying"]),
                            ("Submitted", e["n_submitted"]),
                        ],
                        1,
                    )
                ],
            )
            self.foot.setText(
                "Completed run. Choose an instance to inspect individual tests."
            )
        lines = [
            m["kind"].upper() + "   /   DIAGNOSTIC",
            key,
            "",
            f"{s['attempted']:,} attempted   ·   {e['n_submitted']} submitted",
            f"{s['eligible']:,} eligible   ·   {s['stable']:,} stable",
            "",
        ]
        if not e["verdicts"]:
            lines += ["No candidate survived selection.", ""]
        for c in s["near_misses"]:
            lines += ["REJECTED  /  NEVER REPLAYED", c["title"], c["reason"], ""]
        for v in e["verdicts"]:
            c = next(c for c in s["candidates"] if c["id"] == v["id"])
            lines += [
                STATUS.get(v["status"], v["status"]).upper(),
                c["description"],
                v["reason"],
            ]
            if v.get("n_complete"):
                lines.append(
                    f"{v['n_complete']:,} complete of {v['n_possible']:,} possible"
                )
            if v["effect"] is not None:
                lines.append(f"Mean log contrast  {v['effect']:+.3f}")
            if all(a["transform"] == "return" for a in c["spec"]["events"][:2]):
                lo, hi = [agreement(v["counts"], i) for i in (0, 1)]
                if lo is not None and hi is not None:
                    lines.append(
                        f"Direction agreement with condition {hi:.1%}, otherwise {lo:.1%}. Zero counts as nonpositive."
                    )
            if v.get("interval"):
                lines += [
                    "95% interval  " + " to ".join(f"{a:+.3f}" for a in v["interval"])
                ]
            if v.get("p_adjusted") is not None:
                lines.append(f"Within-run adjusted p  {v['p_adjusted']:.4g}")
            lines.extend(v["flags"])
            lines += [""]
        study = intraday_study(m, e)
        if study:
            q = study["massive_2026q1"]["all"]
            residual = study["original_peers_residualized"]
            lines += [
                "POST HOC   /   HISTORICAL ONLY",
                f"Massive Q1 2026 · {q['n']:,} bars. Same rule, earlier dates. Agreement {q['agreement'][1]:.1%} vs {q['agreement'][0]:.1%}.",
                f"Original replay after removing five peer exposures from GOOGL and NVDA · {residual['agreement'][1]:.1%} vs {residual['agreement'][0]:.1%}.",
                "Shared moves may explain much of the gap. Same-bar information gives no advance warning. Eight intraday searches were inspected.",
                "",
            ]
        lines += [
            "SEARCH",
            p["start"] + " → " + p["search_end"],
            "LATER INPUT",
            p["replay_start"] + " → " + p["end"],
            f"{e['embargo']} rows embargoed",
            "",
            m["source"]["source"],
            m["source"].get("calendar", ""),
            "",
            "Missing returns per series",
            ", ".join(f"{n} {v}" for n, v in zip(p["series"], p["missing"])),
            "",
            "LIMITS",
            *e["limitations"],
        ]
        from html import escape

        formatted = []
        for i, line in enumerate(lines):
            title = line and (line.isupper() or i == 0)
            color = INK if title else (DIM if i == 1 else "#dfdfdf")
            weight = "bold" if title else "normal"
            formatted.append(
                f'<span style="color:{color};font-weight:{weight}">{escape(line)}</span>'
            )
        self.evidence.setHtml(
            '<div style="line-height:125%">' + "<br>".join(formatted) + "</div>"
        )

    def redraw(self):
        self.chart.index = max(0, self.instrument.currentIndex())
        self.chart.span = self.range.currentData() or 0
        self.chart.update()

    def reveal(self):
        if self.run_id:
            subprocess.Popen(["open", str(directory(jobs.ROOT, self.run_id))])

    def reproduce(self):
        if not self.run_id or self.checker:
            return
        proc = QProcess(self)
        self.checker = proc
        key = self.run_id
        self.verify.setEnabled(False)
        self.verify.setText("Checking…")
        proc.setProcessChannelMode(QProcess.MergedChannels)

        def finish(*_):
            lines = (
                bytes(proc.readAllStandardOutput())
                .decode(errors="replace")
                .splitlines()
            )
            self.verify.setEnabled(bool(self.run_id))
            self.verify.setText("Reproduce")
            self.checker = None
            QMessageBox.information(
                self,
                "Reproduction · " + key,
                lines[-1] if lines else "Check could not complete.",
            )
            proc.deleteLater()

        proc.finished.connect(finish)
        proc.start(
            str(Path(sys.executable).parent / "covary"),
            ["replay", str(directory(jobs.ROOT, key))],
        )


def main(instance=None, run=None, lab=False):
    app = QApplication(sys.argv)
    app.setApplicationName("Covary")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    if not instance and not run and not lab:
        from .desk import Desk

        win = Desk()
        win.show()
        win.raise_()
        win.activateWindow()
        return app.exec()
    win = Workstation()
    if instance in win.workers:
        win.select(instance)
    if run and any(m["key"] == run for m in win.library):
        win.select(None, run)
    win.show()
    win.raise_()
    win.activateWindow()
    if lab:
        win.open_lab()
    return app.exec()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--instance")
    parser.add_argument("--run")
    parser.add_argument("--lab", action="store_true")
    args, _ = parser.parse_known_args()
    sys.exit(main(args.instance, args.run, args.lab))
