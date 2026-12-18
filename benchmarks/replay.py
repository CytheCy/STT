"""Accelerated sequential replay, with a bounded in-flight window and real worker."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from recognize import pcm

from stt.recognition.models import CATALOG, DEFAULT, path_for
from stt.settings import SPEECH


def replay(path, count, threads=SPEECH["threads"], model=DEFAULT):
    audio = b"".join(pcm(path)) + bytes(64000)
    with subprocess.Popen(
        [sys.executable, "-I", "-m", "stt.recognition.worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as p:

        def send(*fields, data=b""):
            p.stdin.write(json.dumps(fields).encode() + b"\n" + data)
            p.stdin.flush()

        send(str(path_for(model)), dict(SPEECH, threads=threads, model=model))
        ready = json.loads(p.stdout.readline())
        assert ready["kind"] == "ready" and ready["model"] == model
        print(json.dumps(ready), flush=True)
        cpu = 0
        start = perf_counter()
        seen = 0
        first = None
        for i in range(count):
            before = seen
            for j in range(0, len(audio), 64000):
                block = audio[j : j + 64000]
                send("replay", len(block), False, data=block)
                while True:
                    msg = json.loads(p.stdout.readline())
                    if msg["kind"] == "ack":
                        break
                    if msg["kind"] == "result":
                        assert msg["segment"] == seen and msg["text"]
                        cpu += msg["cpu"]
                        seen += 1
            if first is None:
                first = seen
            assert seen - before == first and first > 0
            if i % 20 == 0 or i == count - 1:
                rss = (
                    int(Path(f"/proc/{p.pid}/statm").read_text().split()[1])
                    * os.sysconf("SC_PAGE_SIZE")
                    / 2**20
                )
                print(
                    i + 1,
                    seen,
                    (i + 1) * len(audio) / 64000,
                    perf_counter() - start,
                    rss,
                    cpu,
                    flush=True,
                )
        send("replay", 0, True)
        final = json.loads(p.stdout.readline())
        assert final["kind"] == "ack" and final["final"] and final["next_id"] == seen
        p.stdin.close()
        assert p.wait() == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("count", type=int)
    parser.add_argument("--model", choices=CATALOG, default=DEFAULT)
    parser.add_argument("--threads", type=int, choices=range(1, 9), default=SPEECH["threads"])
    args = parser.parse_args()
    replay(args.file, args.count, args.threads, args.model)
