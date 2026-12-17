from dataclasses import dataclass

import pytest
from PySide6.QtCore import QSettings

from stt.audio.controller import Recorder
from stt.audio.devices import Devices
from stt.audio.pcm import Format
from stt.gui.window import Window


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path))


@dataclass
class Device:
    uid: bytes
    name: str = "Studio"

    def id(self):
        return self.uid

    def description(self):
        return self.name

    def isNull(self):
        return False


class Catalog(Devices):
    def __init__(self):
        from PySide6.QtCore import QObject

        QObject.__init__(self)
        self.options = [Device(b"1")]

    def devices(self, output=False):
        return self.options, next(iter(self.options), None)

    def set(self, *items):
        self.options = list(items)
        self.changed.emit()


class Driver:
    class Input:
        format = Format(48000, 2, "Int16")

        def __init__(self, device):
            if not device:
                raise OSError("No microphone")
            self.stopped = False

        def start(self, segment):
            self.segment = segment

        def check(self):
            pass

        def stop(self):
            self.stopped = True

    class Output(Input):
        def pump(self):
            return True


@pytest.fixture
def recorder(qapp):
    rec = Recorder(Catalog(), Driver)
    yield rec
    rec.discard()


@pytest.fixture
def window(qtbot, recorder):
    win = Window(recorder.devices, recorder)
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    win.edit.setFocus()
    # On Wayland a late compositor deactivation can arrive after exposure,
    # between the first synthetic modifiers and the shortcut itself.
    from PySide6.QtWidgets import QApplication

    qtbot.wait(150 if QApplication.platformName() == "wayland" else 30)
    if QApplication.activeWindow() is not win:
        # Wayland may decline activation. Set only this test process's Qt focus.
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            QApplication.setActiveWindow(win)
    assert QApplication.activeWindow() is win
    yield win
    win.prefs.set("confirm", False)
    win.rec.discard()
    win.close()
    win.deleteLater()
