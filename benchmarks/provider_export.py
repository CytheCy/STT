"""Merge aggregate-only analysis outputs from the documented evaluation into one JSON report."""

import json
import re
import sys
from pathlib import Path

from stt.recognition.models import CATALOG


def replay(path):
    ready, *lines = path.read_text().splitlines()
    columns = ["cycles", "segments", "input_s", "wall_s", "worker_mib", "decode_cpu_s"]
    return dict(
        ready=json.loads(ready),
        sample_columns=columns,
        samples=[list(map(float, line.split())) for line in lines],
    )


def virtual(path):
    lines = path.read_text().splitlines()

    def fields(label):
        line = next(row for row in lines if row.startswith(label))
        return [
            float(n)
            for n in re.findall(
                r"(?<![A-Za-z0-9])\d+(?:\.\d+)?",
                line[len(label) :].replace("np.float64", "").replace("p95", ""),
            )
        ]

    warm = fields("Warm endpoints")
    peak = fields("Peak tree MiB")
    return dict(
        warm_endpoint_s=warm[:4],
        commits=warm[4],
        inference_s=warm[5:],
        peak_tree_mib=peak[0],
        queued_s=peak[1],
        typed=peak[2],
        typing_p95_ms=peak[3],
        errors=fields("Word errors per delivery"),
        loaded_tree_mib=fields("Loaded idle MiB")[0],
        load_s=fields("Load ")[0],
        first_s=fields("Load ")[1],
    )


def export(folder):
    def rows(name):
        return list(map(json.loads, (folder / name).read_text().splitlines()))

    report = json.loads((folder / "comparison-all").read_text())
    for key, model in report["models"].items():
        spec = CATALOG[key]
        model.update(
            name=spec.name,
            source=spec.url or "Local whisper-quantize from distil-f16",
            license=spec.license,
            provider=spec.provider,
        )
        if key == "parakeet-v3":
            model["performance"]["warning"] = (
                "Two intentional scheduling suspensions in corpus run. Use separate CPU sweep."
            )
        if (folder / ("pipe-" + key)).is_file():
            model["virtual"] = virtual(folder / ("pipe-" + key))
        if key.startswith("parakeet"):
            model["replay"] = replay(folder / ("replay-" + key[-2:]))
        if (folder / ("safety-" + key)).is_file():
            model["safety"] = rows("safety-" + key)
    report.update(
        cpu_sweep=rows("cpu") + rows("cpu-whisper"),
        detector=json.loads((folder / "vad").read_text()),
        switch=rows("switch"),
    )
    return report


if __name__ == "__main__":
    print(json.dumps(export(Path(sys.argv[1])), indent=2, allow_nan=False))
