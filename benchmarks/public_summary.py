"""Validate sample membership and emit only aggregate public metrics."""

import hashlib
import json
import sys
from pathlib import Path


def summarize(rows):
    words = sum(r["words"] for r in rows)
    errors = sum(r["errors"] for r in rows)
    return dict(
        n=len(rows),
        words=words,
        errors=errors,
        wer=errors / words if words else None,
        substitutions=sum(len(r["substitutions"]) for r in rows),
        deletions=sum(len(r["deletions"]) for r in rows),
        insertions=sum(len(r["insertions"]) for r in rows),
        requests=sum(len(r["decode"]) for r in rows),
        empty=sum(not r["text"].strip() for r in rows),
        seconds=sum(r["duration"] for r in rows),
    )


def aggregate(root):
    manifest = Path(__file__).with_name("public_manifest.jsonl")
    expected = {}
    for line in manifest.read_text().splitlines():
        group, name, _, _, wav, txt = json.loads(line)
        for suffix, sha in [(".wav", wav), (".txt", txt)]:
            if hashlib.sha256((root / group / (name + suffix)).read_bytes()).hexdigest() != sha:
                raise ValueError("Fixture changed")
        expected.setdefault(group, set()).add(name)
    report = {}
    for group, ids in expected.items():
        rows = json.loads((root / (group + ".json")).read_text())["results"]
        report[group] = {}
        for mode in ["direct", "stream", "Clean Dictation"]:
            data = [r for r in rows if r["mode"] == mode]
            if len(data) != len(ids) or {Path(r["file"]).stem for r in data} != ids:
                raise ValueError("Incomplete benchmark")
            report[group][mode] = {
                "all": summarize(data),
                "under_3s": summarize([r for r in data if r["duration"] < 3]),
                "over_10s": summarize([r for r in data if r["duration"] > 10]),
            }
    return report


if __name__ == "__main__":
    print(json.dumps(aggregate(Path(sys.argv[1])), indent=2))
