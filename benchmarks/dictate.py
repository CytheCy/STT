"""Real-time speech replay through a private PipeWire input. Use pipewire.sh."""

import os
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from recognize import pcm

from stt.audio.controller import State
from stt.gui.window import Window
from stt.recognition.scoring import score

clock = time.perf_counter


def rss(pid):
    return (
        int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
    )


def run(path):
    if (
        os.environ.get("STT_PRIVATE_AUDIO") != "yes"
        or os.environ.get("PULSE_SERVER")
        != "unix:" + os.environ["XDG_RUNTIME_DIR"] + "/pulse/native"
    ):
        raise SystemExit("Use benchmarks/pipewire.sh")
    app = QApplication([])
    w = Window()
    if key := os.environ.get("STT_BENCH_MODEL"):
        w.prefs.set("model", key)
        w.prefs.set("threads", 4)
        w.controls.apply()
    if os.environ.get("STT_BENCH_VOCABULARY") == "1":
        from vocabulary_scale import generated

        from stt.vocabulary.models import Term

        assert w.vocabulary.save(
            terms=[*generated(9999), Term("Other Men", ("other men",), mode="Auto")]
        )
    w.show()
    QTest.qWait(400)
    w.prefs.set("confirm", False)
    d = w.speech
    c = w.controls
    r = w.rec
    errors = []
    import json

    from stt.lab.report import Trace

    trace = r.trace = Trace()
    d.committed.connect(trace.commit)
    r.problem.connect(errors.append)
    samples = np.frombuffer(b"".join(pcm(path)), "<f4")
    last = np.flatnonzero(abs(samples) > 0.02 * abs(samples).max())[-1] / 16000
    trace.threshold = 0.02 * abs(samples).max()
    data = samples.repeat(3).tobytes()
    commits = []
    d.committed.connect(lambda msg: commits.append((clock(), msg["seconds"], msg["text"])))
    changes = []
    d.committed.connect(
        lambda msg: changes.append(sum(bool(c.term_id) for c in msg["cleanup"].applied))
    )
    peak = depth = 0
    keys = []

    def wait(seconds):
        nonlocal peak, depth
        end = clock() + seconds
        while clock() < end:
            if d.processing:
                t = clock()
                QTest.keyClick(w.edit, Qt.Key_X)
                app.processEvents()
                keys.append((clock() - t) * 1000)
            QTest.qWait(12)
            if d.process and d.process.processId():
                peak = max(peak, rss(os.getpid()) + rss(d.process.processId()))
            if d.session:
                depth = max(depth, d.queue.seconds)

    def select():
        for i in range(1, c.mic.count()):
            c.mic.setCurrentIndex(i)
            if bytes(w.devices.get(c.mic.currentData()).id()) == b"testinput":
                return
        raise AssertionError("Isolated source missing")

    def speak():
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
            start = clock()
            sender = Thread(target=player.communicate, args=(data,))
            sender.start()
            wait(len(samples) / 16000 + 0.1)
            sender.join()
            return start + last

    def delivered(count, seconds):
        wait(seconds)
        if os.environ.get("STT_BENCH_MODEL"):
            deadline = clock() + 180
            while len(commits) <= count and clock() < deadline:
                wait(0.1)
            wait(0.15)

    def activate():
        select()
        t = clock()
        c.toggle_pause() if r.state == State.PAUSED else c.toggle()
        print("Open ms", (clock() - t) * 1000)
        assert r.state == State.RECORDING and d.session
        assert bytes(w.devices.get(c.mic.currentData()).id()) == b"testinput"

    try:
        assert c.dictating
        print("Idle MiB", rss(os.getpid()))
        start = clock()
        activate()
        end = speak()
        delivered(0, 3)
        assert commits, (errors, d.phase)
        print(
            "Load", d.load_seconds, "first", commits[0][0] - start, "endpoint", commits[-1][0] - end
        )
        c.toggle_pause()
        wait(0.3)
        assert r.state == State.PAUSED
        count = len(commits)
        activate()
        speak()
        sources = subprocess.check_output(["pactl", "list", "short", "modules"], text=True)
        module = next(
            s.split()[0]
            for s in sources.splitlines()
            if "module-remap-source" in s and "testinput" in s
        )
        subprocess.run(["pactl", "unload-module", module], check=True)
        delivered(count, 2)
        assert r.state == State.PAUSED and len(commits) > count, (errors, d.phase)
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
        wait(0.6)
        assert r.state == State.PAUSED
        activate()
        count = len(commits)
        speak()
        c.toggle()
        delivered(count, 2)
        assert not d.session and len(commits) > count, (errors, d.phase)
        print("Loaded idle MiB", rss(os.getpid()) + rss(d.process.processId()))
        activate()
        endpoints = []
        for _ in range(4):
            count = len(commits)
            end = speak()
            delivered(count, 2)
            assert len(commits) > count, (errors, d.phase)
            endpoints.append(commits[-1][0] - end)
        c.toggle()
        wait(0.5)
        print(
            "Warm endpoints",
            endpoints,
            "commits",
            len(commits),
            "inference",
            [round(m[1], 3) for m in commits],
        )
        print(
            "Peak tree MiB",
            peak,
            "queued seconds",
            depth,
            "keys",
            len(keys),
            "p95 ms",
            np.percentile(keys, 95),
        )
        ref = path.with_suffix(".txt")
        if ref.is_file():
            print(
                "Word errors per delivery",
                [score(ref.read_text(), item[2])["errors"] for item in commits],
            )
        print("Vocabulary changes per delivery", changes)
        print("Audio events", errors)
        print("Trace ms", json.dumps(trace.report()))
        if os.environ.get("STT_LAB_SWEEP") == "1":
            assert path.stem == "1995-1836-0002"
            # Tail annotated at 2.10 s from independent 20 ms amplitude windows.
            for ms in (300, 400, 500, 550, 650, 800):
                w.prefs.set("silence", ms)
                activate()
                for _ in range(150):
                    if d.loaded:
                        break
                    wait(0.1)
                assert d.loaded
                for _ in range(3):
                    count = len(commits)
                    end = speak() - last + 2.10
                    wait(2.5)
                    assert len(commits) > count
                    text = " ".join(c[2] for c in commits[count:])
                    print(
                        "Sweep",
                        ms,
                        round(1000 * (commits[-1][0] - end), 2),
                        len(commits) - count,
                        score(ref.read_text(), text)["errors"],
                        int(text.endswith("?")),
                        round(1000 * (trace.activity[-1][1] - end), 2),
                        trace.samples["endpoint_silence_estimate"][-1],
                    )
                c.toggle()
                wait(0.5)
                assert not d.session
        assert len(errors) == 1 and not d.session and d.loaded
    finally:
        d.cancel()
        w.close()
        app.quit()


if __name__ == "__main__":
    run(Path(sys.argv[1]))
