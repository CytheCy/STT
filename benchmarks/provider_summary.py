"""Aggregate public-only paired results. Never emit hypotheses or references."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from compare_models import inputs
from fixtures import TEXT

from stt.lab.metrics import evaluate, prf
from stt.recognition.models import CATALOG, files
from stt.recognition.scoring import punctuation_counts, score, tokens
from stt.vocabulary.matching import Engine
from stt.vocabulary.models import PERSONAL, Book, Term

NAMES = ("Bertie", "Nelly")
VOCAB = Engine({PERSONAL: Book(id=PERSONAL)}, [Term(n, mode="Auto") for n in NAMES])


def paired(a, b):
    """Clip bootstrap, same draws for both models. Candidate minus V2, percentage points."""
    x = np.array([[y["errors"] - z["errors"], z["words"]] for z, y in zip(a, b, strict=True)])
    if len(x) < 2 or not x[:, 1].sum():
        return None
    samples = np.random.default_rng(51).integers(0, len(x), (2000, len(x)))
    diff, denom = x[samples].sum(axis=1).T
    return [float(n) for n in np.percentile(100 * diff[denom > 0] / denom[denom > 0], [2.5, 97.5])]


def marks(rows):
    counts = defaultdict(Counter)
    gold = found = hit = matched = case = right = sites = 0
    names = targets = contractions = correct = 0
    for ref, text in rows:
        m = evaluate(ref, text, names=NAMES)
        names += m["names"]["correct"]
        targets += m["names"]["total"]
        hit += m["sentences"]["hits"]
        gold += m["sentences"]["expected"]
        found += m["sentences"]["predicted"]
        pairs = []
        s = score(ref, text, aligned=pairs)
        matched += s["matched"]
        case += s["case_correct"]
        sites += s["punctuation_sites"]
        right += s["punctuation_correct"]
        for i, (word, _) in enumerate(tokens(ref)):
            if "'" in word:
                contractions += 1
                correct += i in dict(pairs)
        for mark, values in punctuation_counts(ref, text).items():
            counts[mark].update(dict(enumerate(values)))

    def rates(c):
        return prf(c[0], c[1], c[2])

    return dict(
        per_mark={m: rates(c) for m, c in counts.items()},
        overall=rates(sum(counts.values(), Counter())),
        sentences=prf(hit, gold, found),
        capitalization=[case, matched],
        legacy=[right, sites],
        names=[names, targets],
        contractions=[correct, contractions],
    )


def hypothesis(r, mode):
    if mode == "direct":
        return r["direct"]["text"]
    if mode == "clean":
        return r["clean"]
    if mode == "vocabulary":
        return VOCAB.match(r["clean"]).text
    return " ".join(p["text"] for p in r["stream"]).strip()


def evaluate_rows(rows, base, refs, annotated=False):
    result = {}
    for mode in ["direct", "stream", "clean"] + (["vocabulary"] if annotated else []):
        pairs = [(refs[r["group"], r["id"]], hypothesis(r, mode)) for r in rows]
        scores = [score(ref, text) for ref, text in pairs]
        v2 = [
            score(ref, hypothesis(base[r["group"], r["id"]], mode))
            for r, (ref, _) in zip(rows, pairs, strict=True)
        ]
        words = sum(s["words"] for s in scores)
        errors = sum(s["errors"] for s in scores)
        totals = dict(
            n=len(rows),
            words=words,
            errors=errors,
            wer=errors / words if words else None,
            empty=sum(not t for _, t in pairs),
            delta_pp_ci95=paired(v2, scores),
        )
        for k in ("substitutions", "deletions", "insertions"):
            totals[k] = sum(len(s[k]) for s in scores)
        if annotated:
            totals["marks"] = marks(pairs)
        result[mode] = totals
    return result


def cut_effect(rows, refs):
    """Partition the WER numerator by mutually exclusive observed boundary shapes."""
    groups = defaultdict(Counter)
    for r in rows:
        cuts = r["cuts"]
        if not cuts:
            category = "no_request"
        elif len(cuts) > 1:
            category = "multiple"
        else:
            start = cuts[0][0] > 0
            end = cuts[0][1] < r["frames"]
            category = {
                (True, True): "both",
                (True, False): "start_only",
                (False, True): "end_only",
                (False, False): "unchanged",
            }[start, end]
        counts = groups[category]
        counts["clips"] += 1
        ref = refs[r["group"], r["id"]]
        for mode in ("direct", "stream"):
            counts[mode] += score(ref, hypothesis(r, mode))["errors"]
    return groups


def diagnostics(rows, refs):
    total = sum(r["frames"] for r in rows)
    lengths = []
    retained = forced = none = lost = direct_loss = first = last = zero_start = zero_end = (
        non_ascii
    ) = 0
    for r in rows:
        end = 0
        for a, b, left, right in r["cuts"]:
            lengths.append((b - a) / 16000)
            retained += b - max(end, a)
            end = b
            forced += right is not None
        ref = refs[r["group"], r["id"]]
        if not r["cuts"]:
            none += 1
            lost += len(tokens(ref))
            direct_loss += score(ref, hypothesis(r, "direct"))["errors"]
        else:
            zero_start += r["cuts"][0][0] > 0
            zero_end += end < r["frames"]
        text = hypothesis(r, "stream")
        surface = evaluate(ref, text, alignment=True)
        gold = [row for row in surface["alignment"] if row[1]]
        first += bool(gold) and not gold[0][2]
        last += bool(gold) and not gold[-1][2]
        non_ascii += any(c.isalpha() and not c.isascii() for c in text)
    return dict(
        seconds=total / 16000,
        supplied_s=sum(lengths),
        unique_s=retained / 16000,
        not_supplied_pct=100 * (1 - retained / total),
        segments=len(lengths),
        median_s=float(np.median(lengths)) if lengths else None,
        under_1s=sum(t < 1 for t in lengths),
        forced=forced,
        no_request=none,
        words_no_request=lost,
        direct_errors_no_request=direct_loss,
        missing_first=first,
        missing_last=last,
        trimmed_start=zero_start,
        trimmed_end=zero_end,
        non_ascii_letter_clips=non_ascii,
    )


def overlap():
    intervals = defaultdict(list)
    for line in Path(__file__).with_name("public_manifest.jsonl").read_text().splitlines():
        group, name, _, source, *_ = json.loads(line)
        if group in ("ihm", "sdm"):
            _, meeting, _, speaker, a, b = source.split("_")
            intervals[group, meeting].append((name, speaker, int(a), int(b)))
    return {
        (g, n)
        for (g, _), events in intervals.items()
        for n, s, a, b in events
        if any(other != s and x < b and y > a for _, other, x, y in events)
    }


def performance(rows):
    direct = [r["direct"] for r in rows]
    wall = [r["wall"] for r in direct]
    return dict(
        n=len(rows),
        threads=rows[0]["threads"],
        init=rows[0]["init"],
        peak_mib=max(r["peak"] for r in rows),
        rss_first=rows[0]["rss"],
        rss_last=rows[-1]["rss"],
        first=wall[0],
        median=float(np.median(wall)),
        p95=float(np.percentile(wall, 95)),
        cpu_percent=100 * sum(r["cpu"] for r in direct) / sum(wall),
        rtf=sum(wall) * 16000 / sum(r["frames"] for r in rows),
    )


def summarize(root, folder):
    order = list(inputs(root))
    screen = order[:8] + [("clips", n) for n in ("silence", "noise", "tone", "short", "noisy")]
    refs = {key: (root / key[0] / (key[1] + ".txt")).read_text() for key in order}
    overlaps = overlap()
    result = {}
    for key, spec in CATALOG.items():
        if spec.contextual and not (folder / (key + ".jsonl")).exists():
            continue
        rows = list(map(json.loads, (folder / (key + ".jsonl")).read_text().splitlines()))
        index = {(r["group"], r["id"]): r for r in rows}
        full = key.startswith("parakeet") or spec.contextual
        if list(index) != (order if full else screen) or len(index) != len(rows):
            raise ValueError("Unexpected sample selection")
        if key == "parakeet-v2":
            base = index
        groups = defaultdict(list)
        for k, r in index.items():
            if r["model"] != key or any(r[f] != base[k][f] for f in ("frames", "cuts", "threads")):
                raise ValueError("Model, thread count or segmentation mismatch")
            g, n = k
            if g == "clips":
                groups["annotated" if n in TEXT else n].append(r)
                if n in TEXT and TEXT[n].endswith("?"):
                    groups["questions"].append(r)
            else:
                groups[g].append(r)
                if g in ("ihm", "sdm"):
                    if r["frames"] < 48000:
                        groups[g + "_short"].append(r)
                    if k in overlaps:
                        groups[g + "_overlap"].append(r)
            if k in screen[:8]:
                groups["screen_speech"].append(r)
        report = dict(
            precision=spec.precision,
            digest=spec.digest,
            bytes=sum(n for n, _ in files(key).values()),
            performance=performance(rows),
            screen_performance=performance([index[k] for k in screen[:8]]),
            conditions={},
        )
        for g, subset in groups.items():
            marked = g in ("annotated", "questions", "noisy", "short", "quiet", "continuous")
            report["conditions"][g] = dict(
                evaluate_rows(subset, base, refs, marked), diagnostics=diagnostics(subset, refs)
            )
        if full:
            for group in ("ihm", "sdm"):
                report["conditions"][group]["cut_effect"] = cut_effect(groups[group], refs)
        extended = folder / (key + "-annotated.jsonl")
        if extended.exists():
            extra = list(map(json.loads, extended.read_text().splitlines()))
            if [r["id"] for r in extra] != list(TEXT):
                raise ValueError("Incomplete annotated set")
            for r in extra:
                ref = base["clips", r["id"]]
                if (
                    r["model"] != key
                    or r["group"] != "clips"
                    or any(r[f] != ref[f] for f in ("cuts", "threads", "frames"))
                ):
                    raise ValueError("Incompatible extended data")
            report["conditions"]["annotated"] = evaluate_rows(extra, base, refs, True)
            report["conditions"]["questions"] = evaluate_rows(
                [r for r in extra if TEXT[r["id"]].endswith("?")], base, refs, True
            )
        result[key] = report
    cuts = [[g, n, r["frames"], r["cuts"]] for (g, n), r in base.items()]
    return dict(
        boundaries_sha256=hashlib.sha256(json.dumps(cuts).encode()).hexdigest(), models=result
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root, args.folder), indent=2, allow_nan=False))
