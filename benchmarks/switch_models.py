"""Cycle the production Qt worker without a device. Config and documents are disposable."""

import argparse
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from stt.gui.dictation import Dictation
from stt.recognition.models import CATALOG
from stt.settings import Preferences


class NoDevice(QObject):
    changed = Signal()
    problem = Signal(str)


def rss(pid):
    return (
        int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
    )


def cycle(keys, count):
    app = QApplication([])
    prefs = Preferences()
    prefs.set("threads", 4)
    edit = QPlainTextEdit()
    edit.setPlainText("Test α")
    d = Dictation(NoDevice(), edit, prefs, edit)
    previous = None
    try:
        for i in range(count):
            for key in keys:
                t = perf_counter()
                assert d.switch(key)
                if previous:
                    assert not Path(f"/proc/{previous}").exists()
                while d.switching and perf_counter() - t < 90:
                    QTest.qWait(10)
                assert d.loaded and d.opts["model"] == key
                previous = d.process.processId()
                print(
                    json.dumps(
                        dict(
                            cycle=i + 1,
                            key=key,
                            switch_s=perf_counter() - t,
                            load_s=d.load_seconds,
                            gui_mib=rss(os.getpid()),
                            worker_mib=rss(previous),
                        )
                    ),
                    flush=True,
                )
                assert edit.toPlainText() == "Test α"
                app.processEvents()
    finally:
        d.unload()
    assert not Path(f"/proc/{previous}").exists()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", choices=CATALOG, nargs="+")
    p.add_argument("--cycles", type=int, default=3)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        os.environ["XDG_CONFIG_HOME"] = temp
        cycle(args.models, args.cycles)
