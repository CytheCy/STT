"""Verified accelerated replay. Private intermediate JSONL contains public hypotheses."""

import argparse
import asyncio
import hashlib
import json
import os
import resource
from pathlib import Path
from time import perf_counter, process_time

from fixtures import TEXT
from recognize import pcm, phrases

from stt.cleanup.engine import process
from stt.cleanup.models import profile
from stt.recognition.models import CATALOG, path_for
from stt.recognition.pipeline import Phrase, detector, reconcile
from stt.recognition.provider import create
from stt.settings import SPEECH


def inputs(root):
    groups = {}
    for line in Path(__file__).with_name("public_manifest.jsonl").read_text().splitlines():
        g, n, _, _, wav, txt = json.loads(line)
        for ext, h in [(".wav", wav), (".txt", txt)]:
            if hashlib.sha256((root / g / (n + ext)).read_bytes()).hexdigest() != h:
                raise ValueError("Public corpus changed")
        groups.setdefault(g, []).append(n)
    # Interleave conditions so that prefixes remain useful for screening.
    for i in range(180):
        for g, names in groups.items():
            if i < len(names):
                yield g, names[i]
        if i < 12:
            yield "clips", list(TEXT)[i]
    for n in ("silence", "noise", "tone", "short", "quiet", "noisy", "continuous"):
        yield "clips", n
    for f in sorted((root / "speakers").glob("*.wav")):
        yield "speakers", f.stem


def boundaries(audio, vad, opts):
    pieces = list(phrases(vad, opts, audio))
    result = []
    for p in pieces:
        end = p.start + len(p.audio) // 4
        assert p.audio == audio[4 * p.start : 4 * end]
        result.append([p.start, end, p.left, p.right])
    return result


def frozen(audio, cuts):
    return [Phrase(audio[4 * a : 4 * b], a, left, right) for a, b, left, right in cuts]


async def measure(engine, p):
    c, t = process_time(), perf_counter()
    async for r in engine.submit(p.audio, p.start):
        return dict(
            text=reconcile(r, p), raw=r.text, wall=perf_counter() - t, cpu=process_time() - c
        )
    raise RuntimeError("Cancelled")


def rss():
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20


async def run(args):
    key = args.model
    path = path_for(key)
    opts = dict(SPEECH, threads=args.threads)
    engine = create(key, args.threads)
    if getattr(args, "context", False):
        if not args.annotated:
            raise ValueError("Use the fixed context with --annotated")
        from provider_summary import NAMES

        engine.set_vocabulary((*NAMES, "Crem", "Blue_Book", "Drawlly"))
    start = perf_counter()
    await engine.load(path)
    vad = detector(path, opts)
    init = perf_counter() - start
    policy = profile("Clean Dictation")
    rows = list(inputs(args.root))
    if args.annotated:
        rows = [("clips", n) for n in TEXT]
    elif args.screen:
        rows = rows[: args.screen] + [
            ("clips", n) for n in ("silence", "noise", "tone", "short", "noisy")
        ]
    with args.output.open("x") as out:
        for g, n in rows:
            audio = b"".join(pcm(args.root / g / (n + ".wav")))
            cuts = boundaries(audio, vad, opts)
            pieces = frozen(audio, cuts)
            direct = await measure(engine, Phrase(audio, 0))
            decoded = []
            clean = pending = ""
            for p in pieces:
                rec = direct if p.audio == audio else await measure(engine, p)
                decoded.append(rec)
                result = process(
                    rec["text"],
                    policy,
                    previous=clean,
                    metadata=dict(
                        start=p.start / 16000,
                        end=p.start / 16000 + len(p.audio) / 64000,
                        overlap=p.left is not None,
                    ),
                    pending=pending,
                )
                clean += result.text
                pending = result.pending
            row = dict(
                model=key,
                contextual=getattr(args, "context", False),
                threads=args.threads,
                init=init,
                group=g,
                id=n,
                frames=len(audio) // 4,
                cuts=cuts,
                direct=direct,
                stream=decoded,
                clean=clean,
                rss=rss(),
                peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
            )
            print(json.dumps(row), file=out, flush=True)
    await engine.unload()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("model", choices=CATALOG)
    parser.add_argument("output", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--screen", type=int)
    parser.add_argument("--annotated", action="store_true")
    parser.add_argument("--context", action="store_true")
    os.umask(0o077)
    asyncio.run(run(parser.parse_args()))
