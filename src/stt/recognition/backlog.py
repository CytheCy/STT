"""Capture worker writes immutable blocks. Qt reads up to one second per ACK."""

from collections import deque
from threading import Lock
from time import perf_counter

SECOND = 64000


class Backlog:
    def __init__(self, trace=None):
        self.trace = trace
        self.stamps = deque()
        self.lock = Lock()
        self.blocks = deque()
        self.size = 0

    def append(self, data):
        with self.lock:
            if data is None:
                self.blocks.append(None)
            elif data:
                if self.size + len(data) > 300 * SECOND:
                    raise BufferError("Speech queue exhausted.")
                view = memoryview(data)
                while view:
                    if not self.blocks or self.blocks[-1] is None or len(self.blocks[-1]) >= SECOND:
                        self.blocks.append(bytearray())
                        if self.trace is not None:
                            self.stamps.append(perf_counter())
                    free = SECOND - len(self.blocks[-1])
                    self.blocks[-1].extend(view[:free])
                    view = view[free:]
                self.size += len(data)

    def pop(self):
        with self.lock:
            if self.blocks:
                block = self.blocks.popleft()
                if block is not None:
                    self.size -= len(block)
                    if self.trace is not None:
                        self.trace("pcm_queue", perf_counter() - self.stamps.popleft())
                return bytes(block or b""), block is None

    @property
    def seconds(self):
        with self.lock:
            return self.size / SECOND


class Journal:
    """GUI-owned suffix since the last accepted worker checkpoint, including pipe data."""

    def __init__(self):
        self.audio = bytearray()
        self.state = dict(start=0, held=0, left=None, active=False, inactive=0)
        self.final = False

    def sent(self, block, final):
        self.audio.extend(block)
        self.final = final

    def validate(self, state):
        if (
            not isinstance(state, dict)
            or type(state["start"]) is not int
            or type(state["held"]) is not int
            or state["held"] % 4
            or type(state["active"]) is not bool
            or type(state["inactive"]) is not int
            or (state["left"] is not None and type(state["left"]) is not int)
        ):
            raise ValueError("Malformed speech checkpoint")
        drop = 4 * (state["start"] - self.state["start"])
        if not 0 <= drop <= len(self.audio) or not 0 <= state["held"] <= len(self.audio) - drop:
            raise ValueError("Invalid speech checkpoint")
        return drop

    def advance(self, state):
        drop = self.validate(state)
        del self.audio[:drop]
        self.state = state
