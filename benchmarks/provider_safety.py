"""Synthetic non-speech and controlled genuine-speech checks. Never dispatch a command."""

import argparse
import asyncio
import json
from pathlib import Path

import numpy as np
from conditions import variations
from recognize import pcm, phrases

from stt.cleanup.engine import process
from stt.recognition.models import CATALOG, path_for
from stt.recognition.pipeline import Phrase, detector, reconcile
from stt.recognition.provider import create
from stt.recognition.scoring import score, tokens
from stt.settings import SPEECH


def sources(folder):
    t = np.arange(48000) / 16000
    rng = np.random.default_rng(51)
    noise = rng.standard_normal(len(t))
    hum = np.sin(2 * np.pi * 60 * t)
    yield "fan_proxy", 0.012 * hum + 0.006 * np.sin(2 * np.pi * 130 * t) + 0.002 * noise, ""
    yield "ac_proxy", 0.01 * hum + 0.01 * np.convolve(noise, np.ones(30) / 30, "same"), ""
    clicks = np.zeros_like(t)
    for start in rng.integers(0, len(t) - 400, 14):
        clicks[start : start + 400] = (
            noise[start : start + 400] * np.exp(-np.arange(400) / 70) * 0.1
        )
    yield "keys_proxy", clicks, ""
    for name in ("noise", "tone", "silence", "short", "1995-1836-0002"):
        x = np.frombuffer(b"".join(pcm(folder / (name + ".wav"))), "<f4")
        ref = (folder / (name + ".txt")).read_text()
        yield name, x, ref
        if name == "1995-1836-0002":
            for title, data in variations(x):
                if title in ("abrupt", "clip", "pause900", "noise10"):
                    yield title, data, ref


async def run(args):
    path = path_for(args.model)
    engine = create(args.model, 4)
    await engine.load(path)
    vad = detector(path, SPEECH)
    for tuned in [False, True] if hasattr(engine, "suppress") else [False]:
        if tuned:
            engine.suppress = True
        for name, x, ref in sources(args.folder):
            if tuned and name not in {"silence", "noise", "tone", "short", "1995-1836-0002"}:
                continue
            audio = x.astype("<f4").tobytes()
            parts = list(phrases(vad, SPEECH, audio))
            for mode, blocks in [("direct", [Phrase(audio, 0)]), ("stream", parts)]:
                if tuned and mode == "stream":
                    continue
                texts = []
                commands = 0
                for p in blocks:
                    async for result in engine.submit(p.audio, p.start):
                        text = reconcile(result, p)
                        texts.append(text)
                        commands += len(process(text).commands)
                text = " ".join(texts)
                counts = score(ref, text)
                words = [s.lower() for s, _ in tokens(text)]
                print(
                    json.dumps(
                        dict(
                            model=args.model,
                            suppress=tuned,
                            case=name,
                            mode=mode,
                            segments=len(blocks),
                            words=counts["words"],
                            errors=counts["errors"],
                            empty=not text.strip(),
                            insertions=len(counts["insertions"]),
                            deletions=len(counts["deletions"]),
                            commands=commands,
                            terminal_marks=sum(text.count(k) for k in ".!?"),
                            repeated_trigram=any(
                                words[i : i + 3] == words[i + 3 : i + 6]
                                for i in range(len(words) - 5)
                            ),
                            non_ascii_letters=sum(c.isalpha() and not c.isascii() for c in text),
                        )
                    ),
                    flush=True,
                )
    await engine.unload()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("model", choices=CATALOG)
    asyncio.run(run(parser.parse_args()))
