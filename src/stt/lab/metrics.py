"""Lab metrics. Frozen Stage 2/3 scoring remains independent."""

import re
import unicodedata
from collections import Counter

import numpy as np

WORD = re.compile(r"\w+(?:['’]\w+)*")
QUOTES = str.maketrans("’‘“”", "''\"\"")


def ratio(num, den):
    return num / den if den else None


def normalized(text):
    return unicodedata.normalize("NFC", text).translate(QUOTES)


def distance(a, b):
    """Myers bit-vector Levenshtein distance, including spaces for strict CER."""
    if len(a) > len(b):
        a, b = b, a
    if not a:
        return len(b)
    masks = {}
    for i, c in enumerate(a):
        masks[c] = masks.get(c, 0) | (1 << i)
    positive, negative, cost = -1, 0, len(a)
    top = 1 << (cost - 1)
    for c in b:
        x = masks.get(c, 0) | negative
        d = (((x & positive) + positive) ^ positive) | x
        up = negative | ~(d | positive)
        down = d & positive
        cost += bool(up & top) - bool(down & top)
        up = (up << 1) | 1
        positive = (down << 1) | ~(d | up)
        negative = d & up
    return cost


def align(a, b):
    """Minimum edit alignment, diagonal first on ties. None denotes a gap."""
    if (len(a) + 1) * (len(b) + 1) > 25_000_000:
        raise ValueError("Compare shorter passages")
    row = list(range(len(b) + 1))
    trace = [bytearray([2]) * len(row)]
    for i, x in enumerate(a, 1):
        prev, row = row, [i]
        ops = bytearray([1])
        for j, y in enumerate(b, 1):
            costs = (prev[j - 1] + (x != y), prev[j] + 1, row[-1] + 1)
            best = min(costs)
            row.append(best)
            ops.append(costs.index(best))
        trace.append(ops)
    i, j = len(a), len(b)
    out = []
    while i or j:
        op = trace[i][j]
        i -= op != 2
        j -= op != 1
        out.append((i if op != 2 else None, j if op != 1 else None))
    return out[::-1]


def prf(hit, gold, found):
    return dict(
        hits=hit,
        expected=gold,
        predicted=found,
        precision=ratio(hit, found),
        recall=ratio(hit, gold),
        f1=ratio(2 * hit, gold + found),
    )


def parse(text):
    words = list(WORD.finditer(text))
    marks = [Counter() for _ in words]
    for i, m in enumerate(words):
        for offset, c in enumerate(m[0]):
            if c == "'":
                marks[i]["apostrophe", offset] += 1
        left = m.start() - 1
        while left >= 0 and text[left] in "\"'([{":
            marks[i]["open", text[left]] += 1
            left -= 1
        end = m.end()
        while end < len(text) and text[end] in ".,:;?!…\"')]}—–-":
            marks[i]["after", text[end]] += 1
            end += 1
    return words, marks


def boundaries(words, marks):
    from stt.cleanup.engine import ABBR

    found = set()
    for i, (word, site) in enumerate(zip(words, marks, strict=True)):
        ends = {c for side, c in site if side == "after"}
        if ends & {"?", "!", "…"} or site["after", "."] > 1:
            found.add(i)
        elif "." in ends:
            if i + 1 < len(words):
                after = words[i + 1]
                if ABBR.fullmatch(word[0] + ".") or (
                    word[0].isdigit() and after[0].isdigit() and after.start() == word.end() + 1
                ):
                    continue
            found.add(i)
    return found


def terms(reference, hypothesis, targets, words, other, mapping):
    # Count occurrences at their aligned locations, including exact internal separators.
    start = {w.start(): i for i, w in enumerate(words)}
    end = {w.end(): i for i, w in enumerate(words)}
    hits = total = 0
    missed = []
    for target in sorted(set(targets)):
        if not target:
            continue
        for m in re.finditer(re.escape(normalized(target)), reference):
            if m.start() not in start or m.end() not in end:
                continue
            total += 1
            a, b = start[m.start()], end[m.end()]
            x, y = mapping.get(a), mapping.get(b)
            if (
                x is not None
                and y is not None
                and hypothesis[other[x].start() : other[y].end()] == m[0]
            ):
                hits += 1
            else:
                missed.append([target, a])
    return dict(correct=hits, total=total, accuracy=ratio(hits, total), missed=missed)


