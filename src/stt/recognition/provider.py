"""Worker-only CPU provider. No Qt or recorder dependencies."""

import asyncio
from importlib.metadata import version
from pathlib import Path
from threading import Lock

import numpy as np

from . import RecognitionError, Result
from .models import CATALOG, DEFAULT, validate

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


class OfflineProvider:
    def __init__(self, threads=1, key=DEFAULT):
        self.key = key
        self.model = CATALOG[key]
        self.threads = threads
        self.engine = None
        self.generation = 0
        # Hold the lock in the native thread. Cancelling a Python await cannot
        # stop a C call or make its context safe for concurrent use.
        self.lock = Lock()

    @property
    def runtime_version(self):
        return version(self.model.provider)

    def _serialized(self, gen, func, *args):
        with self.lock:
            if gen == self.generation:
                return func(*args)
        return None

    async def load(self, model: Path):
        gen = self.generation
        try:
            engine = await asyncio.to_thread(self._serialized, gen, self._load, model.resolve())
        except Exception as exc:
            raise RecognitionError(
                f"Cannot load {self.model.label}. Validate the model and runtime."
            ) from exc
        if gen == self.generation:
            self.engine = engine

    async def cancel(self):
        self.generation += 1

    async def unload(self):
        await self.cancel()
        self.engine = None

    def _options(self):
        return ()

    async def submit(self, audio, start_frame, session="", segment=0):
        if self.engine is None:
            raise RecognitionError("Model is unloaded")
        gen = self.generation
        try:
            if not isinstance(audio, bytes) or not audio or len(audio) % 4 or start_frame < 0:
                raise ValueError("Expected complete immutable float32 PCM")
            result = await asyncio.to_thread(
                self._serialized,
                gen,
                self._decode,
                self.engine,
                audio,
                start_frame,
                session,
                segment,
                *self._options(),
            )
        except Exception as exc:
            raise RecognitionError(f"{self.model.label} could not process a phrase.") from exc
        if gen == self.generation:
            yield result


class Parakeet(OfflineProvider):
    def capabilities(self):
        return frozenset({"en", "final", "word_onsets", "cpu"})

    def _load(self, path):
        import sherpa_onnx

        validate(path, key=self.key)
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(path / "encoder.int8.onnx"),
            decoder=str(path / "decoder.int8.onnx"),
            joiner=str(path / "joiner.int8.onnx"),
            tokens=str(path / "tokens.txt"),
            num_threads=self.threads,
            model_type="nemo_transducer",
            provider="cpu",
        )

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


class Qwen(OfflineProvider):
    def __init__(self, threads, key, vocabulary=()):
        super().__init__(threads, key)
        self.set_vocabulary(vocabulary)

    def capabilities(self):
        return frozenset({"en", "cpu", "final", "force_language", "vocabulary"})

    def _options(self):
        return (self.hotwords,)

    def set_vocabulary(self, entries):
        from .context import MAX_ENTRIES, prepare

        try:
            context = prepare(entries, limit=MAX_ENTRIES)
            if context.entries != tuple(entries):
                raise ValueError
        except (TypeError, ValueError):
            raise RecognitionError("Invalid or oversized Qwen vocabulary") from None
        self.hotwords = context.csv

    def _load(self, path):
        import sherpa_onnx

        validate(path, key=self.key)
        return sherpa_onnx.OfflineRecognizer.from_qwen3_asr(
            conv_frontend=str(path / "conv_frontend.onnx"),
            encoder=str(path / "encoder.int8.onnx"),
            decoder=str(path / "decoder.int8.onnx"),
            tokenizer=str(path),
            num_threads=self.threads,
            provider="cpu",
            max_total_len=512,
            max_new_tokens=128,
            temperature=1e-6,
            seed=42,
        )

    def _decode(self, engine, audio, start_frame, session, segment, hotwords):
        x = np.frombuffer(audio, "<f4").astype("f", copy=False)
        # Avoid native truncation of the audio prefix or exhausted generation budget.
        if len(x) > (16 if hotwords else 35) * RATE or not np.isfinite(x).all():
            raise ValueError("Invalid Qwen segment")
        stream = engine.create_stream()
        stream.set_option("language", "English")
        stream.set_option("hotwords", hotwords)
        stream.accept_waveform(RATE, x)
        engine.decode_stream(stream)
        result = stream.result
        if len(result.tokens) >= 128:
            raise ValueError("Qwen generation limit reached")
        return Result(
            result.text, start_frame / RATE, (start_frame + len(x)) / RATE, True, session, segment
        )


def _whisper(threads, key):
    from .whisper import Whisper

    return Whisper(threads, key)


PROVIDERS = {"sherpa-onnx": Parakeet, "whisper.cpp": _whisper}


def create(key=DEFAULT, threads=1, *, language="en", vocabulary=()):
    if (
        key not in CATALOG
        or not 1 <= threads <= 8
        or language != "en"
        or (vocabulary and not CATALOG[key].contextual)
    ):
        raise RecognitionError("Unsupported model, language, thread count or vocabulary")
    if CATALOG[key].contextual:
        return Qwen(threads, key, vocabulary)
    factory = PROVIDERS.get(CATALOG[key].provider)
    if factory is None:
        raise RecognitionError("Unsupported recognition provider")
    return factory(threads, key)
