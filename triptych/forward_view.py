"""Request and review a complete panel of predictions before the target bar opens."""

import sys

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHeaderView

from . import forward, markets
from .desktop import label, row, button, table, populate


class ForwardWindow(QDialog):
    def __init__(self, parent, folder):
        super().__init__(parent)
        self.folder = folder
        self.proc = None
        self.setWindowTitle("Forward tests   /   " + folder.name)
        self.resize(1040, 660)
        opts, _ = forward.config(folder)
        layout = QVBoxLayout(self)
        self.clock = label("")
        self.issue = button("Record future bar", lambda: self.run(False), True)
        self.score = button("Score due tests", lambda: self.run(True))
        layout.addLayout(
            row(
                label(opts["provider"].upper() + "  /  " + opts["interval"]),
                None,
                self.clock,
                self.score,
                self.issue,
            )
        )
        note = label(
            "Chronos-3 Base  /  Each request uses provider quota for all symbols. Record a forecast for the third bar after the last finalized close. Score after the one-minute buffer. No orders or recurring downloads."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.receipts = table(
            [
                "TARGET START · UTC",
                "ISSUED · UTC",
                "SCORE AFTER · UTC",
                "STATE",
                "EVENTS",
            ]
        )
        self.receipts.currentCellChanged.connect(self.inspect)
        layout.addWidget(self.receipts, 2)
        self.caption = label("", "section")
        layout.addWidget(self.caption)
        self.grid = table(
            [
                "SYMBOL",
                "EVENT",
                "CHRONOS",
                "ROLL 128",
                "DECAY 12",
                "OBSERVED",
                "BARRIER",
                "LOSS · ML",
                "ROLL",
                "DECAY",
            ]
        )
        self.grid.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents
        )
        self.grid.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        layout.addWidget(self.grid, 3)
        self.message = label("")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addWidget(
            label(
                "Probabilities at issue. Loss is squared error per event. A single bar cannot establish predictive skill. Local clock and files are trusted."
            )
        )
        self.entries = []
        self.reload()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.tick()

    def tick(self):
        now = markets.now()
        self.clock.setText(f"{now:%H:%M:%S} UTC")
        if (
            self.isVisible()
            and not self.proc
            and any(
                (item["status"] == "pending" and item["due"] <= markets.stamp(now))
                or (
                    item["status"] == "due"
                    and (
                        forward.root(self.folder) / item["id"] / "outcome.json"
                    ).exists()
                )
                for item in self.entries
            )
        ):
            self.reload()

    def reload(self):
        self.entries = forward.history(self.folder)
        self.receipts.blockSignals(True)
        populate(
            self.receipts,
            [
                [
                    e.get("target", e["id"]),
                    e.get("issued", "—")[:19],
                    e.get("due", "—"),
                    e["status"],
                    len(e.get("forecasts", [])),
                ]
                for e in self.entries
            ],
        )
        self.receipts.blockSignals(False)
        self.issue.setEnabled(True)
        self.score.setEnabled(any(e["status"] == "due" for e in self.entries))
        if self.entries:
            self.receipts.setCurrentCell(0, 0)
            self.inspect(0)
        else:
            self.caption.setText(
                "No receipts yet. A request logs every series together."
            )

    def inspect(self, index, *_):
        if not 0 <= index < len(self.entries):
            return
        entry = self.entries[index]
        rows = []
        names = ["Chronos-3", "rolling 128", "decay 12"]
        for i, r in enumerate(entry.get("forecasts", [])):
            obs = entry["observed"][i] if "observed" in entry else None
            rows.append(
                [
                    r["symbol"],
                    "up" if r["goal"] == "direction" else "size",
                    *(f"{r['probabilities'][k]:.1%}" for k in names),
                    ("yes" if obs["event"] else "no") if obs else "—",
                    f">{r['threshold']:.5%}" if r["goal"] == "magnitude" else ">0",
                    *(f"{obs['loss'][k]:.4f}" if obs else "—" for k in names),
                ]
            )
        populate(self.grid, rows)
        self.caption.setText(
            entry.get("error")
            or f"{entry['status'].upper()}    /    {entry.get('target', entry['id'])}    /    CHRONOS VS TWO ROLLING FREQUENCIES"
        )

    def run(self, score):
        if self.proc:
            return
        self.issue.setEnabled(False)
        self.score.setEnabled(False)
        proc = self.proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)

        def output():
            lines = (
                bytes(proc.readAllStandardOutput())
                .decode(errors="replace")
                .strip()
                .splitlines()
            )
            if lines:
                self.message.setText(lines[-1][:360])

        def finish(code, *_):
            output()
            if code:
                self.message.setText("Failed · " + self.message.text())
            proc.deleteLater()
            self.proc = None
            self.reload()

        proc.readyReadStandardOutput.connect(output)
        proc.finished.connect(finish)
        proc.errorOccurred.connect(
            lambda e: finish(1) if e == QProcess.FailedToStart else None
        )
        proc.start(
            sys.executable,
            ["-I", "-u", "-m", "triptych.forward", str(self.folder)]
            + (["--score"] if score else []),
        )
