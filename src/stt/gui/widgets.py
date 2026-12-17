import time

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QSizePolicy, QWidget

from stt.audio.analysis import db
from stt.audio.devices import identity, preference, stored_device

from .icons import icon


def button(label, name, fallback, tip, callback, primary=False):
    b = QPushButton(icon(name, fallback, primary), label)
    b.setAccessibleName(tip)
    b.setToolTip(tip)
    b.setAutoDefault(False)
    b.setMinimumSize(42, 42 if primary else 36)
    b.setIconSize(QSize(22, 22))
    b.clicked.connect(lambda: callback())
    if primary:
        b.setMinimumWidth(118)
        b.setStyleSheet("""QPushButton {background: palette(highlight); color: palette(highlighted-text);
            border-radius: 6px; padding: 0 12px; font-weight: bold;}
            QPushButton:hover, QPushButton:focus {border: 2px solid palette(text);}
            QPushButton:pressed {background: palette(mid);}
            QPushButton:disabled {background: palette(mid);color: palette(text);}
            QPushButton[live="true"] {background: palette(highlight);color: palette(highlighted-text);}""")
    return b


class DeviceLabel(QLabel):
    def fit(self):
        self.setText(
            self.fontMetrics().elidedText(
                self.toolTip(), Qt.TextElideMode.ElideRight, max(0, self.width() - 12)
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Picker(QComboBox):
    def __init__(self, devices, key, output=False):
        super().__init__()
        self.devices, self.output = devices, output
        self.setAccessibleName("Playback device" if output else "Microphone")
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumWidth(150)
        self.setMinimumHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.refresh(key)
        devices.changed.connect(self.update_devices)
        self.currentTextChanged.connect(self.setToolTip)

    def update_devices(self):
        self.refresh(self.currentData())

    def refresh(self, key):
        with QSignalBlocker(self):
            self.clear()
            options, default = self.devices.devices(self.output)
            chosen = self.devices.get(key, self.output)
            self.addItem(
                "System Default"
                + (f" — {default.description()}" if identity(default) else " — No device"),
                "",
            )
            for n, device in enumerate(options, 1):
                name = device.description()
                unique = sum(other.description() == name for other in options) == 1
                if not unique:
                    name += f" ({n})"
                self.addItem(name, preference(device, unique))
                if key and identity(device) == identity(chosen):
                    self.setCurrentIndex(n)
                    if not stored_device(key)[2]:
                        self.setItemData(n, key)
            if key and not chosen:
                self.addItem(stored_device(key)[1] + " — Unavailable", key)
                self.setCurrentIndex(self.count() - 1)
            self.setToolTip(self.currentText())


class Scope(QWidget):
    """Display snapshots only. No animation clock or access to Qt audio streams."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(120, 44)
        self.setAccessibleName("Microphone waveform and input level")
        self.setToolTip("Waveform • average and peak input level from −60 to 0 dBFS")
        self.reset()

    def reset(self):
        self.history = []
        self.level = self.hold = -120
        self.until = self.previous = 0
        self.message = "Input level"
        self.update()

    def sample(self, take):
        stats, self.history = take.levels()
        now = time.monotonic()
        peak = 0 if stats.clipped else db(stats.peak)
        if now > self.until:
            self.hold -= 18 * (now - max(self.until, self.previous))
        if peak >= self.hold:
            self.hold, self.until = peak, now + 0.65
        # HQ resampling may buffer an entire display interval.
        if stats.frames:
            self.level = stats.rms
        self.previous = now
        self.message = (
            "Clipping!"
            if stats.clipped or self.hold >= 0
            else "High input"
            if self.hold > -2
            else "Quiet"
            if self.level < -50
            else f"{self.level:.0f} dBFS"
        )
        self.setAccessibleDescription(self.message)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        pal = self.palette()
        ink, accent = pal.text().color(), pal.highlight().color()
        w, h = self.width(), self.height()
        cy = h / 2
        meter = min(155, max(85, w // 3))
        wave = w - meter - 18
        p.setPen(pal.mid().color())
        p.drawLine(QPointF(0, cy), QPointF(wave, cy))
        p.setPen(QPen(accent, max(1.0, wave / 200)))
        for i, (low, high) in enumerate(reversed(self.history)):
            x = wave - i * wave / 160
            p.drawLine(QPointF(x, cy - high * cy), QPointF(x, cy - low * cy))
        left = w - meter
        p.setPen(ink)
        p.drawText(QRectF(left, 0, meter, cy + 2), Qt.AlignmentFlag.AlignCenter, self.message)
        if self.hold > -2:
            accent = QColor.fromHsv(0 if self.hold >= 0 else 36, 195, 225)
        p.fillRect(QRectF(left, cy + 6, meter, 7), pal.mid())

        def scale(v):
            return max(0, min(1, 1 + v / 60)) * (meter - 2)

        p.fillRect(QRectF(left, cy + 6, scale(self.level), 7), accent)
        if self.hold > -60:
            p.fillRect(QRectF(left + scale(self.hold), cy + 4, 2, 11), ink)
        p.end()
