"""Worker-only CPU provider. No Qt or recorder dependencies."""

import asyncio
from pathlib import Path

import numpy as np

from . import RecognitionError, Result
from .models import validate

RATE = 16000


def word_times(result, start):
    tokens, times = result.tokens, result.timestamps
    if len(tokens) != len(times) or "".join(tokens).strip() != result.text.strip():
        return ()
    words = []
    for token, t in zip(tokens, times, strict=True):
        if token.startswith(" ") or not words:
            words.append((token.strip(), start + t))
        else:
            word, when = words[-1]
            words[-1] = (word + token, when)
    return tuple((w, t) for w, t in words if w)


class Parakeet:
    def __init__(self, threads=1):
        self.threads = threads
        self.engine = None
        self.generation = 0

    def capabilities(self):
        return frozenset({"en", "final", "word_onsets", "cpu"})

    def _load(self, path):
        import sherpa_onnx

        validate(path)
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(path / "encoder.int8.onnx"),
            decoder=str(path / "decoder.int8.onnx"),
            joiner=str(path / "joiner.int8.onnx"),
            tokens=str(path / "tokens.txt"),
            num_threads=self.threads,
            model_type="nemo_transducer",
            provider="cpu",
        )

    async def load(self, model: Path):
        gen = self.generation
        try:
            engine = await asyncio.to_thread(self._load, model)
        except Exception as exc:
            raise RecognitionError("Cannot load Parakeet. Validate the model and runtime.") from exc
        if gen == self.generation:
            self.engine = engine

    async def cancel(self):
        self.generation += 1

    async def unload(self):
        await self.cancel()
        self.engine = None

    @staticmethod
    def _decode(engine, audio, start_frame, session, segment):
        stream = engine.create_stream()
        x = np.frombuffer(audio, "<f4").astype("f", copy=False)
        stream.accept_waveform(RATE, x)
        engine.decode_stream(stream)
        r = stream.result
        start = start_frame / RATE
        return Result(
            r.text, start, start + len(x) / RATE, True, session, segment, word_times(r, start)
        )

    async def submit(self, audio, start_frame, session="", segment=0):
        if self.engine is None:
            raise RecognitionError("Model is unloaded")
        gen = self.generation
        try:
            result = await asyncio.to_thread(
                self._decode, self.engine, audio, start_frame, session, segment
            )
        except Exception as exc:
            raise RecognitionError("Parakeet could not process a phrase.") from exc
        if gen == self.generation:
            yield result
