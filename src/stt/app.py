import logging
import sys

from PySide6.QtWidgets import QApplication

from .gui.window import Window


def main():
    logging.basicConfig(level=logging.WARNING)
    app = QApplication(sys.argv)
    app.setOrganizationName("STT")
    app.setApplicationName("STT")
    app.setDesktopFileName("local.stt.STT")
    app.setApplicationVersion("0.2.0")
    window = Window()
    app.aboutToQuit.connect(window.speech.cancel)
    app.aboutToQuit.connect(window.speech.unload)
    app.aboutToQuit.connect(window.rec.discard)
    window.show()
    return app.exec()
