"""Render Covary's three panels at each macOS icon scale."""
import subprocess

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter


def build_icon(work, destination):
    icons = work / "Covary.iconset"
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            width = size * scale
            image = QImage(width, width, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(width / 1024, width / 1024)
            painter.setPen(Qt.PenStyle.NoPen)
            bg = QLinearGradient(150, 70, 850, 950)
            bg.setColorAt(0, QColor("#223951"))
            bg.setColorAt(1, QColor("#060d1b"))
            painter.setBrush(bg)
            painter.drawRoundedRect(QRectF(96, 96, 832, 832), 192, 192)
            for x, top, color in [(255, 474, "#7297ff"), (451, 366, "#59dbd4"), (647, 258, "#c6ffad")]:
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(QRectF(x, top, 122, 752-top), 32, 32)
            painter.end()
            suffix = "@2x" if scale == 2 else ""
            if not image.save(str(icons / f"icon_{size}x{size}{suffix}.png")):
                raise RuntimeError("Could not write app icon")
    subprocess.run(["iconutil", "-c", "icns", str(icons), "-o", str(destination)], check=True)
