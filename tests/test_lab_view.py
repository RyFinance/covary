"""Exercise the native UI in an offscreen child, independent of a real run library."""

import os
import subprocess
import sys


def test_forecast_controls(tmp_path):
    script = """
from pathlib import Path
import sys
import numpy as np
from PySide6.QtWidgets import QApplication, QLineEdit, QTableWidget
from PySide6.QtCore import QTimer
from triptych import challenge,lab
from triptych.desktop import Workstation,STYLE,jobs
from triptych.panel import Input,digest
from triptych.run import run
from experiments.forecast_bench import fixture
folder=Path(sys.argv[1])/"offline"
jobs.ROOT=folder.parent
database=jobs.database
jobs.database=lambda:database(folder.parent)
panel=fixture(8000,"xor")
raw=("date,A,B,C,D\\n"+"".join(t+","+",".join(map(str,r))+"\\n" for t,r in zip(panel.times,panel.values))).encode()
run(Input(raw,"returns","simulation",dict(title="Fixture",source="simulated",sha256=digest(raw))),folder,lambda s:None)
def fake(context,dst,progress):
    np.savez(dst/"predictions.npz",q=np.zeros((*context.shape[:2],99)),device="fixture",torch="",transformers="",chronos="")
challenge.infer=fake
challenge.compare(folder)
app=QApplication([])
app.setStyleSheet(STYLE)
w=Workstation()
w.show()
w.select(None,folder.name)
w.lab_button.click()
labwin=w.lab_windows[folder.name]
app.processEvents()
assert labwin.forward.isHidden() and labwin.grid.rowCount()==8
assert labwin.against.count()==5
labwin.grid.setCurrentCell(1,0)
assert sum(b["n"] for b in labwin.cal.bins)==1024
labwin.mode.setCurrentIndex(0)
assert labwin.grid.rowCount()==16 and labwin.against.count()==2
assert labwin.panels==1 and "SIMULATION" in labwin.caption.text()
data=[]
def filter_rows():
    d=app.activeModalWidget()
    query=d.findChild(QLineEdit)
    grid=d.findChild(QTableWidget)
    query.setText("Chronos magnitude")
    data.append(sum(not grid.isRowHidden(i) for i in range(grid.rowCount())))
    d.accept()
QTimer.singleShot(30,filter_rows)
labwin.audit()
assert data==[4]
labwin.close()
w.close()
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        check=True,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
        timeout=45,
    )
