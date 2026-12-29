"""Native Covary research desk. The worker and frozen records stay independent."""

import json
from contextlib import closing
from threading import Event

import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtCore import (
    QObject,
    QRunnable,
    QSettings,
    QSignalBlocker,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QKeySequence,
)

from . import autonomy as engine
from . import brief as b
from . import instances
from . import model_tests as mt
from . import performance as perf
from .desk_style import DARK, LIGHT, stylesheet
from .desktop import Workstation


def small_font(size, bold=False, mono=False):
    f = QFont("Menlo" if mono else "Helvetica Neue")
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def stack(name, margin=0, spacing=0):
    widget, layout = panel()
    widget.setObjectName(name)
    layout.setContentsMargins(margin, 0, margin, 0)
    layout.setSpacing(spacing)
    return widget, layout


def band(name, height, margin):
    frame = W.QWidget()
    frame.setObjectName(name)
    frame.setFixedHeight(height)
    row = W.QHBoxLayout(frame)
    row.setSpacing(0)
    row.setContentsMargins(margin, 0, margin, 0)
    return frame, row


def label(text="", role="", wrap=False):
    w = W.QLabel(text)
    w.setObjectName(role)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.PlainText)
    return w


def btn(text, slot, role=""):
    w = W.QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    if role in ("watchgroup", "market", "choice", "tab"):
        # macOS accessibility can toggle a checkable button without sending clicked.
        w.setCheckable(True)
        w.toggled.connect(lambda _checked: slot())
    else:
        w.clicked.connect(lambda: slot())
    return w


def line(*parts):
    layout = W.QHBoxLayout()
    layout.setSpacing(3)
    for w in parts:
        if w is None:
            layout.addStretch()
        else:
            layout.addWidget(
                w,
                1
                if isinstance(w, W.QLabel)
                and w.sizePolicy().horizontalPolicy() == W.QSizePolicy.Ignored
                else 0,
            )
    return layout


def pct(x):
    return "—" if x is None else f"{x:+.2%}".replace("-", "−")


class Signals(QObject):
    done = Signal(object)
    ready = Signal(object)


class Scan(QRunnable):
    def __init__(self, root, cache, metrics):
        super().__init__()
        self.root = root
        self.metrics = metrics
        self.cache = cache
        self.signals = Signals()
        self.cancelled = Event()

    def run(self):
        try:
            with closing(engine.connect(self.root, read=True)) as db:
                db.execute("BEGIN")
                items = b.library(db)
                db.rollback()
                for item in items:
                    if item["id"] in self.metrics:
                        item["stats"] = self.metrics[item["id"]]
                if any(
                    item["net"] is not None and "stats" not in item for item in items
                ):
                    self.signals.ready.emit([item.copy() for item in items])
                panels = {}
                picks = b.shortlist(
                    db, items, self.cache, cancelled=self.cancelled.is_set, panels=panels
                )
                for item in items:
                    if self.cancelled.is_set():
                        return
                    if item["net"] is None or "stats" in item:
                        continue
                    try:
                        stats = perf.trial(b.inputs(db, item["id"], panels))
                        if not np.isclose(
                            stats["total"], item["net"], atol=1e-9, rtol=0
                        ):
                            raise ValueError("Saved return differs")
                        self.metrics[item["id"]] = stats
                        item["stats"] = stats
                    except b.DATA_ERRORS as exc:
                        item["metric_error"] = str(exc)
                for item in picks:
                    item["stats"] = self.metrics.get(item["id"], {})
            self.signals.done.emit((items, picks))
        except Exception as exc:  # noqa: BLE001 - deliver failures across the Qt worker boundary
            self.signals.done.emit(str(exc))


class Grid(W.QTableWidget):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.currentRow() >= 0:
                self.cellActivated.emit(self.currentRow(), self.currentColumn())
            event.accept()
            return
        super().keyPressEvent(event)


class Cell(W.QTableWidgetItem):
    def __init__(self, value, percent=False, neutral=False, colors=DARK):
        text = (
            pct(value)
            if percent
            else "—"
            if value is None
            else f"{value:.2f}"
            if isinstance(value, float)
            else str(value)
        )
        if neutral and percent and value is not None:
            text = f"{value:.2%}"
        super().__init__(text)
        self.value = value
        self.setToolTip(text)
        if isinstance(value, (int, float)) or percent:
            self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if percent and value is not None and not neutral:
            self.setForeground(
                QColor(
                    colors["up" if value > 0 else "down" if value < 0 else "secondary"]
                )
            )

    def __lt__(self, other):
        if self.value is None or other.value is None:
            if self.value is other.value:
                return False
            descending = (
                self.tableWidget().horizontalHeader().sortIndicatorOrder()
                == Qt.DescendingOrder
            )
            return descending if self.value is None else not descending
        return self.value < other.value


def panel():
    widget = W.QWidget()
    layout = W.QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(3)
    return widget, layout


PAGES = [
    ("models", "MODELS"),
    ("studies", "TRIALS"),
    ("watch", "SAVED"),
    ("queue", "QUEUE"),
    ("future", "FORWARD"),
    ("log", "LOG"),
]


