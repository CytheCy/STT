"""Private hypotheses on fixed, external audio. Run one configuration at a time."""

import argparse
import asyncio
import hashlib
import json
import os
import resource
from pathlib import Path
from time import perf_counter, process_time

import numpy as np
from context_corpus import DISTRACTORS, GLOSSARY, IRRELEVANT, references
from provider_safety import sources
from recognize import pcm

from stt.recognition.context import prepare
from stt.recognition.models import CATALOG, path_for
from stt.recognition.provider import create

# Shared across all clips. Never construct any list from the reference being scored.
CONDITIONS = {
    "off": (),
    "project": GLOSSARY,
    "five": GLOSSARY[:5],
    "ten": GLOSSARY[:10],
    "mixed": GLOSSARY[:5] + IRRELEVANT,
    "irrelevant": IRRELEVANT,
    "similar": DISTRACTORS,
}
for count in (25, 50, 100, 200):
    fillers = tuple(f"{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(count - 5))
    CONDITIONS[str(count)] = GLOSSARY[:5] + fillers


def samples(folder, clips):
    rows = (folder / "manifest.jsonl").read_text().splitlines()
    for line, ref in zip(rows, references(), strict=True):
        row = json.loads(line)
        wav = folder / f"{ref['id']}.wav"
        digest = row.pop("sha256")
        if row != ref or hashlib.sha256(wav.read_bytes()).hexdigest() != digest:
            raise ValueError("Changed synthetic stimulus")
        yield ref["id"], b"".join(pcm(wav))
    for name, x, _ in sources(clips):
        yield name, x.astype("<f4").tobytes()
        if name == "1995-1836-0002":
            yield "partial", x[:4800].astype("<f4").tobytes()
            yield "interrupted", x[: len(x) // 2].astype("<f4").tobytes()
            yield "quiet5", (x * 0.05).astype("<f4").tobytes()
            other = np.frombuffer(b"".join(pcm(clips / "237-134500-0020.wav")), "<f4")
            yield (
                "cross_talk",
                np.clip(x + 0.4 * np.resize(other, len(x)), -1, 1).astype("<f4").tobytes(),
            )


async def run(args):
    engine = create(args.model, 4)
    await engine.load(path_for(args.model))
    cache = {}
    with args.output.open("x") as out:
        for id, audio in samples(args.folder, args.clips):
            if isinstance(id, int) and id >= args.count:
                continue
            if not isinstance(id, int) and not engine.model.contextual:
                continue
            results = {}
            modes = list(CONDITIONS) if isinstance(id, int) and id < 10 else ["off", "project"]
            for mode in modes if engine.model.contextual else ["off"]:
                when = perf_counter()
                if mode not in cache:
                    cache[mode] = prepare(CONDITIONS[mode], limit=200)
                c = cache[mode]
                if engine.model.contextual:
                    engine.set_vocabulary(c.entries)
                cost = perf_counter() - when
                if c.entries not in results:
                    t, cpu = perf_counter(), process_time()
                    r = await anext(engine.submit(audio, 0))
                    results[c.entries] = dict(
                        text=r.text, wall=perf_counter() - t, cpu=process_time() - cpu
                    )
                print(
                    json.dumps(
                        dict(
                            id=id,
                            mode=mode,
                            sha256=hashlib.sha256(audio).hexdigest(),
                            seconds=len(audio) / 64000,
                            entries=len(c.entries),
                            context_seconds=cost,
                            overflow=c.overflow,
                            bytes=len(c.csv.encode()),
                            peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                            **results[c.entries],
                        )
                    ),
                    file=out,
                    flush=True,
                )
    await engine.unload()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("clips", type=Path)
    p.add_argument("model", choices=CATALOG)
    p.add_argument("output", type=Path)
    p.add_argument("--count", type=int, default=200)
    os.umask(0o077)
    asyncio.run(run(p.parse_args()))
