"""Score paired public and synthetic runs. Only emit aggregate counts and timings."""

import argparse
import hashlib
import json
import platform
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from compare_models import inputs
from context_corpus import GLOSSARY, PAIRS, references
from context_run import CONDITIONS
from fixtures import TEXT
from provider_export import replay, virtual
from provider_summary import evaluate_rows, performance

from stt.cleanup.engine import process
from stt.lab.context import bias
from stt.lab.metrics import evaluate, prf, ratio
from stt.recognition.context import prepare
from stt.recognition.models import CATALOG, QWEN_FILES, files
from stt.recognition.scoring import tokens
from stt.vocabulary.matching import Engine
from stt.vocabulary.models import PERSONAL, Book, Term

# Predeclared spoken aliases, including deliberately risky automatic substitutions.
BOOKS = {PERSONAL: Book(id=PERSONAL)}
VOCAB = Engine(BOOKS, [Term(t, (alias,), mode="Auto") for t, alias, *_ in PAIRS])
SIGNALS = Engine(BOOKS, [Term(t, (alias,), mode="Suggest") for t, alias, *_ in PAIRS])


def risks(text):
    words = [w.casefold() for w, _ in tokens(text)]
    return dict(
        words_out=len(words),
        empty=int(not text.strip()),
        commands=len(process(text).commands),
        repeated=int(any(words[i : i + 3] == words[i + 3 : i + 6] for i in range(len(words) - 5))),
        other_script_proxy=int(any(c.isalpha() and not c.isascii() for c in text)),
        excessive=int(len(words) > 50),
    )


def metrics(ref, text, targets=GLOSSARY):
    s = evaluate(ref, text, alignment=True)
    b = bias(ref, text, targets, s)
    return Counter(
        {
            **risks(text),
            **{
                k: s[k]
                for k in (
                    "words",
                    "errors",
                    "case_errors",
                    "deletions",
                    "substitutions",
                    "insertions",
                    "strict_errors",
                )
            },
            **{
                k: b[k]
                for k in ("hits", "expected", "predicted", "ordinary_words", "ordinary_errors")
            },
            "false_terms": len(b["extra"]),
            "false_clips": int(bool(b["extra"])),
            "n": 1,
        }
    )


def total(rows):
    c = Counter()
    for row in rows:
        c.update(row)
    return dict(
        c,
        term=prf(c["hits"], c["expected"], c["predicted"]),
        wer=ratio(c["errors"], c["words"]),
        ordinary_wer=ratio(c["ordinary_errors"], c["ordinary_words"]),
        false_clip_rate=ratio(c["false_clips"], c["n"]),
    )


def read(path):
    return list(map(json.loads, path.read_text().splitlines()))


def second_pass(rows, trial):
    c = Counter()
    for a, b, request in rows:
        if trial == "signal" and not SIGNALS.match(a["text"]).hits:
            continue
        diff = a["scores"]["errors"] - b["scores"]["errors"]
        if trial == "oracle" and diff <= 0:
            continue
        c.update(
            dict(
                requests=1,
                seconds=request["wall"],
                net_fewer_errors=diff,
                errors_saved_on_better_clips=max(diff, 0),
                errors_added_on_worse_clips=max(-diff, 0),
                terms_recovered=max(0, b["scores"]["hits"] - a["scores"]["hits"]),
                terms_lost=max(0, a["scores"]["hits"] - b["scores"]["hits"]),
            )
        )
    return dict(c)