class Desk(W.QMainWindow):
    def __init__(self, root=None, settings=None):
        super().__init__()
        self.root = root or instances.ROOT
        self.settings = settings or QSettings("Triptych", "Desk")
        self.saved = set(json.loads(self.settings.value("pins", "[]")))
        self.items = []
        self.picks = []
        self.models = []
        self.queue = []
        self.logs = []
        self.worker = self.manual = self.snapshot = self.selected = self.current = (
            self.loaded
        ) = None
        self.cache = {}
        self.metrics = {}
        self.model_stats = {}
        self.pool = QThreadPool(self)
        W.QApplication.instance().aboutToQuit.connect(self.end_scan)
        self.page = "models"
        self.setWindowTitle("Covary")
        self.resize(1480, 940)
        self.setMinimumSize(830, 560)
        desk, v = panel()
        desk.setObjectName("desk")
        v.setSpacing(0)
        v.setContentsMargins(0, 0, 0, 0)
        self.setCentralWidget(desk)
        self.nav = {}
        menu = self.menuBar().addMenu("Research")

        def action(name, key, fn):
            act = QAction(name, self)
            act.setShortcut(QKeySequence(key))
            act.triggered.connect(lambda: fn())
            menu.addAction(act)

        for i, (key, name) in enumerate(PAGES, 1):

            def show(k=key):
                self.show_page(k)

            self.nav[key] = btn(f"{name}  {i}", show, "tab")
            action(name, f"F{i}", show)
            alias = QAction(self)
            alias.setShortcut(f"Ctrl+{i}")
            alias.triggered.connect(lambda checked=False, fn=show: fn())
            self.addAction(alias)
        self.pause = btn("PAUSE", self.toggle)
        self.pause.setEnabled(False)
        tools = btn("TOOLS", lambda: None)
        pop = W.QMenu(self)
        tools.setMenu(pop)
        for name, key, fn in [
            ("New study", "Ctrl+N", self.create),
            ("Study library", "Ctrl+L", self.open_library),
            ("Cross-market", "Ctrl+K", self.cross),
            ("Forecast lab", "Ctrl+J", self.forecasts),
            ("Retirement", "Ctrl+R", self.retirement),
            ("Engine details", "Ctrl+D", self.engine_details),
            ("Copy table", "Ctrl+Shift+C", self.copy_table),
            ("Methods", "Ctrl+/", self.help),
            ("Close window", "Ctrl+W", self.close),
        ]:
            action(name, key, fn)
            pop.addAction(menu.actions()[-1])
        # Two header rows share a left edge with the market list below.
        top, header = band("bar", 44, 0)
        self.identity, identity = stack("side", 14, 0)
        self.identity.setFixedWidth(248)
        identity.addStretch()
        identity.addWidget(label("Research", "brand"))
        identity.addWidget(label("Historical replay · simulation only", "muted"))
        identity.addStretch()
        header.addWidget(self.identity)
        for w in self.nav.values():
            header.addWidget(w)
        header.addStretch()
        self.newstudy = btn("NEW STUDY", self.create)
        self.theme = btn("☀", self.toggle_theme)
        self.theme.setToolTip("Toggle light and dark appearance")
        for w in (self.newstudy, tools, btn("?", self.help), self.theme):
            header.addWidget(w)
            header.addSpacing(7)
        v.addWidget(top)
        self.mode = label("Connecting", "state")
        self.phase = label("", "sub")
        self.phase.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.stats = label("", "sub")
        self.search = W.QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(lambda: self.grid.setFocus())
        self.search.textChanged.connect(self.populate)
        action("Find", "Ctrl+F", self.find)
        self.filter = W.QComboBox()
        self.filter.currentIndexChanged.connect(self.populate)
        self.rows = label("", "sub")
        self.view = W.QComboBox(self)
        self.view.addItems(["Performance", "Calendar returns", "Stress tests"])
        self.view.hide()
        self.view.currentIndexChanged.connect(self.change_view)
        self.context = label("", "sub")
        self.context.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        bar, controls = band("bar", 38, 0)
        self.command, cmd = band("side", 37, 11)
        cmd.setSpacing(7)
        cmd.addWidget(label("›", "prompt"))
        cmd.addWidget(self.search)
        self.command.setFixedWidth(248)
        controls.addWidget(self.command)
        controls.addSpacing(10)
        self.choices = []
        for j, name in enumerate(("Performance", "Annual", "Stress")):
            w = btn(name, lambda i=j: self.choose(i), "choice")
            controls.addWidget(w)
            self.choices.append(w)
        controls.addSpacing(10)
        controls.addWidget(self.filter)
        controls.addSpacing(12)
        controls.addWidget(self.context, 1)
        for w in (self.pause, btn("COPY", self.copy_table)):
            controls.addWidget(w)
            controls.addSpacing(8)
        v.addWidget(bar)
        frame = W.QHBoxLayout()
        frame.setSpacing(0)
        v.addLayout(frame, 1)
        self.sidebar, side = stack("side", 0, 0)
        self.sidebar.setFixedWidth(248)
        self.tree = W.QScrollArea()
        self.tree.setWidgetResizable(True)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        header, cols = band("group", 25, 12)
        cols.addWidget(label("MARKET", "key"), 1)
        for name, width in (("CAGR", 71), ("SHARPE", 64)):
            col = label(name, "key")
            col.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            col.setFixedWidth(width)
            cols.addWidget(col)
        side.addWidget(header)
        self.model_nodes = {}
        self.groups = {}
        self.folded = set()
        side.addWidget(self.tree)
        frame.addWidget(self.sidebar)
        middle, center = stack("main", 10, 10)
        center.setContentsMargins(10, 10, 10, 10)
        frame.addWidget(middle, 1)
        self.overview, overview = stack("section", 1, 0)
        self.notice = label("", "notice", True)
        self.notice.setTextFormat(Qt.RichText)
        overview.addWidget(self.notice)
        summary, boxes = band("summary", 48, 0)
        self.figures = []
        for i in range(5):
            box, col = stack("side" if i < 4 else "box", 11, 2)
            title = label("", "key")
            number = label("", "figure")
            col.addWidget(title)
            col.addWidget(number)
            self.figures.append((title, number))
            boxes.addWidget(box, 1)
        overview.addWidget(summary)
        center.addWidget(self.overview)
        self.split = W.QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        center.addWidget(self.split, 1)
        table, table_layout = stack("section", 1, 0)
        tablehead, tablerow = band("group", 34, 11)
        tablerow.setSpacing(12)
        self.heading = label("", "flag")
        self.caption = label("", "sub")
        self.caption.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        tablerow.addWidget(self.heading)
        tablerow.addWidget(self.caption, 1)
        tablerow.addWidget(self.rows)
        table_layout.addWidget(tablehead)
        self.grid = Grid()
        self.grid.installEventFilter(self)
        self.grid.verticalHeader().hide()
        self.grid.verticalHeader().setMinimumSectionSize(18)
        self.grid.verticalHeader().setDefaultSectionSize(25)
        self.grid.setAlternatingRowColors(False)
        self.grid.setSelectionBehavior(W.QTableWidget.SelectRows)
        self.grid.setSelectionMode(W.QTableWidget.SingleSelection)
        self.grid.setEditTriggers(W.QTableWidget.NoEditTriggers)
        self.grid.setShowGrid(False)
        self.grid.setHorizontalScrollMode(W.QTableWidget.ScrollPerPixel)
        self.grid.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.grid.currentCellChanged.connect(self.pick)
        self.grid.cellActivated.connect(self.activate)
        self.grid.setMinimumHeight(95)
        self.grid.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        table_layout.addWidget(self.grid, 1)
        self.split.addWidget(table)
        self.left, numbers = stack("section", 1, 0)
        self.left.setMinimumHeight(192)
        self.name = label("", "sub")
        self.name.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.cost = W.QComboBox()
        for bp in (0, 2, 5, 10, 20):
            self.cost.addItem(f"{bp} bp", bp)
        self.cost.setCurrentIndex(2)
        self.delay = W.QComboBox()
        for n in (1, 2):
            self.delay.addItem(f"Delay {n}", n)
        self.base = W.QComboBox()
        self.base.addItems(["Reversal", "Momentum"])
        for selector in (self.cost, self.delay, self.base):
            selector.currentIndexChanged.connect(self.redraw)
        years, yrow = band("group", 36, 11)
        yrow.setSpacing(8)
        yrow.addWidget(label("ANNUAL RETURNS", "flag"))
        yrow.addWidget(self.name, 1)
        for w in (self.cost, self.delay, self.base):
            yrow.addWidget(w)
        numbers.addWidget(years)
        self.annual = W.QTableWidget()
        self.annual.setEditTriggers(W.QTableWidget.NoEditTriggers)
        self.annual.setSelectionBehavior(W.QTableWidget.SelectRows)
        self.annual.setAlternatingRowColors(False)
        self.annual.setShowGrid(False)
        self.annual.verticalHeader().hide()
        self.annual.verticalHeader().setMinimumSectionSize(18)
        self.annual.verticalHeader().setDefaultSectionSize(23)
        self.annual.horizontalHeader().setMinimumSectionSize(38)
        self.annual.setMinimumWidth(260)
        numbers.addWidget(self.annual, 1)
        self.legend = label("", "sub", True)
        self.legend.setContentsMargins(10, 5, 10, 5)
        numbers.addWidget(self.legend)
        self.split.addWidget(self.left)
        self.split.setSizes([460, 238])
        if self.settings.contains("tenorRows"):
            self.split.restoreState(self.settings.value("tenorRows"))
        self.ticket = W.QScrollArea()
        self.ticket.setObjectName("ticket")
        self.ticket.setWidgetResizable(True)
        self.ticket.setFixedWidth(318)
        self.ticket.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        frame.addWidget(self.ticket)
        sidebar, bands = stack("inspector", 0, 0)
        self.ticket.setWidget(sidebar)
        self.ticket_body, fields = stack("fields", 0, 0)
        bands.addWidget(self.ticket_body)
        self.fields = fields
        right, notes = stack("group", 14, 8)
        notes.setContentsMargins(14, 12, 14, 12)
        self.title = label("", "key", True)
        notes.addWidget(self.title)
        self.notes = W.QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setMinimumHeight(165)
        notes.addWidget(self.notes)
        self.save = btn("SAVE", self.pin)
        self.details = btn("RECORD", self.evidence)
        self.stress = btn("STARTS", self.offsets)
        notes.addLayout(line(self.stress, self.save, self.details, None))
        bands.addWidget(right)
        bands.addStretch()
        footer, foot = band("foot", 24, 12)
        foot.setSpacing(14)
        self.foot = label("", "sub")
        self.foot.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        foot.addWidget(self.mode)
        foot.addWidget(self.phase, 1)
        foot.addWidget(self.stats)
        foot.addWidget(self.foot, 1)
        v.addWidget(footer)
        self.apply_theme()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)
        self.show_page("models")
        self.refresh()
        self.grid.setFocus()

    def choose(self, i):
        self.view.setCurrentIndex(i)
        with QSignalBlocker(self.choices[i]):
            self.choices[i].setChecked(True)

    def apply_theme(self):
        self.colors = LIGHT if self.settings.value("light", False, type=bool) else DARK
        self.theme.setText("☾" if self.colors is LIGHT else "☀")
        self.centralWidget().setStyleSheet(stylesheet(self.colors))

    def toggle_theme(self):
        self.settings.setValue("light", self.colors is DARK)
        self.apply_theme()
        self.fill_side()
        self.populate()

    def fold(self, h):
        self.folded.symmetric_difference_update({h})
        button, body = self.groups[h]
        with QSignalBlocker(button):
            button.setChecked(h not in self.folded)
        body.setVisible(h not in self.folded)
        self.group_label(h)

    def group_label(self, h):
        opened = h not in self.folded
        button, body = self.groups[h]
        caption = (
            f"{h} SESSION" + ("S" if h != 1 else "") + f"      {body.layout().count()}"
        )
        button.setText(("▾    " if opened else "▸    ") + caption)
        button.setAccessibleName(caption)

    def fill_side(self):
        content, side = stack("watchlist")
        self.model_nodes.clear()
        self.groups.clear()
        for h in mt.HORIZONS:
            rows = [r for r in self.models if r["horizon"] == h]
            if not rows:
                continue
            group = btn("", lambda n=h: self.fold(n), "watchgroup")
            with QSignalBlocker(group):
                group.setChecked(h not in self.folded)
            side.addWidget(group)
            body, layout = stack("markets")
            self.groups[h] = (group, body)
            side.addWidget(body)
            for r in sorted(rows, key=lambda r: r["feed"]):
                stats = r.get("stats", {})
                sharpe = stats.get("sharpe")
                value = stats.get("cagr")
                key = (r["feed"], h)
                item = btn("", lambda k=key: self.jump(k), "market")
                item.setFixedHeight(25)
                cols = W.QHBoxLayout(item)
                cols.setContentsMargins(12, 0, 12, 0)
                cols.setSpacing(0)
                market = r["feed"].split()[0].upper()
                ratio = "—" if sharpe is None else f"{sharpe:.2f}"
                item.setAccessibleName(
                    f"{market}, {h} sessions, CAGR {pct(value)}, Sharpe {ratio}"
                )
                item.setToolTip(
                    r["plan"].get("model", {}).get("name", "Pending replay")
                )
                for n, (text, width) in enumerate(
                    ((market, 0), (pct(value), 71), (ratio, 64))
                ):
                    cell = label(text, "ticker" if n == 0 else "marketval")
                    cell.setAttribute(Qt.WA_TransparentForMouseEvents)
                    if width:
                        cell.setFixedWidth(width)
                        cell.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    if n == 1 and value:
                        cell.setStyleSheet(
                            "color:" + self.colors["up" if value > 0 else "down"]
                        )
                    cols.addWidget(cell, 0 if width else 1)
                layout.addWidget(item)
                self.model_nodes[key] = item
            self.group_label(h)
            body.setVisible(h not in self.folded)
        side.addStretch()
        self.tree.setWidget(content)
        self.sync_side()

    def sync_side(self):
        for k, w in self.model_nodes.items():
            with QSignalBlocker(w):
                w.setChecked(k == self.current)
        if self.current in self.model_nodes and self.current[1] not in self.folded:
            self.tree.ensureWidgetVisible(self.model_nodes[self.current], 0, 0)

    def jump(self, key):
        if self.page != "models" or not any(k == key for _, k in self.shown):
            self.show_page("models")
        for i in range(self.grid.rowCount()):
            if self.shown[self.grid.item(i, 0).data(Qt.UserRole)][1] == key:
                self.grid.setCurrentCell(i, 0)
                self.grid.scrollToItem(self.grid.item(i, 0))
                self.sync_side()
                break

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent

        if (
            obj is getattr(self, "grid", None)
            and event.type() == QEvent.KeyPress
            and event.text() in ("/", "?", "1", "2", "3", "4", "5", "6")
            and not event.modifiers()
            & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
        ):
            self.keyPressEvent(event)
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, e):
        if e.text() == "?" and not self.search.hasFocus():
            self.help()
            return
        if not e.modifiers() and not self.search.hasFocus():
            if e.text() == "/":
                self.find()
                return
            if e.text() in ("1", "2", "3", "4", "5", "6"):
                self.show_page(PAGES[int(e.text()) - 1][0])
                return
        super().keyPressEvent(e)

    def summarize(self, rows):
        import statistics

        display = self.page in ("models", "studies", "watch")
        self.overview.setVisible(display and self.height() >= 660)
        self.heading.setText(
            {
                "models": "MODEL COMPARISON",
                "studies": "RESEARCH TRIALS",
                "watch": "SAVED TRIALS",
                "queue": "FEED COVERAGE",
                "future": "FORWARD TESTS",
                "log": "ENGINE ACTIVITY",
            }[self.page]
        )
        self.caption.setText(
            (
                "Net of costs · 5 bp per turnover",
                "Compounded yearly · * partial year",
                "Benchmark and timing checks",
            )[self.view.currentIndex()]
            if display
            else ""
        )
        if not display:
            return
        self.notice.setText(
            f'<b style="color:{self.colors["amber"]}">Historical replay.</b>  The model is chosen on earlier data. Returns below use later observations and simulated trading costs.'
            if self.page == "models"
            else f'<b style="color:{self.colors["amber"]}">Trials.</b>  The portfolio replay is separate from the original relationship test. Results can span different dates.'
        )
        scored = [r["stats"] for _, r, _ in rows if r.get("stats")]

        def median(field, as_pct=False):
            vals = [x[field] for x in scored if x[field] is not None]
            if not vals:
                return "—"
            v = statistics.median(vals)
            return pct(v) if as_pct else f"{v:.2f}"

        values = [
            ("REPLAYS", str(len(scored))),
            ("POSITIVE", f"{sum(x['total'] > 0 for x in scored)} / {len(scored)}"),
            ("MEDIAN CAGR", median("cagr", True)),
            ("MEDIAN SHARPE", median("sharpe")),
            ("MEDIAN DD", median("drawdown", True)),
        ]
        if (
            self.worker
            and self.page != "models"
            and any(r["net"] is not None and "stats" not in r for _, r, _ in rows)
        ):
            values = [(key, "…") for key, _value in values]
        for (title, number), (key, value) in zip(self.figures, values, strict=True):
            title.setText(key)
            number.setText(value)

    def show_ticket(self, d):
        while self.fields.count():
            part = self.fields.takeAt(0).widget()
            part.hide()
            part.deleteLater()
        if not d:
            return

        def section(name, pairs):
            shell, box = stack("group", 14, 8)
            box.setContentsMargins(14, 12, 14, 12)
            box.addWidget(label(name, "key"))
            grid = W.QGridLayout()
            grid.setVerticalSpacing(9)
            grid.setHorizontalSpacing(3)
            for i, (key, value) in enumerate(pairs):
                cell, col = stack("entry", 0, 2)
                col.addWidget(label(key, "key"))
                num = label(value, "figure")
                if value.startswith(("+", "−")):
                    num.setStyleSheet(
                        "color:"
                        + self.colors["up" if value.startswith("+") else "down"]
                    )
                col.addWidget(num)
                grid.addWidget(cell, i // 3, i % 3)
            for j in range(3):
                grid.setColumnStretch(j, 1)
            box.addLayout(grid)
            self.fields.addWidget(shell)

        def ratio(key):
            return "—" if d[key] is None else f"{d[key]:.2f}"

        r = self.selected
        header, h = stack("group", 14, 5)
        h.setContentsMargins(14, 12, 14, 12)
        h.addWidget(label(self.name.text(), "brand", True))
        h.addWidget(label(f"{d['start']}  —  {d['end']}", "sub"))
        h.addWidget(
            label(
                "  ".join(
                    r["plan"]["names"]
                    if self.page == "models"
                    else [t[0] for t in r["terms"]]
                ),
                "sub",
                True,
            )
        )
        self.fields.addWidget(header)
        section(
            f"PERFORMANCE   ·   {self.cost.currentText().upper()}   /   {self.delay.currentText().upper()}",
            [
                ("CAGR", pct(d["cagr"])),
                ("TOTAL", pct(d["total"])),
                ("DAYS", str(d["days"])),
                ("SHARPE", ratio("sharpe")),
                ("SORTINO", ratio("sortino")),
                ("CALMAR", ratio("calmar")),
            ],
        )
        vol = "—" if d["vol"] is None else f"{d['vol']:.2%}"
        section(
            "RISK",
            [
                ("MAX DD", pct(d["drawdown"])),
                ("VOL / YR", vol),
                (
                    "UP YEARS",
                    f"{sum(y['total'] > 0 for y in d['years'].values())} / {len(d['years'])}",
                ),
            ],
        )
        benchmark = d["benchmark"]
        section(
            self.base.currentText().upper() + "   ·   BENCHMARK",
            [
                ("CAGR", pct(benchmark["cagr"])),
                ("RETURN", pct(benchmark["total"])),
                ("EXCESS", f"{100 * (d['total'] - benchmark['total']):+.2f} pp"),
            ],
        )
        if self.page == "models":
            o = r["result"]
            section(
                "COST TEST   ·   DELAY 1",
                [(f"{v} BP", pct(o["costs"][str(v)])) for v in (0, 10, 20)],
            )
            starts = self.gate["starts"]
            section(
                "START TEST   ·   5 BP",
                [
                    (
                        "POSITIVE",
                        f"{sum(x['model'] > 0 for x in starts)}/{len(starts)}",
                    ),
                    ("WORST", pct(min(x["model"] for x in starts))),
                    ("BEST", pct(max(x["model"] for x in starts))),
                ],
            )

    def find(self):
        self.search.setFocus()
        self.search.selectAll()

    def refresh(self):
        if not (self.root / engine.FILE).exists():
            self.mode.setText("OFFLINE")
            self.phase.setText("No research database · use + STUDY or open the library")
            return
        try:
            with closing(engine.connect(self.root, read=True)) as db:
                db.execute("PRAGMA busy_timeout=150")
                db.execute("BEGIN")
                snap = b.summary(db)
                models = mt.records(db)
                perf.models(db, models, self.model_stats)
                queue = [
                    dict(r)
                    for r in db.execute("""select f.name,f.end,f.error,f.sha,count(t.id) trials,
                    count(distinct t.family) families,sum(t.win) wins, sum(t.attempted) tests,
                    sum(t.phase='failed') failures from feeds f left join trials t on f.name=t.feed
                    group by f.name order by f.sha IS NULL,trials,f.rowid""")
                ]
                logs = [
                    dict(r)
                    for r in db.execute(
                        "select * from activity order by id desc limit 300"
                    )
                ]
            changed = models != self.models
            old = self.snapshot
            self.snapshot = snap
            s = snap["service"]
            c = snap["counts"]
            self.mode.setText("●  " + snap["status"])
            self.mode.setStyleSheet(
                "color:" + self.colors["up" if snap["status"] == "Running" else "amber"]
            )
            self.phase.setText(snap["message"])
            self.phase.setToolTip(snap["message"])
            self.pause.setEnabled(snap["status"] != "Offline")
            self.pause.setText("RESUME" if s["paused"] else "PAUSE")
            self.stats.setText(
                f"{c['replays']} REPLAYS   {c['datasets']} DATASETS   {c['errors']} ERR   {snap['cross']['studies']} CROSS   {len(snap['plans'])} FWD"
            )
            if self.page in ("queue", "future", "models", "log") and (
                not old
                or {
                    "queue": queue != self.queue,
                    "future": snap["plans"] != old["plans"],
                    "models": models != self.models,
                    "log": logs != self.logs,
                }[self.page]
            ):
                self.models, self.queue, self.logs = models, queue, logs
                self.populate()
            else:
                self.models, self.queue, self.logs = models, queue, logs
            if changed:
                self.fill_side()
            key = (c["trials"], c["replays"], c["errors"])
            if self.worker is None and key != self.loaded:
                self.loading = key
                self.worker = Scan(self.root, self.cache, self.metrics)
                self.worker.signals.ready.connect(self.early)
                self.worker.signals.done.connect(self.receive)
                self.pool.start(self.worker)
        except b.DATA_ERRORS as exc:
            self.mode.setText("READ ERROR")
            self.phase.setText(str(exc))
            self.pause.setEnabled(False)

    def early(self, items):
        self.items = items
        if self.page in ("studies", "watch"):
            self.populate()

    def receive(self, result):
        self.worker = None
        if isinstance(result, str):
            self.phase.setText(result)
            return
        self.items, self.picks = result
        self.loaded = self.loading
        if self.page in ("studies", "watch"):
            self.populate()

    def change_view(self, *_):
        for i, w in enumerate(self.choices):
            with QSignalBlocker(w):
                w.setChecked(i == self.view.currentIndex())
        self.grid.setSortingEnabled(False)
        self.grid.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
        self.populate()

    def show_page(self, key):
        for i, w in enumerate(self.choices):
            w.setVisible(key in ("models", "studies", "watch"))
            with QSignalBlocker(w):
                w.setChecked(i == self.view.currentIndex())
        self.page = key
        for k, w in self.nav.items():
            with QSignalBlocker(w):
                w.setChecked(k == key)
        with QSignalBlocker(self.search), QSignalBlocker(self.filter):
            self.search.clear()
            self.filter.clear()
            self.filter.addItems(
                {
                    "models": [
                        "All horizons",
                        "1 session",
                        "5 sessions",
                        "20 sessions",
                        "Beats both at 5 bp",
                    ],
                    "studies": [
                        "All trials",
                        "Shortlist",
                        "Positive at 5 bp",
                        "Failed / interrupted",
                        "No replay",
                        "Co-movement",
                        "Economics",
                    ],
                    "queue": ["All feeds", "Daily", "Intraday", "Feed errors"],
                }.get(key, [])
            )
            self.filter.setVisible(self.filter.count() > 0)
        self.search.setPlaceholderText(
            {
                "models": "Feed or model   ⌘F",
                "studies": "Ticker, trial, family, market   ⌘F",
            }.get(key, "Search   ⌘F")
        )
        self.context.setText(
            {
                "models": "REPLAY   5 bp   Delay 1",
                "studies": "REPLAY   5 bp   Delay 1",
                "watch": "Saved trials  /  5 bp",
                "queue": "Next eligible feed first",
                "future": "Registered windows",
                "log": "Latest 300 events  /  UTC",
            }[key]
        )
        self.foot.setText("↑↓ Inspect    / Search    ⌘⇧C Copy    ? Methods")
        self.search.setPlaceholderText(
            "Ticker or model    /" if key == "models" else "Find in table    /"
        )
        self.current = None
        self.grid.setSortingEnabled(False)
        self.grid.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
        self.populate()
        self.grid.setFocus()

    def populate(self, *_):
        import statistics

        page = self.page
        terms = self.search.text().lower().split()
        f = self.filter.currentIndex()
        rows = []

        def add(r, values, key, more=""):
            text = (" ".join(map(str, values)) + " " + more).lower()
            if all(t in text for t in terms):
                rows.append((values, r, key))

        perc = set()
        if page == "models":
            heads = [
                "FEED",
                "HOLD",
                "DEV CHOICE",
                "DEV",
                "NET",
                "REV",
                "MOM",
                "DD",
                "+1",
                "10 BP",
                "20 BP",
                "BLOCKS +",
                "PERIODS",
                "END",
            ]
            perc = set(range(3, 11))
            stretch = 2
            for r in self.models:
                h = r["horizon"]
                plan = r["plan"]
                out = r["result"]
                if 1 <= f <= 3 and h != mt.HORIZONS[f - 1]:
                    continue
                if f == 4 and (
                    not out or out["model"] <= max(0, out["reversal"], out["momentum"])
                ):
                    continue
                m = plan.get("model", {}).get("name")
                costs = out.get("costs", {})
                add(
                    r,
                    [
                        r["feed"].split()[0].upper(),
                        h,
                        m or ("ERROR" if r["problem"] else "PENDING"),
                        statistics.median(plan["folds"][m]) if m else None,
                        *[
                            out.get(k)
                            for k in (
                                "model",
                                "reversal",
                                "momentum",
                                "drawdown",
                                "delayed",
                            )
                        ],
                        costs.get("10"),
                        costs.get("20"),
                        str(sum(v > 0 for v in out["blocks"])) + "/4" if out else "—",
                        out.get("periods"),
                        out.get("end"),
                    ],
                    (r["feed"], h),
                    " ".join(plan.get("names", [])),
                )
        elif page in ("studies", "watch"):
            heads = [
                "ID",
                "FEED",
                "INPUTS",
                "OBJECTIVE",
                "FEATURE",
                "NET",
                "REV",
                "+1",
                "SCREEN",
                "RISK",
                "GRADE",
            ]
            stretch = 2
            perc = {5, 6, 7}
            for r in self.picks if f == 1 else self.items:
                if page == "watch" and r["id"] not in self.saved:
                    continue
                if f == 2 and (r["net"] or 0) <= 0:
                    continue
                if f == 3 and r["phase"] not in ("failed", "interrupted"):
                    continue
                if f == 4 and r["net"] is not None:
                    continue
                if f in (5, 6) and r["objective"] != (
                    "structure" if f == 5 else "economics"
                ):
                    continue
                add(
                    r,
                    [
                        r["id"],
                        r["feed"],
                        " ".join(t[0] for t in r["terms"]),
                        r["objective"],
                        r["family"],
                        r["net"],
                        r["benchmark"],
                        r["delayed"],
                        r.get("qualified"),
                        r.get("risk") or r["phase"],
                        r.get("grade"),
                    ],
                    r["id"],
                    f"#{r['id']} {r['outcome']}",
                )
        elif page == "queue":
            heads = [
                "FEED",
                "DATA THROUGH",
                "TRIALS",
                "TESTS",
                "FAMILIES",
                "DEV WINS",
                "FAILURES",
                "NEXT OBJECTIVE",
                "FEED STATUS",
            ]
            stretch = 8
            for r in self.queue:
                daily = r["name"].endswith(" 1d")
                if (
                    f == 1
                    and not daily
                    or f == 2
                    and daily
                    or f == 3
                    and not r["error"]
                ):
                    continue
                add(
                    r,
                    [
                        r["name"],
                        r["end"],
                        r["trials"],
                        r["tests"],
                        r["families"],
                        r["wins"],
                        r["failures"],
                        "economics" if r["trials"] % 2 else "structure",
                        r["error"] or ("indexed" if r["sha"] else "awaiting data"),
                    ],
                    r["name"],
                )
        elif page == "future":
            heads = ["ID", "MARKET", "TYPE", "START", "END", "STATUS"]
            stretch = 1
            for r in self.snapshot["plans"] if self.snapshot else []:
                add(
                    r,
                    [r[k] for k in ("id", "feed", "kind", "start", "end", "status")],
                    (r["id"], r["kind"]),
                )
        else:
            heads = ["ID", "UTC", "EVENT"]
            stretch = 2
            for r in self.logs:
                add(r, [r["id"], r["at"], r["message"]], r["id"])
        if page in ("models", "studies", "watch"):
            self.context.setText(
                "Calculating metrics…"
                if page != "models" and self.worker
                else "5 bp   /   Delay 1   /   Historical"
            )
            if self.view.currentIndex() != 2:
                prefix = (
                    ["Market", "Hold", "Model"]
                    if page == "models"
                    else ["ID", "Feed", "Inputs"]
                )
                years = sorted(
                    {
                        year
                        for _, r, _ in rows
                        for year in r.get("stats", {}).get("years", {})
                    }
                )
                if self.view.currentIndex() == 0:
                    heads = prefix + [
                        "CAGR",
                        "Sharpe",
                        "Sortino",
                        "Calmar",
                        "Max DD",
                        "Vol (ann.)",
                        "Total",
                    ]
                    perc = {3, 7, 8, 9}
                    if page != "models":
                        heads += ["Days"]

                    def report_row(values, r):
                        stats = r.get("stats", {})
                        total = (
                            r["result"].get("model") if page == "models" else r["net"]
                        )
                        extra = [] if page == "models" else [stats.get("days")]
                        return (
                            values[:3]
                            + [
                                stats.get(k)
                                for k in (
                                    "cagr",
                                    "sharpe",
                                    "sortino",
                                    "calmar",
                                    "drawdown",
                                    "vol",
                                )
                            ]
                            + [total]
                            + extra
                        )
                else:
                    heads = prefix + ["CAGR", "Sharpe", *years, "Total"]
                    perc = {3, *range(5, len(heads))}

                    def report_row(values, r):
                        stats = r.get("stats", {})
                        return (
                            values[:3]
                            + [stats.get("cagr"), stats.get("sharpe")]
                            + [
                                stats.get("years", {}).get(y, {}).get("total")
                                for y in years
                            ]
                            + [stats.get("total")]
                        )

                rows = [(report_row(values, r), r, key) for values, r, key in rows]
        self.summarize(rows)
        self.rows.setText(f"{len(rows)} rows")
        t = self.grid
        oldpos = t.verticalScrollBar().value() if self.current is not None else 0
        with QSignalBlocker(t):
            t.setUpdatesEnabled(False)
            t.setSortingEnabled(False)
            t.clearContents()
            t.setColumnCount(len(heads))
            t.setHorizontalHeaderLabels([x.upper() for x in heads])
            for j in range(len(heads)):
                if j in perc or heads[j] in (
                    "Sharpe",
                    "Sortino",
                    "Calmar",
                    "Hold",
                    "Days",
                    "ID",
                ):
                    t.horizontalHeaderItem(j).setTextAlignment(
                        Qt.AlignRight | Qt.AlignVCenter
                    )
            t.setRowCount(len(rows))
            self.shown = []
            for i, (values, r, key) in enumerate(rows):
                self.shown.append((r, key))
                for j, value in enumerate(values):
                    cell = Cell(value, j in perc, heads[j] == "Vol (ann.)", self.colors)
                    if heads[j].isdigit() and heads[j] in r.get("stats", {}).get(
                        "years", {}
                    ):
                        stats = r["stats"]["years"][heads[j]]
                        if stats["partial"]:
                            cell.setText(cell.text() + "*")
                        cell.setToolTip(f"{stats['start']} to {stats['end']}")
                    if j == 0:
                        cell.setData(Qt.UserRole, i)
                        cell.setForeground(QColor(self.colors["text"]))
                    t.setItem(i, j, cell)
            header = t.horizontalHeader()
            header.setSectionResizeMode(W.QHeaderView.Interactive)
            header.setMinimumSectionSize(44)
            t.resizeColumnsToContents()
            for j in range(len(heads)):
                t.setColumnWidth(j, min(340, t.columnWidth(j) + 4))
            self.stretch = stretch
            self.natural = t.columnWidth(stretch)
            self.fit_grid()
            if (
                page == "models"
                and self.view.currentIndex() != 2
                and header.sortIndicatorSection() < 0
            ):
                header.setSortIndicator(4, Qt.DescendingOrder)
            t.setSortingEnabled(True)
            row = next(
                (
                    i
                    for i in range(len(rows))
                    if self.shown[t.item(i, 0).data(Qt.UserRole)][1] == self.current
                ),
                0,
            )
            if rows:
                t.setCurrentCell(row, 0)
            t.verticalScrollBar().setValue(oldpos)
            t.setUpdatesEnabled(True)
        QTimer.singleShot(0, self.fit_grid)
        self.pick(row if rows else -1)
        if rows:
            self.grid.scrollToItem(self.grid.item(row, 0))

    def fit_annual(self):
        t = self.annual
        mins = [62, 78, 84, 63, 61, 64, 77, 78, 51]
        spare = max(0, t.viewport().width() - sum(mins) - 6)
        for j, w in enumerate(mins):
            t.setColumnWidth(j, w + spare // len(mins))

    def fit_grid(self):
        self.fit_annual()
        if not hasattr(self, "stretch"):
            return
        t = self.grid
        j = self.stretch
        available = t.viewport().width() - sum(
            t.columnWidth(k) for k in range(t.columnCount()) if k != j
        )
        # Keep key return and risk columns in view before long symbol lists.
        minimum = 108 if self.page in ("studies", "watch") else self.natural
        t.setColumnWidth(j, max(minimum, available))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "ticket"):
            self.sidebar.setVisible(self.width() >= 1130)
            self.identity.setVisible(self.width() >= 1130)
            self.ticket.setFixedWidth(318 if self.width() >= 1300 else 277)
            self.context.setVisible(self.width() >= 1020)
            self.overview.setVisible(
                self.height() >= 660 and self.page in ("models", "studies", "watch")
            )
            self.newstudy.setVisible(self.width() >= 1040)
            self.stats.setVisible(self.width() >= 1130)
            self.command.setFixedWidth(248 if self.width() >= 960 else 177)
            self.legend.setVisible(self.width() >= 1000)
        QTimer.singleShot(0, self.fit_grid)

    def pick(self, i, *_):
        self.selected = None
        self.data = None
        self.gate = {}
        self.current = None
        self.report_stats = None
        self.show_ticket(None)
        self.sync_side()
        self.left.setVisible(False)
        trial = self.page in ("studies", "watch")
        for button in (self.save, self.stress):
            button.setVisible(trial and i >= 0)
        self.details.setVisible((trial or self.page == "models") and i >= 0)
        if i < 0 or not self.grid.item(i, 0):
            self.title.setText("NO ROW SELECTED")
            self.notes.setPlainText(
                "Select SAVE on a trial in F2 to compare it here."
                if self.page == "watch"
                else "Reading trials…"
                if self.page == "studies" and not self.loaded
                else "No matching records."
            )
            return
        r, self.current = self.shown[self.grid.item(i, 0).data(Qt.UserRole)]
        self.selected = r
        self.sync_side()
        self.ticket.verticalScrollBar().setValue(0)
        try:
            if trial:
                self.title.setText(
                    f"#{r['id']}  {r['objective'].upper()}  /  {r['phase'].upper()}"
                )
                self.details.setText("RECORD")
                self.save.setText("UNSAVE" if r["id"] in self.saved else "SAVE")
                self.stress.setEnabled(False)
                parts = [
                    b.question(r),
                    b.verdict(r),
                    "",
                    f"Development    {r.get('lesson') or 'pending'}",
                    f"Portfolio      {r['outcome']}",
                    f"Tests          {r.get('attempted')} run   {r.get('eligible')} eligible   {r.get('submitted')} submitted",
                    "",
                ]
                parts.extend(f"{s:<10} {op:<14} {n:>3} bars" for s, op, n in r["terms"])
                self.notes.setPlainText("\n".join(parts))
                if r["net"] is None:
                    return
                with closing(engine.connect(self.root, read=True)) as db:
                    self.data = b.inputs(db, r["id"])
                self.gate = self.cache.get(r["id"]) or b.challenge(self.data)
                self.stress.setEnabled(bool(self.gate.get("starts")))
                pick = self.data[3]
                self.name.setText(
                    f"#{r['id']}  {pick['policy'].upper()} / {pick['hold']} BARS"
                )
                if "starts" in self.gate:
                    self.notes.appendPlainText(
                        f"\n5 bp starts    {self.gate['wins']}/{len(self.gate['starts'])} beat reversal   worst {pct(self.gate['worst'])}"
                    )
            elif self.page == "models":
                plan = r["plan"]
                o = r["result"]
                self.title.setText(f"VALIDATION   /   {r['horizon']} SESSION HOLD")
                self.details.setText("PLAN")
                if not o:
                    self.notes.setPlainText(r["problem"] or "Pending replay")
                    return
                with closing(engine.connect(self.root, read=True)) as db:
                    self.data = engine.source(db, r["sha"])
                choice = plan["model"]["name"]
                self.name.setText(f"{r['feed'].upper()}  /  {choice.upper()}")
                check = mt.forecast_check(self.data, plan)
                correlation = f"{check['ic']:+.3f}" if check["ic"] is not None else "—"
                starts = mt.starts(self.data, plan)
                self.gate = {"starts": starts}
                self.stress.setVisible(len(starts) > 1)
                self.stress.setEnabled(True)
                parts = ["Fold returns at 5 bp"]
                for m in mt.MODELS:
                    parts.append(("› " if m == choice else "  ") + m)
                    parts.append("  " + "   ".join(pct(x) for x in plan["folds"][m]))
                parts += [
                    "",
                    f"Fit through   {plan['train_end']}",
                    f"Forecast IC   {correlation}",
                    f"MSE gain      {pct(check['mse_gain'])}",
                ]
                if sum(v > 0 for v in plan["folds"][choice]) < 2:
                    parts.append("Nonpositive development median")
                self.notes.setPlainText("\n".join(parts))
            elif self.page == "queue":
                self.title.setText(r["name"].upper() + "  /  COVERAGE")
                with closing(engine.connect(self.root, read=True)) as db:
                    counts = db.execute(
                        """select family,count(*) n,sum(win) wins,sum(attempted) tests from trials where feed=? group by family order by n desc""",
                        (r["name"],),
                    ).fetchall()
                self.notes.setPlainText(
                    " ".join(engine.FEEDS[r["name"]]["symbols"])
                    + "\n\nFAMILY          TRIALS   DEV WINS    TESTS\n"
                    + "\n".join(
                        f"{z[0]:<16}{z[1]:>6} {z[2] or 0:>10} {z[3] or 0:>8}"
                        for z in counts
                    )
                    + "\n\n"
                    + (r["error"] or "Enter opens the feed's trials.")
                )
                return
            elif self.page == "future":
                self.title.setText("FORWARD TEST")
                self.notes.setPlainText(
                    f"{r['kind']} {r['id']}   {r['feed']}   {r['status']}\n{r['start']} to {r['end']}\n\nThese tests use previously registered rules. The new historical model comparisons are separate."
                )
                return
            else:
                self.title.setText(r["at"])
                self.notes.setPlainText(r["message"])
                return
            if r.get("metric_error"):
                self.notes.appendPlainText(r["metric_error"])
            self.left.setVisible(True)
            self.redraw()
        except b.DATA_ERRORS as exc:
            self.data = None
            self.notes.appendPlainText(f"Source unavailable · {exc}")

    def redraw(self, *_):
        if self.data is None:
            return
        cost = self.cost.currentData()
        delay = self.delay.currentData()
        control = self.base.currentText().lower()
        try:
            if self.page == "models":
                d = perf.model(self.data, self.selected["plan"], cost, delay, control)
            else:
                d = perf.trial(self.data, cost, delay, control)
            self.show_ticket(d)
            self.report_stats = d
            bench = d["benchmark"]
            t = self.annual
            heads = [
                "Year",
                "Return",
                self.base.currentText(),
                "Δ pp",
                "Sharpe",
                "Sortino",
                "Max DD",
                "Vol (ann.)",
                "Days",
            ]
            t.setColumnCount(len(heads))
            t.setHorizontalHeaderLabels([x.upper() for x in heads])
            t.setRowCount(len(d["years"]) + 1)

            def insert(i, name, r, c):
                values = [
                    name,
                    r["total"],
                    c["total"],
                    (r["total"] - c["total"]) * 100,
                    r["sharpe"],
                    r["sortino"],
                    r["drawdown"],
                    r["vol"],
                    r["days"],
                ]
                for j, v in enumerate(values):
                    cell = Cell(v, j in (1, 2, 6, 7), j == 7, self.colors)
                    if j in (1, 2):
                        cell.setToolTip(f"{r['start']} to {r['end']}")
                    if i == 0:
                        cell.setBackground(QColor(self.colors["panel2"]))
                        font = cell.font()
                        font.setBold(True)
                        cell.setFont(font)
                    t.setItem(i, j, cell)

            insert(0, "Total", d, bench)
            for i, (year, r) in enumerate(d["years"].items(), 1):
                insert(i, year + ("*" if r["partial"] else ""), r, bench["years"][year])
            t.horizontalHeader().setMinimumSectionSize(55)
            t.horizontalHeader().setSectionResizeMode(W.QHeaderView.Interactive)
            self.fit_annual()
            t.scrollToTop()
            calmar = f"{d['calmar']:.2f}" if d["calmar"] is not None else "—"
            self.legend.setText(
                f"{d['start']} — {d['end']}     CAGR  {pct(d['cagr'])}     {self.base.currentText()} CAGR  {pct(bench['cagr'])}     Calmar  {calmar}     * Partial year"
            )
        except b.DATA_ERRORS as exc:
            self.show_ticket(None)
            self.report_stats = None
            self.annual.setRowCount(0)
            self.legend.setText(str(exc))

    def activate(self, *_):
        if not self.selected:
            return
        if self.page == "queue":
            feed = self.selected["name"]
            self.show_page("studies")
            self.search.setText(feed)
        elif self.page in ("models", "studies", "watch"):
            self.evidence()

    def pin(self):
        if not self.selected:
            return
        i = self.selected["id"]
        self.saved.symmetric_difference_update({i})
        self.settings.setValue("pins", json.dumps(sorted(self.saved)))
        self.save.setText("UNSAVE" if i in self.saved else "SAVE")
        if self.page == "watch":
            self.populate()

    def offsets(self):
        if self.page == "models":
            lines = ["Start   Model 5     Rev 5     Mom 5   Model 10   Model 20"]
            for w in self.gate["starts"]:
                lines.append(
                    f"{w['offset']:>4}"
                    + "".join(
                        f"{pct(w[k]):>10}"
                        for k in ("model", "reversal", "momentum", "10", "20")
                    )
                )
            self.report(
                "Starting offsets · overlapping historical windows", "\n".join(lines)
            )
            return
        lines = ["Start    Rule 5    Rev 5    Rule 10   Rule 20"]
        for w in self.gate.get("starts", []):
            lines.append(
                f"{w['offset']:>4}   {pct(w['rule']):>8} {pct(w['reversal']):>8} {pct(w.get('10')):>9} {pct(w.get('20')):>9}"
            )
        self.report("Rebalance offsets · normal timing", "\n".join(lines))

    def copy_table(self):
        t = self.grid
        lines = [
            "\t".join(t.horizontalHeaderItem(j).text() for j in range(t.columnCount()))
        ]
        lines.extend(
            "\t".join(t.item(i, j).text() for j in range(t.columnCount()))
            for i in range(t.rowCount())
        )
        W.QApplication.clipboard().setText("\n".join(lines))
        self.rows.setText(f"{t.rowCount()} COPIED")

    def report(self, name, text):
        win = W.QDialog(self)
        win.resize(720, 530)
        win.setWindowTitle(name)
        layout = W.QVBoxLayout(win)
        field = W.QPlainTextEdit(text)
        field.setReadOnly(True)
        field.setFont(QFont("Menlo", 12))
        layout.addWidget(field)
        layout.addWidget(btn("Close", win.accept))
        win.exec()

    def help(self):
        self.report(
            "Methods",
            """F1  DAILY MODEL TESTS
Predict each instrument’s return relative to the feed average over 1, 5 or 20 sessions. Signals use 60 sessions of trailing data. Enter one close after the signal. Long and short weights sum to zero with unit gross exposure when forecasts differ.

Fit on the earlier half. Compare ridge regression, pairwise interactions and boosted decision stumps in three expanding chronological folds. Exclude labels crossing a fold boundary. Refit the highest median net performer before opening the later half. The chosen model can still lose money.

PERFORMANCE
CAGR uses compounded growth over elapsed calendar days (365.2425 per year). Hidden for less than one year. Calendar returns compound daily net returns within each year. * marks boundary years where full coverage is uncertain. Δ pp is the difference from the benchmark in percentage points.
Sharpe uses daily mean divided by sample standard deviation times √252. Sortino uses the root mean square of negative daily returns including zero for all other days. Both assume a zero risk-free rate and target. Volatility uses daily sample standard deviation times √252. Fewer than 63 daily observations or a zero denominator leave ratios blank.
Max DD is the largest peak-to-trough decline at daily closes, reset at January 1 for individual years. Calmar equals CAGR divided by absolute full-period maximum drawdown.

NET    Cumulative return after 5 bp per unit of turnover.
REV    Fade the trailing five-session return.
MOM    Follow the trailing five-session return.
DD     Maximum decline from an earlier equity peak.
+1     Execute one extra session later.
BLOCKS Four equal parts of replay history.
PERIODS Complete holding windows.
IC     Average correlation across instruments between forecasts and realized relative log returns on rebalance dates. Drops dates without variation.
MSE gain   Reduction in mean squared forecast error versus predicting zero relative return. Negative means the model increased error.
STARTS   Shift the first rebalance across the holding period. These paths share observations and use the same model.

The controls have matching execution and cost assumptions. The lower table uses the selected cost, delay and benchmark. The upper table keeps the saved baseline. All results use historical data. These windows overlap across tests. They do not demonstrate independent replication, execution quality or profitability.

F2  AUTOMATIC TRIALS
Trials test event relationships and four-instrument portfolios. Reversal and momentum controls use the last bar’s return sign. SCREEN counts qualifying event descriptions.

"""
            + b.RULE,
        )

    def toggle(self):
        if not self.snapshot:
            return
        try:
            with closing(engine.connect(self.root)) as db:
                value = not self.snapshot["service"]["paused"]
                db.execute("UPDATE daemon SET paused=?", (int(value),))
                engine.note(db, "Pause requested" if value else "Resume requested")
        except b.DATA_ERRORS as exc:
            W.QMessageBox.warning(self, "Search control unavailable", str(exc))
        self.refresh()

    def evidence(self):
        if self.page == "models":
            r = self.selected
            self.report(
                f"Frozen model · {r['feed']} · {r['horizon']} sessions",
                "Inputs in order\n"
                + "\n".join(f"{i:>2}   {name}" for i, name in enumerate(mt.FEATURES))
                + "\n\nInteraction terms follow the main effects in upper triangle order.\nStump rows show feature index, threshold, low and high prediction.\n\n"
                + json.dumps(r, indent=2),
            )
            return
        from . import research_records
        from .discovery_view import describe

        item = self.selected
        window = W.QDialog(self)
        window.setWindowTitle(f"Experiment #{item['id']}")
        window.resize(720, 610)
        layout = W.QVBoxLayout(window)
        title = label(b.question(item), "heading", True)
        layout.addWidget(title)
        layout.addWidget(label(b.verdict(item), "", True))
        tabs = W.QTabWidget()
        notes = W.QTextEdit()
        notes.setReadOnly(True)
        lines = ["How the rule was built", ""]
        for symbol, op, length in item["terms"]:
            lines.append(f"{symbol}   ·   {length} bars   ·   {b.explore.FORMULAS[op]}")
        lines.extend(
            [
                "",
                "What happened",
                b.verdict(item),
                "",
                "Portfolio check at 5 bp",
                item["outcome"],
                "",
                "What to check next",
            ]
        )
        if self.gate.get("status") == "schedule fragile":
            lines.append(
                "Compare each rebalance start. The original schedule may have favored this result."
            )
        elif self.gate.get("median20", 0) < 0:
            lines.append(
                "Check actual spreads and execution costs. Higher fees erased the median return."
            )
        elif item["objective"] == "structure":
            lines.append(
                "Check whether the relationship persists in later bars and after time shuffling."
            )
        else:
            lines.append(
                "Freeze this rule and evaluate it on fresh observations before drawing conclusions."
            )
        notes.setPlainText("\n".join(lines))
        tabs.addTab(notes, "Explanation")
        text = W.QTextEdit()
        text.setReadOnly(True)
        try:
            with closing(engine.connect(self.root, read=True)) as db:
                record = research_records.evidence(db, item["id"])
            text.setPlainText(describe(record))
        except b.DATA_ERRORS as exc:
            text.setPlainText(f"Could not load the technical record. {exc}")
        tabs.addTab(text, "Technical record")
        layout.addWidget(tabs)
        layout.addLayout(
            line(
                btn(
                    "Copy visible report",
                    lambda: W.QApplication.clipboard().setText(
                        tabs.currentWidget().toPlainText()
                    ),
                ),
                None,
                btn("Done", window.accept),
            )
        )
        window.exec()

    def tools(self):
        if not self.manual:
            self.manual = Workstation()
            self.manual.timer.setInterval(1000)
            self.manual.timer.stop()
            self.manual.setWindowTitle("Study library")
        return self.manual

    def open_library(self):
        w = self.tools()
        w.refresh()
        w.timer.start()
        w.show()
        w.raise_()
        w.activateWindow()

    def create(self):
        from .desktop import Setup

        dialog = Setup(self)
        if dialog.exec():
            self.open_library()
            self.manual.start(dialog.jobs, dialog.cadence.currentData())

    def forecasts(self):
        if self.tools().run_id:
            self.manual.open_lab()
        else:
            W.QMessageBox.information(
                self,
                "Forecast lab",
                "Select a saved study first, then choose Forecast lab.",
            )

    def engine_details(self):
        self.tools().open_discovery()

    def cross(self):
        self.engine_details()
        if not self.manual.research.cross.isChecked():
            self.manual.research.cross.click()

    def retirement(self):
        from .retirement_view import Retirement

        if not hasattr(self, "pension"):
            self.pension = Retirement(self, self.root)
        self.pension.show()
        self.pension.raise_()
        self.pension.activateWindow()

    def end_scan(self):
        if self.worker:
            self.worker.cancelled.set()
            self.pool.waitForDone()

    def closeEvent(self, e):
        self.end_scan()
        self.settings.setValue("tenorRows", self.split.saveState())
        self.timer.stop()
        if self.manual:
            self.manual.close()
        super().closeEvent(e)
