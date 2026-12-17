"""Invoked by pipewire.sh only. Send and measure a tone on isolated virtual devices."""

import os
import subprocess
import tempfile
from threading import Thread

import numpy as np
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from stt.audio.controller import State
from stt.audio.devices import preference
from stt.gui.window import Window


def device_key(devices, uid):
    device = next(x for x in devices if bytes(x.id()) == uid)
    return preference(device)


def run():
    app = QApplication([])
    window = Window()
    window.show()
    QTest.qWait(300)
    devices = window.devices
    rec = window.rec
    errors = []
    rec.problem.connect(errors.append)
    key = device_key(devices.devices()[0], b"testinput")
    output = device_key(devices.devices(True)[0], b"virtualout")
    args = ["--raw", "--format=float32le", "--rate=48000", "--channels=1", "--latency-msec=50"]
    tone = (np.sin(2 * np.pi * 440 * np.arange(48000 * 3) / 48000) * 0.5).astype("f").tobytes()
    with subprocess.Popen(["pacat", "-d", "synth", *args], stdin=subprocess.PIPE) as player:
        sender = Thread(target=player.communicate, args=(tone,))
        sender.start()
        try:
            rec.start(key)
            QTest.qWait(1200)
            rec.pause()
            assert rec.state == State.PAUSED, errors
            count = rec.take.stats.frames
            QTest.qWait(200)
            assert count == rec.take.stats.frames
            rec.start(key)
            QTest.qWait(1200)
            rec.stop()
            duration = rec.take.stats.frames / 16000
            print("Captured seconds", duration, "peak", rec.take.stats.peak)
            assert 2.1 < duration < 2.7 and 0.4 < rec.take.stats.peak < 0.6
            with tempfile.TemporaryFile() as file:
                with subprocess.Popen(
                    ["parec", "-d", "virtualout.monitor", *args], stdout=file
                ) as monitor:
                    QTest.qWait(200)
                    rec.play(output)
                    assert rec.state == State.PLAYING, errors
                    QTest.qWait(3100)
                    monitor.terminate()
                assert rec.state == State.STOPPED and not errors, errors
                file.seek(0)
                data = np.frombuffer(file.read(), "f")
                peak = np.abs(np.fft.rfft(data)).argmax() * 48000 / len(data)
                print("Playback dominant frequency", peak, "Hz")
                assert abs(peak - 440) < 2 and np.max(np.abs(data)) > 0.25
            rec.start(key, replace=True)
            QTest.qWait(400)
            subprocess.run(["pactl", "unload-module", os.environ["STT_PRIVATE_AUDIO"]], check=True)
            QTest.qWait(400)
            assert rec.state == State.PAUSED and rec.take.stats.frames > 0, errors
            frames = rec.take.stats.frames
            subprocess.run(
                [
                    "pactl",
                    "load-module",
                    "module-remap-source",
                    "master=synth.monitor",
                    "source_name=testinput",
                ],
                check=True,
            )
            QTest.qWait(400)
            assert rec.state == State.PAUSED
            rec.start(key)
            QTest.qWait(400)
            rec.stop()
            assert rec.take.stats.frames > frames, errors
            print("Input removal and explicit resume passed")
        finally:
            rec.discard()
            window.close()
            sender.join()
    app.quit()


if __name__ == "__main__":
    if os.environ.get("PULSE_SERVER") != "unix:" + os.environ[
        "XDG_RUNTIME_DIR"
    ] + "/pulse/native" or not os.environ.get("STT_PRIVATE_AUDIO"):
        raise SystemExit("Use benchmarks/pipewire.sh")
    run()
