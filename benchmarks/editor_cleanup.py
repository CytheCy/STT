"""Simulate result delivery in a 100k-word draft. No model or audio device."""

import os
import tempfile
from time import perf_counter_ns

import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from stt.gui.dictation import Phase
from stt.gui.window import Window


def main():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["XDG_DATA_HOME"] = folder
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, folder)
        app = QApplication([])
        w = Window()
        w.prefs.set("confirm", False)
        w.edit.setPlainText(("words " * 20 + "\n") * 5000)
        w.edit.moveCursor(QTextCursor.End)
        w.show()
        app.processEvents()
        d = w.speech
        from stt.recognition.backlog import Backlog

        d.queue = Backlog()
        d.session = "simulated"
        d.session_profile = "Clean Dictation"
        d.anchor = w.edit.textCursor()
        d.next_id = 0
        d.phase = Phase.PAUSED
        d.pending = 0
        times = []
        try:
            for i in range(2000):
                start = perf_counter_ns()
                d.message(
                    dict(
                        kind="result", session=d.session, segment=i, text="Um, look at the the sky."
                    )
                )
                times.append((perf_counter_ns() - start) / 1e6)
                if i % 20 == 0:
                    app.processEvents()
            assert w.docs.content().count("Look at the sky.") == 2000
            print(
                "Simulated commit median/p95 ms",
                np.percentile(times, [50, 95]),
                "history",
                len(d.phrases.history),
            )
        finally:
            d.cancel()
            w.close()


if __name__ == "__main__":
    main()
