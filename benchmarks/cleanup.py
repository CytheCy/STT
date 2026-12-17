"""Frozen text fixtures. Every fourth row in each section is held out."""

import re
from collections import Counter
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from stt.cleanup.engine import process
from stt.cleanup.models import CLEAN, profile
from stt.recognition.scoring import score


def cases():
    for line in Path(__file__).with_name("cleanup.txt").read_text().splitlines():
        if re.fullmatch(r"\[\w+\]", line):
            group = line[1:-1]
            index = 0
            continue
        index += 1
        prev, _, source = line.replace("\\n", "\n").rpartition("^")
        raw, sep, expected = source.partition("=>")
        target = expected.rstrip(" ") if sep else raw
        name = group if group in ("Fiction", "Verbatim") else CLEAN
        yield group, index % 4 == 0, name, prev, raw, target


def evaluate(held):
    totals = Counter()
    groups = Counter()
    failures = []
    for group, split, name, prev, raw, target in cases():
        if split != held or group == "manual":
            continue
        r = process(raw, profile(name), previous=prev)
        received = "@" + r.operations[0] if r.operations else r.text
        correct = received == target
        totals["cases"] += 1
        totals["exact"] += correct
        groups[group] += correct
        if not correct:
            failures.append((group, raw, received, target))
        if raw == target:
            totals["protected"] += 1
            totals["unwanted"] += not correct
        if received != raw and not r.operations:
            totals["changed"] += 1
            totals["right_changes"] += correct
        if group in ("format", "explicit", "literal", "edit") or (
            group == "Fiction" and raw != target
        ):
            totals["commands"] += 1
            totals["successful"] += correct and bool(r.commands)
        else:
            totals["negative"] += 1
            totals["false_activation"] += bool(r.commands)
        for rule in ("repeat", "filler"):
            used = any(c.rule == rule for c in r.applied)
            expected = group == rule or (
                rule == "filler" and group == "repeat" and ("uh" in raw or "um" in raw)
            )
            totals[rule + "_expected"] += expected
            totals[rule + "_applied"] += used
            totals[rule + "_correct"] += used and expected and correct
        if group != "edit":
            for label, text in [("original", raw), ("processed", received)]:
                s = score(target, text)
                totals[label + "_errors"] += s["errors"]
            totals["words"] += s["words"]
    return dict(totals), dict(groups), failures


def timings():
    samples = [
        (profile(name), prev, raw) for group, _, name, prev, raw, _ in cases() if group != "manual"
    ]
    elapsed = []
    for _ in range(50):
        for policy, prev, raw in samples:
            start = perf_counter_ns()
            process(raw, policy, previous=prev)
            elapsed.append((perf_counter_ns() - start) / 1e6)
    print("samples, median/p95 ms", len(elapsed), np.percentile(elapsed, [50, 95]))


if __name__ == "__main__":
    for held in (False, True):
        print("Held out" if held else "Development", evaluate(held))
    timings()
