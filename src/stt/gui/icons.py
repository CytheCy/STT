"""Palette-aware symbolic icons, retaining the desktop theme's silhouettes."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QStyle

# Small line-art fallbacks for installations without an icon theme.
PATHS = {
    "stt-vocabulary": "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20M5 9H9M15 9H19M5 13H9",
    "stt-review": "M5 3h14v9M5 3v18h6M8 8h8M8 12h5M13 18l3 3 6-7",
    "audio-input-microphone": "M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-4 0h8",
    "configure": "M2 7h5m5 0h10M2 17h10m5 0h5M7 5h5v4H7zM12 15h5v4h-5z",
    "document-new": "M13 21H5V3h9l5 5v4M14 3v5h5m-1 7v7m-3-3.5h6",
    "document-save": "M3 3h15l3 3v15H3zM7 3v6h9V3M7 21v-8h10v8",
    "document-save-as": "M10 21H3V3h14l4 4v2M7 3v6h9V3M13 21v-3l7-7 3 3-7 7z",
    "document-open": "M2 20V4h7l3 3h8v4M2 20l4-9h16l-4 9z",
    "edit-copy": "M8 7h12v14H8zM4 17V3h12",
    "edit-undo": "M4 9h10a6 6 0 0 1 0 12h-3M9 4L4 9l5 5",
    "edit-redo": "M20 9H10a6 6 0 0 0 0 12h3M15 4l5 5-5 5",
    "edit-find": "M17 10a7 7 0 1 1-14 0a7 7 0 0 1 14 0M15 15l6 6",
}


class Symbol(QIconEngine):
    def __init__(self, name, fallback, primary):
        super().__init__()
        self.name, self.fallback, self.primary = name, fallback, primary

    def clone(self):
        return Symbol(self.name, self.fallback, self.primary)

    def paint(self, painter, rect, mode, state):
        ratio = painter.device().devicePixelRatioF()
        painter.drawPixmap(rect, self.scaledPixmap(rect.size() * ratio, mode, state, ratio))

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):
        pal = QApplication.palette()
        color = pal.highlightedText().color() if self.primary else pal.buttonText().color()
        if mode == QIcon.Mode.Disabled:
            color = pal.buttonText().color()
            color.setAlphaF(0.48)
        pm = QPixmap(size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        theme = QIcon.fromTheme(self.name)
        if theme.isNull() and self.name in PATHS:
            svg = f'<svg viewBox="0 0 24 24"><path d="{PATHS[self.name]}" fill="none" stroke="black" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>'
            QSvgRenderer(svg.encode()).render(p)
        else:
            if theme.isNull():
                theme = QApplication.style().standardIcon(
                    getattr(QStyle.StandardPixmap, "SP_" + self.fallback)
                )
            theme.paint(p, pm.rect())
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(pm.rect(), color)
        p.end()
        pm.setDevicePixelRatio(scale)
        return pm


def icon(name, fallback, primary=False):
    return QIcon(Symbol(name, fallback, primary))
