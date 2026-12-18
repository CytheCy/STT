"""Accelerated controlled replay. No microphone or network. Input from fixtures.py."""

import asyncio
import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import soxr
from recognize import pcm

from stt.audio.pcm import RATE, Converter, Format
from stt.lab.metrics import distribution, evaluate
from stt.recognition.models import location
from stt.recognition.pipeline import Segmenter, detector, reconcile
from stt.recognition.provider import Parakeet
from stt.settings import SPEECH


def variations(x):
    yield "source", x
    yield "low", x * 0.05
    yield "high", x * 0.95 / max(abs(x))
    yield "clip", np.clip(x / np.quantile(abs(x), 0.98), -1, 1)
    noise = np.random.default_rng(55).standard_normal(len(x))
    for db in [20, 10, 5, 0]:
        yield (
            f"noise{db}",
            np.clip(
                x + noise * np.linalg.norm(x) / np.linalg.norm(noise) * 10 ** (-db / 20), -1, 1
            ),
        )
    yield "leading", np.pad(x, (RATE, 0))
    yield "trailing", np.pad(x, (0, RATE))
    end = np.flatnonzero(abs(x) > 0.02 * abs(x).max())[-1]
    yield "abrupt", x[: end - 1600]
    for pause in [200, 900]:
        yield f"pause{pause}", np.insert(x, len(x) // 2, np.zeros(pause * 16))
    for hz, ch in [(8000, 1), (44100, 1), (48000, 2)]:
        fmt = Format(hz, ch, "Int16")
        raw = fmt.encode(soxr.resample(x, RATE, hz))
        yield f"{hz}x{ch}", Converter(fmt).feed(raw, last=True)


async def decode(engine, x, ref, silence=None):
    parts = []
    latency = []
    raw = x.astype("<f4").tobytes()
    if silence is None:
        async for r in engine.submit(raw, 0):
            parts.append(r.text)
    else:
        opts = dict(SPEECH, silence=silence)
        pipe = Segmenter(detector(location(), opts), opts)
        for offset in range(0, len(raw) + 1280, 1280):
            for phrase in pipe.feed(raw[offset : offset + 1280], offset >= len(raw)):
                start = perf_counter()
                async for r in engine.submit(phrase.audio, phrase.start):
                    parts.append(reconcile(r, phrase))
                    latency.append((min(len(raw), offset + 1280) / 64000, perf_counter() - start))
    text = " ".join(parts).strip()
    s = evaluate(ref, text, alignment=True)
    gold = [aligned for aligned in s["alignment"] if aligned[1]]
    return dict(
        words=s["words"],
        errors=s["errors"],
        requests=len(parts),
        first_lost=int(bool(gold) and not gold[0][2]),
        last_lost=int(bool(gold) and not gold[-1][2]),
        duplicates=sum(
            "additional" in aligned[0]
            and aligned[2].casefold().strip(".,!?")
            == s["alignment"][i - 1][2].casefold().strip(".,!?")
            for i, aligned in enumerate(s["alignment"])
            if i
        ),
        final=int(bool(ref) and text[-1:] == ref[-1:]),
        extra_requests=max(0, len(parts) - 1),
    ), latency


async def run(root):
    engine = Parakeet()
    await engine.load(location())
    clips = sorted(root.glob("*-*-*.wav"))

    def read(path):
        return np.frombuffer(b"".join(pcm(path)), "<f4"), path.with_suffix(".txt").read_text()

    for silence in (300, 400, 500, 550, 650, 800):
        rows = []
        waits = []
        decodes = []
        for path in clips:
            x, ref = read(path)
            # Preserve the annotated utterance edge. Append a known silent interval.
            row, events = await decode(engine, np.pad(x, (0, 2 * RATE)), ref, silence)
            rows.append(row)
            if events:
                waits.append(1000 * (events[-1][0] - len(x) / RATE))
                decodes.append(events[-1][1] * 1000)
        print(
            json.dumps(
                dict(
                    ms=silence,
                    **{k: sum(r[k] for r in rows) for k in rows[0]},
                    edge_ms=distribution(waits),
                    decode_ms=distribution(decodes),
                    edge_plus_decode_ms=distribution(np.add(waits, decodes)),
                )
            ),
            flush=True,
        )
    for source in ("1995-1836-0002", "1089-134686-0002", "tone", "silence", "noise"):
        x, ref = read(root / (source + ".wav"))
        for name, y in variations(x) if ref else [(source, x)]:
            print(
                json.dumps(
                    dict(
                        source=source,
                        condition=name,
                        direct=(await decode(engine, y, ref))[0],
                        stream=(await decode(engine, y, ref, 550))[0],
                    )
                ),
                flush=True,
            )
    await engine.unload()


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1])))
