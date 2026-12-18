"""Local WAV benchmark. Detailed output contains transcripts. No microphone access."""

import argparse
import asyncio
import json
import resource
import time
import wave
from pathlib import Path

import numpy as np

from stt.audio.pcm import RATE, Converter, Format
from stt.recognition.models import CATALOG, DEFAULT, path_for
from stt.recognition.pipeline import Phrase, Segmenter, detector, reconcile
from stt.recognition.provider import create
from stt.recognition.scoring import punctuation_counts, score
from stt.settings import SPEECH

clock = time.perf_counter


def pcm(path):
    with wave.open(str(path)) as f:
        width = f.getsampwidth()
        fmt = Format(
            f.getframerate(),
            f.getnchannels(),
            {1: "UInt8", 2: "Int16", 3: "Int32", 4: "Int32"}[width],
        )
        c = Converter(fmt)
        while True:
            data = f.readframes(max(1, fmt.rate // 50))
            if width == 3:
                x = np.zeros((len(data) // 3, 4), "u1")
                x[:, 1:] = np.frombuffer(data, "u1").reshape(-1, 3)
                data = x.tobytes()
            elif width > 1:
                data = np.frombuffer(data, f"<i{width}").astype(f"i{width}", copy=False).tobytes()
            yield c.feed(data, last=not data).astype("<f4", copy=False).tobytes()
            if not data:
                return


def phrases(vad, opts, audio):
    if not vad:
        yield Phrase(audio, 0)
        return
    pipe = Segmenter(vad, opts)
    for i in range(0, len(audio), 1280):
        yield from pipe.feed(audio[i : i + 1280])
    yield from pipe.feed(b"", True)


async def run(args):
    paths = sorted(p for arg in args.files for p in (arg.rglob("*.wav") if arg.is_dir() else [arg]))
    if not paths:
        raise ValueError("Provide WAV files or a directory")
    model = path_for(args.model)
    opts = dict(SPEECH, threads=args.threads)
    t = clock()
    engine = create(args.model, args.threads)
    await engine.load(model)
    vad = detector(model, opts)
    init = clock() - t
    rows = []
    for path in paths:
        ref = path.with_suffix(".txt")
        audio = b"".join(pcm(path))
        duration = len(audio) / (4 * RATE)
        if not duration:
            raise ValueError("Empty WAV")
        for mode in ["direct", "stream"] if args.mode == "both" else [args.mode]:
            if mode == "direct" and duration > 60 and not args.long_direct:
                raise ValueError(
                    "Long direct decode may exhaust memory. Use --mode stream or --long-direct."
                )
            times = []
            output = []
            metadata = []
            cpu = time.process_time()
            t = clock()
            for phrase in phrases(vad if mode == "stream" else None, opts, audio):
                start = clock()
                async for r in engine.submit(phrase.audio, phrase.start):
                    times.append(clock() - start)
                    output.append(reconcile(r, phrase))
                    metadata.append(
                        dict(
                            start=r.start, end=r.end, words=r.words, overlap=phrase.left is not None
                        )
                    )
            elapsed = clock() - t
            row = dict(
                file=str(path),
                mode=mode,
                duration=duration,
                seconds=elapsed,
                cpu=time.process_time() - cpu,
                rtf=elapsed / duration,
                decode=times,
                text=" ".join(output).strip(),
            )
            variants = [row]
            if args.profiles and mode == "stream":
                from stt.cleanup.engine import process
                from stt.cleanup.models import PROFILES, profile

                for name in PROFILES:
                    policy = profile(name)
                    cleaned = pending = ""
                    operations = []
                    rules = []
                    for part, meta in zip(output, metadata, strict=True):
                        r = process(part, policy, previous=cleaned, metadata=meta, pending=pending)
                        operations.extend(r.operations)
                        rules.extend(c.rule for c in r.applied)
                        cleaned += r.text
                        pending = r.pending
                    variants.append(
                        dict(row, mode=name, text=cleaned, operations=operations, rules=rules)
                    )
            for variant in variants:
                if ref.exists():
                    reference = ref.read_text(encoding="utf-8")
                    variant.update(score(reference, variant["text"]))
                    if args.profiles:
                        variant["marks"] = punctuation_counts(reference, variant["text"])
                rows.append(variant)
    await engine.unload()
    report = dict(
        model=args.model,
        threads=args.threads,
        load=init,
        peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        results=rows,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(f"Load {init:.3f}s, peak {report['peak_mib']:.1f} MiB")
        for row in rows:
            print(
                row["file"], row["mode"], f"{row['seconds']:.3f}s RTF {row['rtf']:.3f}", row["text"]
            )
            for field in (
                "wer",
                "substitutions",
                "deletions",
                "insertions",
                "punctuation",
                "capitalization",
            ):
                if field in row:
                    print(field, row[field])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", type=Path, nargs="+")
    p.add_argument("--model", choices=CATALOG, default=DEFAULT)
    p.add_argument("--threads", type=int, choices=range(1, 9), default=SPEECH["threads"])
    p.add_argument("--mode", choices=["direct", "stream", "both"], default="both")
    p.add_argument(
        "--profiles",
        action="store_true",
        help="Score segmented outputs by built-in profile and factory Custom",
    )
    p.add_argument("--json", action="store_true")
    p.add_argument("--long-direct", action="store_true")
    asyncio.run(run(p.parse_args()))
