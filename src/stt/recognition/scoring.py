"""Case-insensitive word alignment with separate surface-form diagnostics."""

import re


def tokens(text):
    return re.findall(r"([\w]+(?:'[\w]+)*)([.,!?;:]*)", text.replace("’", "'"))


def score(reference, hypothesis, *, aligned=None):
    a, b = tokens(reference), tokens(hypothesis)
    n, m = len(a), len(b)
    if (n + 1) * (m + 1) > 25_000_000:
        raise ValueError("Score shorter reference clips individually.")
    trace = [bytearray([2]) * (m + 1)]
    row = list(range(m + 1))
    for i, (word, _) in enumerate(a, 1):
        prev, row = row, [i]
        steps = bytearray([1])
        for j, (other, _) in enumerate(b, 1):
            options = (
                prev[j - 1] + (word.casefold() != other.casefold()),
                prev[j] + 1,
                row[-1] + 1,
            )
            best = min(options)
            row.append(best)
            steps.append(options.index(best))
        trace.append(steps)
    sub, missing, extra = [], [], []
    matches = case = punct = sites = 0
    i, j = n, m
    while i or j:
        op = trace[i][j]
        if op == 1:
            i -= 1
            missing.append(a[i][0])
        elif op == 2:
            j -= 1
            extra.append(b[j][0])
        else:
            i -= 1
            j -= 1
            x, p = a[i]
            y, q = b[j]
            if x.casefold() != y.casefold():
                sub.append([x, y])
            else:
                if aligned is not None:
                    aligned.append((i, j))
                matches += 1
                case += x == y
                if p or q:
                    sites += 1
                    punct += p == q
    return dict(
        words=n,
        errors=row[-1],
        wer=row[-1] / n if n else None,
        substitutions=sub[::-1],
        deletions=missing[::-1],
        insertions=extra[::-1],
        matched=matches,
        case_correct=case,
        punctuation_sites=sites,
        punctuation_correct=punct,
        capitalization=case / matches if matches else None,
        punctuation=punct / sites if sites else None,
    )


def punctuation_counts(reference, hypothesis):
    """Anchor each mark to a word and side. Unmatched words cannot earn a hit."""
    from collections import Counter

    def sites(text):
        words = []
        marks = Counter()
        for i, m in enumerate(re.finditer(r"\w+(?:['’]\w+)*", text)):
            words.append(m[0].replace("'", "").replace("’", ""))
            for k, c in enumerate(m[0]):
                if c in "'’":
                    marks[i, k, "apostrophe"] += 1
            for c in reversed(text[: m.start()]):
                if c not in "“‘\"'":
                    break
                marks[i, -1, "quote"] += 1
            for c in text[m.end() :]:
                if c not in ".,!?;:…”’\"'":
                    break
                marks[i, -2, "quote" if c in "”’\"'" else c] += 1
        return " ".join(words), marks

    a, gold = sites(reference)
    b, found = sites(hypothesis)
    pairs = []
    score(a, b, aligned=pairs)
    match = dict(pairs)
    result = {}
    for (i, k, c), n in gold.items():
        row = result.setdefault(c, [0, 0, 0])
        row[0] += min(n, found[match.get(i), k, c])
        row[1] += n
    for (_, _, c), n in found.items():
        result.setdefault(c, [0, 0, 0])[2] += n
    return result
