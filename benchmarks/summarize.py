"""Aggregate recognize.py JSON without printing transcript contents."""

import argparse
import json
from pathlib import Path

import numpy as np


def summarize(rows):
    def total(key):
        return sum(r.get(key, 0) for r in rows)

    def fraction(a, b):
        return total(a) / total(b) if total(b) else None

    decode = [t for r in rows for t in r["decode"]]
    marks = {}
    for row in rows:
        for mark, counts in row.get("marks", {}).items():
            for key in (mark, "overall"):
                group = marks.setdefault(key, [0, 0, 0])
                for index, n in enumerate(counts):
                    group[index] += n
    return dict(
        **(
            {
                "marks": {
                    key: dict(
                        hit=h,
                        gold=g,
                        found=f,
                        precision=h / f if f else None,
                        recall=h / g if g else None,
                        f1=2 * h / (g + f),
                    )
                    for key, (h, g, f) in marks.items()
                }
            }
            if marks
            else {}
        ),
        clips=len(rows),
        duration=total("duration"),
        seconds=total("seconds"),
        cpu_cores=fraction("cpu", "seconds"),
        rtf=fraction("seconds", "duration"),
        decode_calls=len(decode),
        median_p95=np.percentile(decode, [50, 95]).tolist() if decode else None,
        references=sum("wer" in r for r in rows),
        words=total("words"),
        errors=total("errors"),
        wer=fraction("errors", "words"),
        **{
            key: sum(len(r.get(key, [])) for r in rows)
            for key in ("substitutions", "deletions", "insertions")
        },
        punctuation_sites=total("punctuation_sites"),
        punctuation=fraction("punctuation_correct", "punctuation_sites"),
        matched=total("matched"),
        capitalization=fraction("case_correct", "matched"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument(
        "--corpus-only", action="store_true", help="Include only LibriSpeech numeric file IDs"
    )
    args = parser.parse_args()
    for path in args.reports:
        report = json.loads(path.read_text())
        rows = report.pop("results")
        if args.corpus_only:
            rows = [r for r in rows if Path(r["file"]).stem[0].isdigit()]
        for mode in sorted({r["mode"] for r in rows}):
            report[mode] = summarize([r for r in rows if r["mode"] == mode])
        print(json.dumps(report))