def synthetic(out, key):
    base = read(out / "parakeet-v2-context.jsonl")
    data = read(out / f"{key}-context.jsonl")
    refs = list(references())[: len(base)]
    assert [r["id"] for r in base] == list(range(len(refs)))
    index = {}
    safety = defaultdict(dict)
    for r in data:
        i, mode = r["id"], r["mode"]
        assert (i, mode) not in index
        index[i, mode] = r
        if isinstance(i, int):
            assert r["sha256"] == base[i]["sha256"]
        else:
            terms = metrics("", r["text"])
            safety[mode][i] = dict(risks(r["text"]), terms=terms["false_terms"], wall=r["wall"])
    assert len(safety["off"]) == 16 and safety["off"].keys() == safety["project"].keys()
    assert all(index[k, "off"]["sha256"] == index[k, "project"]["sha256"] for k in safety["off"])
    groups = defaultdict(list)
    runs = defaultdict(list)
    for i, row in enumerate(refs):
        off = index[i, "off"]
        on = index[i, "project"]
        for label, src in zip("ABCDEF", [base[i], base[i], off, on, off, on], strict=True):
            text = src["text"]
            if label in "BEF":
                text = VOCAB.match(text).text
            scores = metrics(row["reference"], text)
            runs[label].append(dict(text=text, scores=scores))
            groups[label].append(scores)
            groups[label + ("_positive" if row["positive"] else "_negative")].append(scores)
            if i % 40 < 16 and row["positive"]:
                groups[label + "_fiction"].append(scores)
    second = {}
    for label, mode in [("C", "off"), ("D", "project")]:
        pairs = [
            (a, b, index[i, mode])
            for i, (a, b) in enumerate(zip(runs["A"], runs[label], strict=True))
        ]
        second[label] = {
            trial: second_pass(pairs, trial) for trial in ("always", "signal", "oracle")
        }
    sizes = {}
    for mode, values in CONDITIONS.items():
        subset = [index[i, mode] for i in range(10)]
        c = prepare(values, limit=200)
        assert all(r["entries"] == len(c.entries) for r in subset)
        sizes[mode] = dict(
            requested=len(values),
            actual=len(c.entries),
            bytes=len(c.csv.encode()),
            median_wall=float(np.median([r["wall"] for r in subset])),
            prepare_ms=1000 * subset[0]["context_seconds"],
            supplied_false=sum(
                metrics(ref["reference"], r["text"], c.entries)["false_terms"]
                for ref, r in zip(refs[:10], subset, strict=True)
            ),
            **total(
                metrics(ref["reference"], r["text"])
                for ref, r in zip(refs[:10], subset, strict=True)
            ),
        )
    cost = {}
    for mode in ["off", "project"]:
        rows = [index[i, mode] for i in range(len(refs))]
        cost[mode] = dict(
            seconds=sum(r["wall"] for r in rows),
            peak_mib=max(r["peak"] for r in rows),
            median_wall=float(np.median([r["wall"] for r in rows])),
        )
    return dict(
        conditions={k: total(v) for k, v in groups.items()},
        second_pass=second,
        sweep=sizes,
        cost=cost,
        safety=safety,
        changed=sum(a["text"] != b["text"] for a, b in zip(runs["C"], runs["D"], strict=True)),
    )


def summarize(root, out, baseline):
    order = list(inputs(root))
    refs = {k: (root / k[0] / (k[1] + ".txt")).read_text() for k in order}
    base = {(r["group"], r["id"]): r for r in read(baseline / "parakeet-v2.jsonl")}
    assert list(base) == order

    def checked(path, expected, key):
        rows = read(path)
        assert [(r["group"], r["id"]) for r in rows] == expected
        for r, k in zip(rows, expected, strict=True):
            assert r["model"] == key and all(
                r[f] == base[k][f] for f in ("threads", "frames", "cuts")
            )
        return rows

    report = dict(
        python=platform.python_version(),
        kernel=platform.release(),
        cpu=next(
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if line.startswith("model name")
        ),
        synthetic_manifest=hashlib.sha256(
            (out / "synthetic/manifest.jsonl").read_bytes()
        ).hexdigest(),
        public_manifest=hashlib.sha256(
            Path(__file__).with_name("public_manifest.jsonl").read_bytes()
        ).hexdigest(),
        cpu_sweep=read(out / "cpu"),
        switch=read(out / "switch"),
        models={},
    )
    annotated = [("clips", n) for n in TEXT]
    for key in ("parakeet-v2", "parakeet-v3", *QWEN_FILES):
        spec = CATALOG[key]
        model = report["models"][key] = dict(
            precision=spec.precision,
            provider=spec.provider,
            version=spec.runtime,
            license=spec.license,
            source=spec.url,
            digest=spec.digest,
            download=spec.size,
            files=files(key),
            installed=sum(n for n, _ in files(key).values()),
        )
        if spec.contextual:
            screen = checked(
                out / f"{key}-screen.jsonl",
                order[:8] + [("clips", n) for n in ("silence", "noise", "tone", "short", "noisy")],
                key,
            )
            model.update(
                screen=evaluate_rows(screen[:8], base, refs),
                speed=performance(screen[:8]),
                virtual=virtual(out / f"pipe-{key}"),
                contextual=synthetic(out, key),
            )
            prompt = checked(out / f"{key}-prompt.jsonl", annotated, key)
            assert all(r["contextual"] for r in prompt)
            model["annotated_prompt"] = evaluate_rows(prompt, base, refs, True)
            model["replay"] = replay(out / f"replay-{key}")
        rows = checked((out if spec.contextual else baseline) / f"{key}.jsonl", order, key)
        assert all(not r.get("contextual") for r in rows)
        groups = defaultdict(list)
        for r in rows:
            g = r["group"]
            if g != "clips":
                groups[g].append(r)
                if g in ("ihm", "sdm") and r["frames"] < 48000:
                    groups[g + "_short"].append(r)
            elif r["id"] in TEXT:
                groups["annotated"].append(r)
        model["conditions"] = {
            k: evaluate_rows(v, base, refs, k == "annotated") for k, v in groups.items()
        }
        model["performance"] = performance(rows)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "out", "baseline"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    print(json.dumps(summarize(args.root, args.out, args.baseline), indent=2, allow_nan=False))
