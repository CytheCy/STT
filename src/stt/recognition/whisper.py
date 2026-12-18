"""Worker-only adapter for a single persistent whisper.cpp CPU context."""

import ctypes as c
import os
from weakref import finalize

import numpy as np

from . import Result, models
from .provider import RATE, OfflineProvider


class Context:
    def __init__(self, file):
        lib = self.lib = c.CDLL(str(models.bridge()))
        ptr = c.c_void_p
        time = c.POINTER(c.c_int64)
        for name, result, args in [
            ("version", c.c_char_p, ()),
            ("load", ptr, (c.c_char_p,)),
            ("decode", c.c_int, (ptr, ptr, c.c_int, c.c_int, c.c_bool)),
            ("segment", c.c_char_p, (ptr, c.c_int, time, time)),
            ("free", None, (ptr,)),
        ]:
            func = getattr(lib, "stt_" + name)
            func.argtypes = args
            func.restype = result
        if lib.stt_version() not in (b"1.9.6", b"1.9.6-dev"):
            raise ValueError("Incompatible whisper.cpp")
        self.handle = lib.stt_load(os.fsencode(file))
        if not self.handle:
            raise ValueError("Invalid GGML file")
        # A cancelled to_thread call can still hold this context until decode exits.
        finalize(self, lib.stt_free, self.handle)


class Whisper(OfflineProvider):
    suppress = False

    @property
    def runtime_version(self):
        return self.engine.lib.stt_version().decode() if self.engine else self.model.runtime

    def capabilities(self):
        return frozenset({"en", "force_language", "cpu", "final", "segment_times"})

    def _load(self, path):
        if issue := models.runtime_issue(self.key):
            raise ValueError(issue)
        models.validate(path, key=self.key)
        return Context(path / self.model.filename)

    def _decode(self, engine, audio, start_frame, session, segment):
        x = np.frombuffer(audio, "<f4").astype("f", copy=False)
        n = engine.lib.stt_decode(engine.handle, x.ctypes.data, len(x), self.threads, self.suppress)
        if n < 0:
            raise RuntimeError("whisper_full failed")
        start = start_frame / RATE
        parts = []
        for i in range(n):
            a, b = c.c_int64(), c.c_int64()
            text = engine.lib.stt_segment(engine.handle, i, c.byref(a), c.byref(b)).decode()
            parts.append((text, start + a.value / 100, start + b.value / 100))
        return Result(
            "".join(p[0] for p in parts).strip(),
            start,
            start + len(x) / RATE,
            True,
            session,
            segment,
            segments=tuple(parts),
        )
