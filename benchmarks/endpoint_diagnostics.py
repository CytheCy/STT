"""Detector-only AMI audit. No acoustic model, model tuning or transcript output."""

import json
import sys
from collections import Counter
from pathlib import Path

from compare_models import boundaries, inputs
from provider_summary import overlap
from recognize import pcm

from stt.recognition.models import location
from stt.recognition.pipeline import detector
from stt.recognition.scoring import tokens
from stt.settings import SPEECH


def audit(root):
    labels = overlap()
    variants = dict(
        baseline={},
        minimum64=dict(minimum=64),
        sensitivity70=dict(sensitivity=70),
        both=dict(sensitivity=70, minimum=64),
    )
    settings = {k: dict(SPEECH, **v) for k, v in variants.items()}
    engines = {k: detector(location(), o) for k, o in settings.items()}
    data = {g: Counter() for g in ("ihm", "sdm")}
    for g, n in inputs(root):
        if g not in data:
            continue
        stats = data[g]
        audio = b"".join(pcm(root / g / (n + ".wav")))
        words = tokens((root / g / (n + ".txt")).read_text())
        cuts = {k: boundaries(audio, engines[k], o) for k, o in settings.items()}
        stats["files"] += 1
        stats["overlap"] += (g, n) in labels
        if not cuts["baseline"]:
            stats["rejected"] += 1
            stats["rejected_words"] += len(words)
            stats["under_1s"] += len(audio) < 64000
            stats["under_150ms"] += len(audio) < 9600
            stats["one_word"] += len(words) == 1
            stats["overlap_rejected"] += (g, n) in labels
            for key, requests in cuts.items():
                stats[key + "_new_request"] += bool(requests)
        else:
            for key, requests in cuts.items():
                stats[key + "_lost_request"] += not requests
    return data


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), indent=2))
