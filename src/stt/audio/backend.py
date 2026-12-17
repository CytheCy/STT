"""Qt endpoints. Qt owns the returned QIODevices until stop()."""

import time

from PySide6.QtMultimedia import QAudioSink, QAudioSource, QtAudio

from .devices import negotiate
from .pcm import playback_blocks


class Input:
    def __init__(self, device):
        fmt, self.format = negotiate(device)
        self.source = QAudioSource(device, fmt)
        self.source.setBufferSize(fmt.bytesForDuration(1_000_000))
        self.io = None

    def start(self, segment):
        self.segment = segment
        self.io = self.source.start()
        if self.io is None or self.source.error() != QtAudio.Error.NoError:
            raise OSError("Cannot open microphone. Check permissions and other audio apps.")
        self.received = time.monotonic()
        self.io.readyRead.connect(self.drain)
        self.drain()

    def drain(self):
        if self.io is None:
            return
        available = self.io.bytesAvailable()
        saturated = available >= self.source.bufferSize() > 0
        if available:
            self.received = time.monotonic()
        while available > 0:
            data = bytes(self.io.read(min(available, 65536)))
            if not data or not self.segment.push(data):
                break
            available -= len(data)
        if saturated and not self.segment.take.error:
            self.segment.take.error = "Microphone buffer saturated. Audio may have been lost."

    def check(self):
        if time.monotonic() - self.received > 3:
            raise OSError(
                "No audio received for three seconds. Check the microphone and permissions."
            )
        if (
            self.source.state() == QtAudio.State.StoppedState
            or self.source.error() != QtAudio.Error.NoError
        ):
            raise OSError(
                f"Microphone interrupted ({self.source.error().name}). Check input and permissions."
            )

    def stop(self):
        try:
            if self.io is not None and self.source.state() != QtAudio.State.StoppedState:
                self.drain()
        finally:
            self.io = None
            self.source.stop()


class Output:
    def __init__(self, device):
        fmt, self.format = negotiate(device)
        self.sink = QAudioSink(device, fmt)
        self.sink.setBufferSize(fmt.bytesForDuration(250_000))
        self.written = time.monotonic()
        self.pending = b""
        self.ended = False

    def start(self, take):
        self.blocks = playback_blocks(take.file, self.format)
        self.io = self.sink.start()
        if self.io is None:
            raise OSError("Cannot open playback device.")
        self.pump()

    def pump(self):
        if time.monotonic() - self.written > 4:
            raise OSError("Playback stalled. Check the output device.")
        if self.sink.state() == QtAudio.State.StoppedState:
            raise OSError(f"Playback interrupted ({self.sink.error().name}). Check audio output.")
        space = self.sink.bytesFree()
        while space > 0 and not self.ended:
            if not self.pending:
                self.pending = next(self.blocks, None)
                if self.pending is None:
                    self.ended = True
                    break
            n = self.io.write(self.pending[:space])
            if n < 0:
                raise OSError("Playback write failed.")
            if not n:
                break
            self.written = time.monotonic()
            space -= n
            self.pending = self.pending[n:]
        return self.ended and self.sink.state() == QtAudio.State.IdleState

    def stop(self):
        self.sink.reset()
