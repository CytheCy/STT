"""Exercise the real Lab dialog with an isolated PipeWire source and public speech."""

import os
import subprocess
import sys
from pathlib import Path
from threading import Thread
from time import monotonic

import numpy as np
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from recognize import pcm

from stt.audio.controller import State
from stt.gui.lab import GUIDE, MIC, Lab
from stt.gui.window import Window


def wait(predicate, timeout):
    end = monotonic() + timeout
    while not predicate() and monotonic() < end:
        QTest.qWait(20)
    assert predicate()


def main(path):
    if (
        os.environ.get("STT_PRIVATE_AUDIO") != "yes"
        or os.environ.get("PULSE_SERVER")
        != "unix:" + os.environ["XDG_RUNTIME_DIR"] + "/pulse/native"
    ):
        raise SystemExit("Use pipewire.sh")
    app = QApplication([])
    window = Window()
    dlg = Lab(window)
    dlg.show()
    QTest.qWait(400)
    dlg.section.setCurrentText(MIC)
    samples = np.frombuffer(b"".join(pcm(path)), "<f4")
    try:
        for i in range(1, dlg.mic.count()):
            dlg.mic.setCurrentIndex(i)
            if bytes(window.devices.get(dlg.mic.currentData()).id()) == b"testinput":
                break
        else:
            raise AssertionError("Missing isolated source")
        for index, (seconds, _, _) in enumerate(GUIDE):
            assert bytes(window.devices.get(dlg.mic.currentData()).id()) == b"testinput"
            if index == 0:
                dlg.start.click()
            else:
                assert dlg.step == index and dlg.rec.state == State.PAUSED
                dlg.pause.click()
            assert dlg.rec.state == State.RECORDING
            if index:
                x = np.tile(samples, 3 if index == 1 else 1) * {3: 0.25, 5: 1.5}.get(index, 1)
                data = x.astype("<f4").repeat(3).tobytes()
                with subprocess.Popen(
                    [
                        "pacat",
                        "-d",
                        "synth",
                        "--raw",
                        "--format=float32le",
                        "--rate=48000",
                        "--channels=1",
                        "--latency-msec=50",
                    ],
                    stdin=subprocess.PIPE,
                ) as player:
                    sender = Thread(target=player.communicate, args=(data,))
                    sender.start()
                    wait(lambda: not sender.is_alive(), seconds + 2)
                    sender.join()
            wait(lambda: dlg.rec.state != State.RECORDING, seconds + 4)
        wait(lambda: not dlg.busy, 120)
        r = dlg.record
        assert r and "A" in r["texts"] and not window.edit.toPlainText() and not dlg.store.page()
        assert len(r["guide"]) == 9 and len(r["cuts"]) == 8
        print("Lab virtual capture · wrong reference by design · transport only")
        print(r["metrics"])
    finally:
        dlg.reject()
        window.close()
        app.quit()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
