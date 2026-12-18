"""Paired contextual scoring on the Lab's existing lexical alignment."""

from collections import Counter

from .metrics import WORD, normalized, prf, ratio, terms


def bias(reference, hypothesis, vocabulary, score):
    """Exact aligned spellings. Extras include repeated and misplaced terms."""
    ref, hyp = map(normalized, (reference, hypothesis))
    words, other = (list(WORD.finditer(text)) for text in (ref, hyp))
    mapping = {}
    i = j = 0
    errors = set()
    for _, a, b in score["alignment"]:
        if a and b and words[i][0].casefold() == other[j][0].casefold():
            mapping[i] = j
        elif a:
            errors.add(i)
        i += bool(a)
        j += bool(b)
    expected = terms(ref, hyp, vocabulary, words, other, mapping)
    predicted = terms(hyp, ref, vocabulary, other, words, {v: k for k, v in mapping.items()})
    all_sites = terms(ref, "", vocabulary, words, [], {})["missed"]
    targeted = {
        n for name, start in all_sites for n in range(start, start + len(WORD.findall(name)))
    }
    ordinary = len(words) - len(targeted)
    damage = len(errors - targeted) + score["insertions"]
    extra = predicted["total"] - expected["correct"]
    return dict(
        **prf(expected["correct"], expected["total"], predicted["total"]),
        target_sites=sorted(targeted),
        missed=expected["missed"],
        extra=predicted["missed"],
        false_per_word=ratio(extra, len(words)),
        ordinary_words=ordinary,
        ordinary_errors=damage,
        ordinary_wer=ratio(damage, ordinary),
    )


def differences(records, stage):
    """Compare identical recordings against each model’s unprompted run at this stage."""
    by_model = {}
    shared = None
    rows = []
    for r in records:
        score = r["scores"].get(stage, {})
        if "bias" not in score:
            continue
        name = r["environment"]["model"]
        before = by_model.setdefault(name, score)
        after = score["bias"]
        missing = {tuple(site) for site in after["missed"]}
        shared = missing if shared is None else shared & missing
        prompted = bool(r["configuration"].get("vocabulary"))
        if prompted and before is not score:
            old = before["bias"]
            for term, pos in sorted({tuple(site) for site in old["missed"]} - missing):
                rows.append([name, "Recovered with context", term, pos + 1])
            clean = [row for row in before["alignment"] if row[1]]
            current = [row for row in score["alignment"] if row[1]]
            sites = set(after.get("target_sites", ()))
            for i, (a, b) in enumerate(zip(clean, current, strict=True)):
                if i not in sites and a[0] == "correct" and b[0] not in ("correct", "punctuation"):
                    rows.append(
                        [name, "Ordinary word changed", a[1] + " → " + (b[2] or "—"), i + 1]
                    )
            extras = Counter(t for t, _ in after["extra"]) - Counter(t for t, _ in old["extra"])
            for term, count in extras.items():
                rows.append([name, "New false occurrence", term, f"× {count}"])
        if stage == "V":
            raw = r["scores"]["B"]["bias"]
            for term, pos in sorted({tuple(site) for site in raw["missed"]} - missing):
                rows.append([name, "Stage 4 recovery", term, pos + 1])
    for term, pos in sorted(shared or ()):
        rows.append(["All", "Missed by all", term, pos + 1])
    return rows
