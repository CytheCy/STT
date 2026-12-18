"""One writer per take. Dictation forwards owned PCM to a bounded sink instead of a file."""

import tempfile
import wave
from collections import deque
from queue import Full, Queue
from threading import Lock, Thread
from time import perf_counter

import numpy as np

from stt.documents.storage import atomic
from stt.integration.local import spool_dir

from .analysis import Stats
from .pcm import RATE, Converter


class Take:
    def __init__(self, sink=None, *, spool=False, trace=None):
        self.trace = trace
        self.sink = sink
        # Anonymous on Linux, unlinked even after a fatal process exit.
        self.file = (
            None if sink and not spool else tempfile.TemporaryFile(buffering=0, dir=spool_dir())
        )
        self.stats = Stats()
        self.saved = False
        self.lock = Lock()
        self.history = deque(maxlen=160)
        self.window = Stats()
        self.error = ""

    def append(self, x, peak, clipped):
        if self.sink:
            self.sink(x.astype("<f4", copy=False).tobytes())
        if self.file and len(x) and self.file.write(x.tobytes()) != x.nbytes:
            self.file.truncate(self.stats.frames * 4)
            raise OSError("Short write. Check free disk space.")
        self.stats.add(x, peak, clipped)
        with self.lock:
            self.window.add(x, peak, clipped)
            for i in range(0, len(x), 320):
                chunk = x[i : i + 320]
                self.history.append((float(chunk.min()), float(chunk.max())))

    def levels(self):
        with self.lock:
            current, self.window = self.window, Stats()
            return current, list(self.history)

    def export(self, path, bits=16):
        if self.stats.frames * (bits // 8) > 0xFFFFFFFF - 36:
            raise ValueError("Recording exceeds the WAV size limit.")
        self.file.seek(0)
        with atomic(path) as out, wave.open(out, "wb") as wav:
            wav.setparams((1, bits // 8, RATE, self.stats.frames, "NONE", ""))
            left = self.stats.frames
            while left:
                data = self.file.read(4 * min(left, 65536))
                if not data:
                    raise OSError("Recording is incomplete.")
                scale = 2 ** (bits - 1)
                x = np.frombuffer(data, "f").astype("d")
                pcm = np.minimum(np.rint(x * scale), scale - 1)
                wav.writeframesraw(pcm.astype(f"<i{bits // 8}").tobytes())
                left -= len(x)
        self.saved = True

    def close(self):
        if self.file:
            self.file.close()


class Segment:
    """A continuous capture interval. Drain and flush at each intentional pause."""

    def __init__(self, take, fmt, capacity=64):
        self.take = take
        self.converter = Converter(fmt)
        self.converter.measure = take.trace is not None
        self.initial = take.stats.frames
        self.queue = Queue(capacity)
        if take.file:
            take.file.seek(take.stats.frames * 4)
        take.error = ""
        self.thread = Thread(target=self._run, name="STT capture")
        self.thread.start()

    def push(self, data):
        if not self.take.error:
            try:
                self.queue.put_nowait(data if self.take.trace is None else (perf_counter(), data))
                return True
            except Full:
                self.take.error = "Audio buffer full. Audio was dropped. Recording paused."
        return False

    def _run(self):
        failed = False
        while True:
            block = self.queue.get()
            if not failed:
                try:
                    c = self.converter
                    trace = self.take.trace
                    if trace is not None and block is not None:
                        received, block = block
                        started = perf_counter()
                    x = c.feed(block or b"", last=block is None)
                    if trace is not None and block is not None:
                        trace("capture_dispatch", started - received)
                        trace("conversion", perf_counter() - started)
                        trace.audio(self.take.stats.frames, x, received)
                    self.take.append(x, c.peak, c.clipped)
                    if block is None and trace is not None:
                        trace.interval(
                            c.fmt,
                            c.input_samples,
                            c.clipped_samples,
                            self.take.stats.frames - self.initial,
                            len(c.tail),
                        )
                    if block is None and c.tail:
                        self.take.error = "Incomplete final microphone frame dropped."
                except Exception as e:
                    self.take.error = f"Audio lost. Check storage and microphone. {e}"
                    failed = True
            if block is None:
                return

    def finish(self):
        self.queue.put(None)
        self.thread.join()
