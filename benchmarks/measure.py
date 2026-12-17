"""Linux benchmark. Launch from the installed venv, outside pytest."""

import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

clock = time.perf_counter


def rss():
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20


def child():
    import platform

    import numpy as np
    import soxr
    from PySide6 import __version__
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from stt.audio.pcm import Converter, Format
    from stt.audio.session import Segment, Take
    from stt.gui.window import Window

    with tempfile.TemporaryDirectory() as directory:
        os.environ["XDG_DATA_HOME"] = directory
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, directory)
        app = QApplication([])
        w = Window()
        w.show()
        assert QTest.qWaitForWindowExposed(w)
        app.processEvents()
        print((clock() - float(sys.argv[2])) * 1000, flush=True)
        if sys.argv[1] == "full":
            print(
                platform.platform(),
                platform.python_version(),
                __version__,
                np.__version__,
                soxr.__version__,
                app.platformName(),
                w.devicePixelRatioF(),
            )
            QTest.qWait(500)
            start = time.process_time()
            idle_start = clock()
            from PySide6.QtCore import QEventLoop, QTimer

            loop = QEventLoop()
            QTimer.singleShot(3000, loop.quit)
            loop.exec()
            print(
                "idle %CPU, RSS MiB",
                round((time.process_time() - start) * 100 / (clock() - idle_start), 3),
                round(rss(), 1),
            )
            path = Path(directory) / "novel.txt"
            path.write_text(("words " * 20 + "\n") * 5000)
            loads = []
            for _ in range(5):
                t = clock()
                w.docs.open(path)
                app.processEvents()
                loads.append((clock() - t) * 1000)
            print("100k words ms (median)", round(statistics.median(loads), 2))
            times = []
            for _ in range(200):
                t = clock()
                QTest.keyClick(w.edit, Qt.Key_A)
                app.processEvents()
                times.append((clock() - t) * 1000)
                QTest.qWait(6)
            assert len(w.docs.content()) == len(path.read_text()) + 200
            print("typing ms (median, p95)", np.percentile(times, [50, 95]))
            fmt = Format(48000, 2, "Int16")
            data = np.repeat(
                (np.sin(2 * np.pi * 440 * np.arange(960) / 48000) * 20000).astype("i2"), 2
            ).tobytes()
            speeds = []
            for _ in range(3):
                conv = Converter(fmt)
                start = clock()
                for _ in range(5000):
                    conv.feed(data)
                conv.feed(b"", True)
                speeds.append(100 / (clock() - start))
            print("conversion x realtime", round(statistics.median(speeds), 1))
            take = Take()
            seg = Segment(take, fmt)
            start = clock()
            cpu = time.process_time()
            sizes = []
            try:
                for i in range(90000):
                    # Intentional backpressure to measure disk+worker throughput at saturation.
                    seg.queue.put(data)
                    if (i + 1) % 15000 == 0:
                        sizes.append(round(rss(), 2))
            finally:
                seg.finish()
            assert not take.error and take.stats.frames == 16000 * 1800
            print(
                "1800s spooled wall, CPU seconds",
                round(clock() - start, 2),
                round(time.process_time() - cpu, 2),
            )
            print("RSS MiB every 5 simulated minutes", sizes)
            take.close()
        w.edit.document().setModified(False)
        w.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        child()
    else:
        runs = []
        for mode in ["quick"] * 4 + ["full"]:
            out = subprocess.check_output([sys.executable, __file__, mode, str(clock())], text=True)
            runs.append(round(float(out.splitlines()[0]), 1))
        print("startup ms", runs, "median", statistics.median(runs))
        print(*out.splitlines()[1:], sep="\n")
