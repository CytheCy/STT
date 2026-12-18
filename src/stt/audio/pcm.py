"""Native-endian interleaved device PCM and mono recognition PCM."""

from dataclasses import dataclass

import numpy as np
import soxr

RATE = 16000
TYPES = {"UInt8": "u1", "Int16": "i2", "Int32": "i4", "Float": "f4"}


@dataclass(frozen=True)
class Format:
    rate: int
    channels: int
    kind: str

    @property
    def frame(self):
        return self.channels * np.dtype(TYPES[self.kind]).itemsize

    def encode(self, mono):
        x = np.clip(mono, -1, 1)
        if self.kind != "Float":
            # float64 prevents positive full scale wrapping to INT32_MIN.
            scale = 2 ** (8 * np.dtype(TYPES[self.kind]).itemsize - 1)
            x = np.minimum(np.rint(x.astype("d") * scale), scale - 1)
            if self.kind == "UInt8":
                x += scale
        return np.repeat(x.astype(TYPES[self.kind]), self.channels).tobytes()


class Converter:
    def __init__(self, fmt):
        self.fmt = fmt
        self.tail = b""
        self.stream = soxr.ResampleStream(fmt.rate, RATE, 1, quality="HQ")
        self.peak = 0.0
        self.clipped = False
        self.measure = False
        self.input_samples = self.clipped_samples = 0

    def feed(self, data, last=False):
        fmt = self.fmt
        raw = self.tail + data
        end = len(raw) // fmt.frame * fmt.frame
        self.tail = raw[end:]
        x = np.frombuffer(raw[:end], TYPES[fmt.kind]).astype("f")
        if fmt.kind == "UInt8":
            x -= 128
        scale = 1 if fmt.kind == "Float" else 2 ** (8 * (fmt.frame // fmt.channels) - 1)
        x /= scale
        if not np.isfinite(x).all():
            raise ValueError("Invalid microphone samples.")
        self.peak = float(np.max(np.abs(x), initial=0))
        self.clipped = bool(self.peak >= 1 or (scale > 1 and np.any(x >= 1 - 1 / scale)))
        if self.measure:
            self.input_samples += len(x)
            self.clipped_samples += int(
                np.count_nonzero((x <= -1) | (x >= (1 if scale == 1 else 1 - 1 / scale)))
            )
        mono = x.reshape(-1, fmt.channels).mean(axis=1) if fmt.channels > 1 else x
        if not len(mono) and not last:
            return mono
        return np.clip(self.stream.resample_chunk(mono, last=last), -1, 1)


def playback_blocks(file, fmt):
    file.seek(0)
    stream = soxr.ResampleStream(RATE, fmt.rate, 1)
    while True:
        data = file.read(4 * 1024)
        block = stream.resample_chunk(np.frombuffer(data, "f"), last=not data)
        if len(block):
            yield fmt.encode(block)
        if not data:
            return
