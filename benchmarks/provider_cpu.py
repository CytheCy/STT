"""Sequential worker load, timing, RSS and thread sweep on a public WAV. No text output."""

import argparse
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from time import perf_counter

import numpy as np
from recognize import pcm

from stt.recognition.models import CATALOG, path_for
from stt.settings import SPEECH


def sample(pid):
    proc = Path(f"/proc/{pid}")
    cpu = sum(map(int, (proc / "stat").read_text().split()[13:15])) / os.sysconf("SC_CLK_TCK")
    rss = int((proc / "statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
    return perf_counter(), cpu, rss


def run(key, threads, audio, repeats):
    started = perf_counter()
    with subprocess.Popen(
        [sys.executable, "-I", "-m", "stt.recognition.worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as p:

        def request(header, data=b""):
            p.stdin.write(json.dumps(header).encode() + b"\n" + data)
            p.stdin.flush()
            return json.loads(p.stdout.readline())

        ready = request([str(path_for(key)), dict(SPEECH, model=key, threads=threads)])
        if ready["kind"] != "ready":
            raise RuntimeError("Model initialization failed")
        elapsed = perf_counter() - started
        initial = sample(p.pid)
        stop = threading.Event()
        samples = [initial]

        def monitor():
            while not stop.wait(0.1):
                samples.append(sample(p.pid))

        worker = threading.Thread(target=monitor)
        times = []
        worker.start()
        try:
            for i in range(repeats):
                r = request([str(i), len(audio), True, "direct"], audio)
                if r["kind"] != "direct" or r["session"] != str(i) or not r["text"].strip():
                    raise RuntimeError("Missing direct result")
                times.append(r["seconds"])
        finally:
            stop.set()
            worker.join()
        samples.append(sample(p.pid))
        peak = (
            int(
                next(
                    line
                    for line in Path(f"/proc/{p.pid}/status").read_text().splitlines()
                    if line.startswith("VmHWM:")
                ).split()[1]
            )
            / 1024
        )
        before = perf_counter()
        p.stdin.close()
        assert p.wait(timeout=60) == 0
        unload = perf_counter() - before
    t, cpu, rss = np.asarray(samples).T
    rates = np.diff(cpu) / np.diff(t)
    return dict(
        model=key,
        threads=threads,
        seconds=len(audio) / 64000,
        process_ready=elapsed,
        load=ready["seconds"],
        idle_mib=initial[2],
        peak_mib=peak,
        wall=times,
        first=times[0],
        median=float(np.median(times)),
        p95=float(np.percentile(times, 95)),
        rtf=sum(times) * 64000 / len(audio) / len(times),
        cpu_percent=100 * (cpu[-1] - cpu[0]) / (t[-1] - t[0]),
        peak_cpu_percent=100 * max(rates[np.diff(t) > 0.08], default=0),
        unload=unload,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("keys", nargs="+", choices=CATALOG)
    parser.add_argument("--threads", nargs="+", type=int, default=[1, 2, 4, 6])
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--cycles", type=int, default=2)
    args = parser.parse_args()
    audio = b"".join(pcm(args.wav))
    for cycle in range(args.cycles):
        for count in args.threads:
            for model in args.keys[:: 1 if cycle % 2 == 0 else -1]:
                print(json.dumps(run(model, count, audio, args.repeat)), flush=True)
