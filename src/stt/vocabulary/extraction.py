"""Streaming discovery from explicit paths. Never retain sentences."""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .matching import COMMON
from .models import key

STOP = COMMON | set(
    "but then once not only some said chapter introduction contents notes title part appendix table when how who what why which where she his her our all one two three four five now just very into through from their took looked first last again could might about above below were next under never always back little still against other another more like something nothing before between across while much long enough until around asked answered looked turned outside walked started inside".split()
)


@dataclass(frozen=True)
class Candidate:
    name: str
    count: int
    documents: int
    category: str


def tokens(line):
    line = re.sub(r"`[^`]*`|\S*[/\\]\S*|\]\([^)]*\)", " ", line)
    last = None
    for m in re.finditer(r"[^\W\d]\w*(?:[-’']\w+)*", line):
        w = m[0]
        if key(w) in STOP or len(w) > 64 or len(w) < 3:
            last = None
            continue
        head = w.istitle()
        if head and last and line[last.end() : m.start()] == " ":
            yield last[0] + " " + w, "Proper phrase"
        if w.isupper():
            yield w, "Acronym"
        elif "-" in w:
            yield w, "Hyphenated"
        elif head:
            left = line[: m.start()].rstrip()
            if left and left[-1] not in ".?!":
                yield w, "Name"
        elif not w.islower():
            yield w, "Identifier"
        elif len(w) >= 7:
            yield w, "Recurring word"
        last = m if head else None


def extract(paths, cancel, progress):
    files = set()
    for path in map(Path, paths):
        for p in path.rglob("*") if path.is_dir() else [path]:
            if cancel.is_set():
                return []
            if (
                not p.is_symlink()
                and p.is_file()
                and p.suffix.lower() in (".txt", ".md", ".markdown")
            ):
                files.add(p)
    counts = Counter()
    documents = Counter()
    for i, path in enumerate(sorted(files)):
        seen = set()
        code = False
        with path.open(encoding="utf-8-sig") as f:
            while line := f.readline(8192):
                if cancel.is_set():
                    return []
                if line.strip().startswith(("```", "~~~")):
                    code = not code
                elif not code and not line.startswith(("#", "    ", "\t")):
                    for pair in tokens(line):
                        counts[pair] += 1
                        seen.add(pair)
        documents.update(seen)
        progress(i + 1, len(files))
    return [
        Candidate(pair[0], n, documents[pair], pair[1])
        for pair, n in counts.most_common()
        if n >= 2
    ]