def evaluate(reference, hypothesis, preferred=(), names=(), *, alignment=False):
    strict = reference.split()
    strict_errors = distance(strict, hypothesis.split())
    chars = distance(reference, hypothesis)
    ref, hyp = map(normalized, (reference, hypothesis))
    words, p = parse(ref)
    other, q = parse(hyp)
    a, b = ([w[0].casefold() for w in seq] for seq in (words, other))
    counts = Counter()
    mapping = {}
    rows = []
    for i, j in align(a, b):
        x = words[i][0] if i is not None else ""
        y = other[j][0] if j is not None else ""
        kind = (
            "additional"
            if i is None
            else "missing"
            if j is None
            else "substitution"
            if a[i] != b[j]
            else "correct"
        )
        counts[kind] += 1
        labels = []
        if kind == "correct":
            mapping[i] = j
            if x != y:
                counts["case"] += 1
                labels.append("capitalization")
        else:
            labels.append(kind)
        pm = p[i] if i is not None else Counter()
        qm = q[j] if j is not None else Counter()
        if pm != qm:
            labels.append("punctuation")

        def display(word, marks):
            return (
                "".join(c * n for (side, c), n in marks.items() if side == "open")
                + word
                + "".join(c * n for (side, c), n in marks.items() if side == "after")
            )

        if alignment:
            rows.append([", ".join(labels) or "correct", display(x, pm), display(y, qm)])
    errors = counts["additional"] + counts["missing"] + counts["substitution"]
    marks = prf(
        sum((p[i] & q[j]).total() for i, j in mapping.items()),
        sum(c.total() for c in p),
        sum(c.total() for c in q),
    )
    gold, found = boundaries(words, p), boundaries(other, q)
    sentences = prf(
        sum(i in gold and j in found for i, j in mapping.items()), len(gold), len(found)
    )
    return dict(
        words=len(a),
        correct=counts["correct"],
        substitutions=counts["substitution"],
        deletions=counts["missing"],
        insertions=counts["additional"],
        errors=errors,
        wer=ratio(errors, len(a)),
        strict_words=len(strict),
        strict_errors=strict_errors,
        strict_wer=ratio(strict_errors, len(strict)),
        characters=len(reference),
        character_errors=chars,
        cer=ratio(chars, len(reference)),
        case_errors=counts["case"],
        capitalization=ratio(counts["correct"] - counts["case"], counts["correct"]),
        punctuation=marks,
        sentences=sentences,
        preferred=terms(ref, hyp, preferred, words, other, mapping),
        names=terms(ref, hyp, names, words, other, mapping),
        alignment=rows,
    )


def revisions(original, approved, seconds, editing, operations):
    score = evaluate(original, approved)
    n = score["words"]
    final = len(WORD.findall(approved))
    manual = sum(
        operations.get(k, 0)
        for k in ("Recognition error", "Punctuation error", "Vocabulary error", "Cleanup error")
    )
    p = score["punctuation"]
    return dict(
        operations=dict(operations),
        manual=manual,
        manual_per_1000=ratio(1000 * manual, n),
        dictated_words=n,
        approved_words=final,
        substitutions=score["substitutions"],
        deleted=score["deletions"],
        added=score["insertions"],
        punctuation_edits=p["expected"] + p["predicted"] - 2 * p["hits"],
        vocabulary_operations=operations.get("Vocabulary error", 0),
        changed_original_percent=ratio(
            100 * (score["substitutions"] + score["deletions"] + score["case_errors"]), n
        ),
        dictated_wpm=ratio(60 * n, seconds),
        accepted_wpm=ratio(60 * final, seconds + editing),
        editing_seconds=editing,
        dictation_seconds=seconds,
        editing_to_dictation=ratio(editing, seconds),
    )


def distribution(values):
    if not len(values):
        return {"n": 0}
    return dict(
        n=len(values),
        **dict(
            zip(
                ("median", "p90", "p95", "max"),
                map(float, np.percentile(values, [50, 90, 95, 100])),
                strict=True,
            )
        ),
    )
