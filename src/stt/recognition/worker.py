"""Private pipe protocol. Parent sends one header and PCM payload per acknowledgement."""

import asyncio
import json
import sys
from time import perf_counter

from .pipeline import Segmenter, detector, reconcile
from .provider import Parakeet


def send(kind, **fields):
    print(json.dumps(dict(kind=kind, **fields)), flush=True)


async def serve():
    from pathlib import Path

    source = sys.stdin.buffer
    path, opts = json.loads(source.readline())
    engine = Parakeet(opts["threads"])
    path = Path(path)
    start = perf_counter()
    await engine.load(path)
    vad = detector(path, opts)
    send("ready", seconds=perf_counter() - start)
    current = None
    while header := source.readline():
        session, size, final, *restart = json.loads(header)
        if current != session:
            vad.reset()
            pipeline = Segmenter(vad, opts)
            current = session
            number = 0
        audio = source.read(size)
        if len(audio) != size:
            break
        if restart:
            number, checkpoint = restart
            audio = pipeline.restore(checkpoint, audio)
        for phrase in pipeline.feed(audio, final):
            send("processing", session=session)
            t = perf_counter()
            async for r in engine.submit(phrase.audio, phrase.start, session, number):
                send(
                    "result",
                    session=session,
                    segment=number,
                    start=r.start,
                    end=r.end,
                    text=reconcile(r, phrase),
                    raw=r.text,
                    overlap=phrase.left is not None,
                    checkpoint=pipeline.checkpoint(),
                    words=r.words,
                    seconds=perf_counter() - t,
                )
                number += 1
                del r
            del phrase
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
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        asyncio.run(serve())
    except Exception:
        send("error")
        sys.exit(1)
