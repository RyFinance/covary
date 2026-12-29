"""Qt rendering of Tenor's shared shell, table and ticket tokens."""

DARK = {
    "bg": "#18181a",
    "panel": "#1f1f21",
    "panel2": "#252528",
    "raised": "#2b2b2e",
    "line": "#323236",
    "strong": "#3c3c41",
    "text": "#e4e4e7",
    "secondary": "#b4b4ba",
    "muted": "#7d7d85",
    "up": "#3fbf7f",
    "down": "#ef5b5b",
    "accent": "#4f8cff",
    "amber": "#e3b341",
    "selected": "#2d3445",
    "amberbg": "#363126",
}
LIGHT = {
    "bg": "#f1f1f3",
    "panel": "#ffffff",
    "panel2": "#f6f6f8",
    "raised": "#ebebee",
    "line": "#e2e2e6",
    "strong": "#d0d0d6",
    "text": "#17171a",
    "secondary": "#45454b",
    "muted": "#77777f",
    "up": "#12824b",
    "down": "#cc3030",
    "accent": "#2563eb",
    "amber": "#a16a00",
    "selected": "#e4ecfd",
    "amberbg": "#fcf6e8",
}


def stylesheet(colors):
    css = """
#desk, #desk QWidget {background:@panel; color:@text; border:0; border-radius:0; font:12px "Helvetica Neue";}
#desk QWidget#main, #desk QSplitter {background:@bg}
#desk QWidget#side {border-right:1px solid @line;}
#desk QScrollArea#ticket {border-left:1px solid @line;}
#desk QWidget#bar {border-bottom:1px solid @line;}
#desk QWidget#foot {border-top:1px solid @line;}
#desk QWidget#section {border:1px solid @line;border-radius:6px;}
#desk QWidget#group {border-bottom:1px solid @line;}
#desk QLabel {background:transparent;color:@text;}
#desk QLabel#brand {font:bold 14px "Helvetica Neue";}
#desk QLabel#flag {font:bold 11px "Helvetica Neue";letter-spacing:1.15px;}
#desk QLabel#key {font:bold 10px "Helvetica Neue";letter-spacing:1.1px;color:@muted;}
#desk QLabel#sub {color:@muted;font:11px "Menlo";}
#desk QLabel#muted {color:@muted;font:11px "Helvetica Neue";}
#desk QLabel#figure {font:bold 13px "Menlo";}
#desk QLabel#state {color:@up;font:11px "Menlo";}
#desk QLabel#prompt {color:@amber;font:bold 16px "Menlo";}
#desk QLabel#notice {color:@secondary;background:@amberbg;padding:7px 12px;border-top-left-radius:5px;border-top-right-radius:5px;}
#desk QLineEdit,#desk QComboBox,#desk QPushButton {padding:0 9px;min-height:22px;background:@panel2;color:@secondary;border:1px solid @strong;border-radius:5px;font:bold 10.5px "Helvetica Neue";letter-spacing:0.5px;}
#desk QLineEdit {font:12px "Menlo";padding:0 6px;border-color:@line;letter-spacing:0;selection-background-color:@selected;selection-color:@text;}
#desk QComboBox {font:11px "Menlo";padding:0 5px;letter-spacing:0;}
#desk QPushButton:hover,#desk QComboBox:hover {border-color:@muted;color:@text;}
#desk QLineEdit:focus,#desk QComboBox:focus,#desk QPushButton:focus {border-color:@accent;}
#desk QPushButton:disabled {color:@muted;}
#desk QPushButton#tab {padding:0 11px;font:bold 11px "Helvetica Neue";letter-spacing:1px;color:@muted;background:transparent;border:none;border-radius:0;border-bottom:2px solid transparent;min-height:41px;}
#desk QPushButton#tab:hover {color:@text;}
#desk QPushButton#tab:checked {color:@text;background:@panel2;border-bottom-color:@text;}
#desk QPushButton#choice {font:11px "Menlo";letter-spacing:0;background:transparent;border-color:transparent;color:@muted;padding:0 7px;}
#desk QPushButton#choice:checked {background:@raised;border-color:@strong;color:@text;}
#desk QPushButton#choice:hover {color:@text;}
#desk QTableWidget {font:11.5px "Menlo";background:@panel;outline:none;selection-background-color:@selected;selection-color:@text;}
#desk QTableWidget::item {border-bottom:1px solid @line;padding:0 7px;}
#desk QPushButton#watchgroup {border:0;background:transparent;color:@secondary;text-align:left;padding:0 10px;font:bold 10px "Helvetica Neue";letter-spacing:1.2px;min-height:28px;}
#desk QPushButton#market {border:none;border-radius:0;background:@panel;padding:0;}
#desk QPushButton#market:hover,#desk QPushButton#watchgroup:hover {background:@panel2;}
#desk QPushButton#market:checked {background:@selected;border-left:2px solid @accent;}
#desk QPushButton#market:focus,#desk QPushButton#watchgroup:focus {border-left:2px solid @accent;}
#desk QLabel#ticker {font:bold 11px "Menlo";}
#desk QLabel#marketval {font:11.5px "Menlo";}
#desk QTableWidget::item:hover {background:@panel2;}
#desk QTableWidget::item:selected {background:@selected;color:@text;}
#desk QHeaderView::section {font:bold 9.5px "Helvetica Neue";background:@panel2;color:@muted;letter-spacing:0.8px;padding:5px 6px;border:0;border-bottom:1px solid @line;}

#desk QSplitter::handle {background:@bg;height:9px;}
#desk QSplitter::handle:hover {background:@line;}
#desk QPlainTextEdit {font:11px "Menlo";color:@secondary;selection-background-color:@selected;padding:0;}
#desk QScrollBar:vertical {width:8px;background:@panel;}
#desk QScrollBar:horizontal {height:8px;background:@panel;}
#desk QScrollBar::handle {background:@strong;border-radius:4px;min-width:20px;min-height:20px;}
#desk QComboBox QAbstractItemView {background:@panel2;color:@text;selection-background-color:@selected;selection-color:@text;}
"""
    for key in sorted(colors, key=len, reverse=True):
        css = css.replace("@" + key, colors[key])
    return css
