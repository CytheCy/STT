"""Private pipe protocol. Parent sends one header and PCM payload per acknowledgement."""

import asyncio
import json
import resource
import sys
from time import perf_counter, process_time

from .models import CATALOG, DEFAULT
from .pipeline import Segmenter, detector, reconcile
from .provider import Parakeet, create


def send(kind, **fields):
    print(json.dumps(dict(kind=kind, **fields)), flush=True)


async def serve():
    from pathlib import Path

    source = sys.stdin.buffer
    path, opts = json.loads(source.readline())
    key = opts.get("model", DEFAULT)
    spec = CATALOG[key]
    engine = create(key, opts["threads"]) if "model" in opts else Parakeet(opts["threads"])
    if opts.get("vocabulary"):
        engine.set_vocabulary(opts["vocabulary"])
    path = Path(path).resolve()
    start = perf_counter()
    await engine.load(path)
    vad = detector(path, opts)
    send(
        "ready",
        seconds=perf_counter() - start,
        model=key,
        provider=spec.provider,
        version=engine.runtime_version if "model" in opts else spec.runtime,
        capabilities=sorted(engine.capabilities()) if "model" in opts else [],
    )
    current = None
    while header := source.readline():
        session, size, final, *restart = json.loads(header)
        if not isinstance(size, int) or not 0 <= size <= 60 * 64000 or size % 4:
            raise ValueError("Invalid PCM length")
        if current != session:
            vad.reset()
            pipeline = Segmenter(vad, opts)
            current = session
            number = 0
            vad_time = 0
        audio = source.read(size)
        if len(audio) != size:
            break
        received = perf_counter()
        if restart == ["direct"]:
            if not size:
                raise ValueError("Invalid direct request")
            async for result in engine.submit(audio, 0):
                send("direct", session=session, text=result.text, seconds=perf_counter() - received)
            continue
        if restart:
            number, checkpoint = restart
            audio = pipeline.restore(checkpoint, audio)
        started = perf_counter()
        for phrase in pipeline.feed(audio, final):
            endpoint = perf_counter()
            vad_time += endpoint - started
            send("processing", session=session)
            t = perf_counter()
            cpu = process_time()
            async for r in engine.submit(phrase.audio, phrase.start, session, number):
                decoded = perf_counter()
                text = reconcile(r, phrase)
                reconciled = perf_counter()
                send(
                    "result",
                    received_at=received,
                    delivered_at=reconciled,
                    detection=vad_time,
                    inference=decoded - t,
                    reconciliation=reconciled - decoded,
                    recognition_queue=t - endpoint,
                    endpoint_frame=pipeline.start + len(pipeline.data) // 4,
                    forced=phrase.right is not None,
                    session=session,
                    segment=number,
                    start=r.start,
                    end=r.end,
                    text=text,
                    raw=r.text,
                    overlap=phrase.left is not None,
                    checkpoint=pipeline.checkpoint(),
                    words=r.words,
                    segments=r.segments,
                    cpu=process_time() - cpu,
                    peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                    seconds=perf_counter() - t,
                )
                number += 1
                del r
            del phrase
            started = perf_counter()
            vad_time = 0
        vad_time += perf_counter() - started
        del audio
        send(
            "ack",
            session=session,
            speech=pipeline.active,
            final=final,
            checkpoint=pipeline.checkpoint(),
            next_id=number,
        )
    await engine.unload()


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        asyncio.run(serve())
    except Exception:
        send("error")
        sys.exit(1)
