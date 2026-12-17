"""Text-only one-opportunity scoring, plus optional replay of existing speech JSON."""

import json
import sys
from collections import Counter
from pathlib import Path

from vocabulary_cases import TERMS

from stt.cleanup.engine import MARKUP, TECH, process
from stt.cleanup.models import profile
from stt.recognition.scoring import score
from stt.vocabulary.matching import Engine
from stt.vocabulary.models import PERSONAL, Book, Term


def catalog():
    books = {PERSONAL: Book(id=PERSONAL), "other": Book("Other", "other")}
    terms = []
    for row in TERMS.splitlines():
        name, *forms = row.split("|")
        terms.append(Term(name, tuple(forms), mode="Auto"))
    terms.extend(
        [
            Term("Crem", ("cream",), mode="Context", before="Captain", exclude="coffee"),
            Term("RedSun", ("red sun",), mode="Auto"),
            Term("Redson", ("red sun",), book="other", mode="Auto"),
        ]
    )
    terms.extend(Term(w.upper(), (w,), mode="Auto") for w in ("Ann", "Sam", "art"))
    return books, terms


def fixture():
    return Engine(*catalog(), True)


def evaluate(split):
    engine = fixture()
    count = Counter()
    for line in Path(__file__).with_name("vocabulary_cases.jsonl").read_text().splitlines():
        group, kind, x, y, hint = json.loads(line)
        if group != split:
            continue
        count["cases"] += 1
        raw = x.replace("|", " ")
        y = y.replace("|", " ")
        # Isolate the match layer. Simulate loss of eligibility for a prior edited segment.
        cut = x.index("|") if "|" in x else 0
        clean = process(raw, profile())
        out = raw
        offers = set()
        if not (MARKUP.search(raw) or TECH.search(raw) or clean.commands):
            r = engine.match(
                raw[cut:] if kind == "manual" else raw, cut=0 if kind == "manual" else cut
            )
            out = raw[:cut] + r.text if kind == "manual" else r.text
            offers = {h.term.preferred for h in r.hits if h.reason == "one edit"}
            if kind == "conflict":
                count["conflicts_flagged"] += any(h.reason == "conflict" for h in r.hits)
        count[kind] += 1
        count[kind + "_ok"] += out == y
        count[kind + "_applied"] += out != raw
        count["expected"] += raw != y
        count["changed"] += raw != out
        count["correct"] += raw != out and y == out
        count["negative"] += raw == y
        count["false"] += raw == y and raw != out
        count["words"] += score(y, out)["words"]
        count["errors"] += score(y, out)["errors"]
        count["original"] += score(y, raw)["errors"]
        count["misses"] += out != y
        if kind == "approx":
            count["wanted"] += bool(hint)
            count["offers"] += len(offers)
            count["hits"] += hint in offers
    return dict(count)


def genuine(path):
    # Known reference names, no transcript-dependent alternative spellings.
    engine = Engine(
        {PERSONAL: Book(id=PERSONAL)}, [Term(n, mode="Auto") for n in ("Bertie", "Nelly")]
    )
    counts = Counter()
    for row in json.loads(Path(path).read_text())["results"]:
        source = Path(row["file"])
        if row["mode"] != "Clean Dictation" or not source.stem[0].isdigit():
            continue
        ref = source.with_suffix(".txt").read_text()
        out = engine.match(row["text"])
        counts["clips"] += 1
        counts["words"] += row["words"]
        counts["before"] += row["errors"]
        counts["after"] += score(ref, out.text)["errors"]
        counts["changes"] += len(out.hits)
        for name in ("Bertie", "Nelly"):
            counts["targets"] += ref.count(name)
            counts["matches"] += min(ref.count(name), out.text.count(name))
    return counts


if __name__ == "__main__":
    for split in ("train", "dev", "held"):
        print(split, evaluate(split))
    if len(sys.argv) > 1:
        print(genuine(sys.argv[1]))
