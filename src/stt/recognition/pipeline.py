"""Frame coordinates never include a pause or padding added for VAD flush."""

from dataclasses import dataclass, field

import numpy as np

from .models import VAD
from .provider import RATE

WINDOW = 512


@dataclass(frozen=True)
class Phrase:
    audio: bytes = field(repr=False)
    start: int
    left: int | None = None
    right: int | None = None


def reconcile(result, phrase):
    if not result.words or (phrase.left is None and phrase.right is None):
        return result.text.strip()
    # Only forced neighbours share samples. Partition by absolute token onset.
    return " ".join(
        word
        for word, t in result.words
        if (phrase.left is None or t * RATE >= phrase.left)
        and (phrase.right is None or t * RATE < phrase.right)
    )


def detector(path, opts):
    import sherpa_onnx as s

    cfg = s.VadModelConfig()
    sil = cfg.silero_vad
    sil.model = str(path / VAD)
    sil.min_silence_duration = opts["silence"] / 1000
    sil.threshold = 1 - opts["sensitivity"] / 100
    sil.min_speech_duration = opts["minimum"] / 1000
    sil.max_speech_duration = 40
    return s.VoiceActivityDetector(cfg, buffer_size_in_seconds=45)


class Segmenter:
    def __init__(self, vad, opts, start=0):
        self.vad = vad
        self.settle = (opts["minimum"] + 32) * 16
        self.pre = (opts["preroll"] + opts["minimum"] + 64) * 16
        self.trim = max(0, opts["silence"] - opts["padding"] - 32) * 16
        self.silence = opts["silence"] * 16
        self.inactive = 0
        self.maximum = opts["maximum"] * RATE
        self.half = opts["overlap"] * 8
        self.data = bytearray()
        self.tail = b""
        self.start = start
        self.left = None
        self.active = False

    def _advance(self, n):
        del self.data[: 4 * n]
        self.start += n

    def _split(self):
        # Lowest-energy 80 ms window near the end. Keep context on both sides.
        n = len(self.data) // 4
        end = n - self.half
        begin = end - 2 * RATE
        x = np.frombuffer(self.data, "<f4", 2 * RATE, 4 * begin).reshape(-1, 320)
        power = np.convolve((x * x).mean(axis=1), np.ones(4), "valid")
        del x
        cut = begin + (int(power.argmin()) + 2) * 320
        boundary = self.start + cut
        phrase = Phrase(bytes(self.data[: 4 * (cut + self.half)]), self.start, self.left, boundary)
        self._advance(cut - self.half)
        self.left = boundary
        # Bound Sherpa's internal speech buffer even for hours without silence.
        self.vad.reset()
        self.vad.accept_waveform(np.frombuffer(self.data, "<f4"))
        while not self.vad.empty():
            self.vad.pop()
        return phrase

    def checkpoint(self):
        # The parent already owns the PCM. Only describe the consumed prefix.
        return dict(
            start=self.start,
            held=len(self.data),
            left=self.left,
            active=self.active,
            inactive=self.inactive,
        )

    def restore(self, state, audio):
        self.start = state["start"]
        self.left = state["left"]
        self.active = state["active"]
        self.inactive = state["inactive"]
        held = state["held"]
        self.data.extend(audio[:held])
        # Native detector state cannot be serialized. Warm a fresh instance
        # without decoding the retained prefix as a new phrase.
        if held:
            self.vad.accept_waveform(np.frombuffer(self.data, "<f4"))
            while not self.vad.empty():
                self.vad.pop()
        return audio[held:]

    def feed(self, data, final=False):
        raw = self.tail + data
        width = WINDOW * 4
        end = len(raw) if final else len(raw) // width * width
        self.tail = raw[end:]
        for i in range(0, end, width):
            block = raw[i : i + width]
            self.data.extend(block)
            self.vad.accept_waveform(np.frombuffer(block.ljust(width, b"\0"), "<f4"))
            n = len(self.data) // 4
            speech = self.vad.is_speech_detected()
            ended = not self.vad.empty()
            while not self.vad.empty():
                self.vad.pop()
            # A split in trailing silence can leave the replay too short for
            # a fresh positive VAD event. Bound that carry even if no end fires.
            if self.left is not None and not speech:
                self.inactive += len(block) // 4
            else:
                self.inactive = 0
            if (ended or self.inactive >= self.silence) and self.active:
                length = max(1, n - self.trim)
                phrase = Phrase(bytes(self.data[: 4 * length]), self.start, self.left)
                self._advance(length)
                self.left = None
                self.inactive = 0
                self.active = False
                yield phrase
            elif self.active or speech:
                self.active = True
                if n >= self.maximum:
                    yield self._split()
            elif n > self.pre:
                self._advance(n - self.pre)
        if final:
            if self.data and not self.active:
                # Give Silero enough lookahead to confirm a short terminal onset.
                # These zeros never reach Parakeet or the session frame clock.
                self.vad.accept_waveform(np.zeros(self.settle, dtype="f"))
            self.vad.flush()
            phrase = None
            if self.data and (self.active or not self.vad.empty()):
                phrase = Phrase(bytes(self.data), self.start, self.left)
            self._advance(len(self.data) // 4)
            self.vad.reset()
            self.active = False
            self.left = None
            self.inactive = 0
            if phrase:
                yield phrase
