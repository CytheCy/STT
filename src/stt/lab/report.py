import re
from collections import defaultdict, deque

import numpy as np

from stt.audio.analysis import db
from stt.audio.pcm import RATE
from stt.vocabulary.matching import COMMON

from .metrics import distribution, evaluate
from .passages import GUIDE
from .storage import FORMAT, METHOD, checksum, environment


class Trace:
    def __init__(self):
        self.intervals = []
        self.activity = deque(maxlen=10000)
        self.threshold = 0.01
        self.samples = defaultdict(lambda: deque(maxlen=10000))

    def __call__(self, name, seconds):
        self.samples[name].append(seconds * 1000)

    def interval(self, fmt, samples, clipped, frames, tail):
        expected = round(samples * RATE / (fmt.channels * fmt.rate))
        self.intervals.append(
            dict(
                rate=fmt.rate,
                channels=fmt.channels,
                samples=samples,
                clipped=clipped,
                frames=frames,
                frame_delta=frames - expected,
                partial_bytes=tail,
            )
        )

    def audio(self, start, x, when):
        # Only a frame index and monotonic receipt time leave the conversion worker.
        active = np.flatnonzero(abs(x) > self.threshold)
        if active.size:
            self.activity.append((start + int(active[-1]), when))

    def commit(self, msg):
        from time import perf_counter

        edge = msg.get("endpoint_frame", 0)
        # Copy the bounded tail before iteration. A new block may arrive during delivery.
        if self.activity and not msg.get("forced"):
            for frame, when in reversed(self.activity.copy()):
                if frame < edge:
                    if frame >= msg["start"] * RATE:
                        self("endpoint_silence_estimate", (edge - frame) / RATE)
                        self("last_active_block_to_commit", perf_counter() - when)
                    break
        for key in (
            "capture_dispatch",
            "conversion",
            "detection",
            "request_transport",
            "recognition_queue",
            "inference",
            "reconciliation",
            "delivery",
            "cleanup_time",
            "vocabulary_time",
            "insertion",
        ):
            if key in msg:
                self(key, msg[key])

    def report(self):
        return {k: distribution(v) for k, v in self.samples.items()}


def read_audio(take):
    take.file.seek(0)
    x = np.fromfile(take.file, dtype="f")
    if len(x) != take.stats.frames or not len(x):
        raise ValueError("Frame count mismatch")
    return x.astype("<f4", copy=False).tobytes()


def signal(audio, events, guide, interruptions, clipped):
    x = np.frombuffer(audio, "<f4")

    def level(y):
        return round(db(float(np.sqrt(np.mean(y * y, dtype="d")))), 2)

    intervals = []
    for m in events:
        start = m["start"]
        if intervals:
            start = max(intervals[-1][1], start)
        intervals.append((start, m["end"]))
    report = dict(
        rms_dbfs=level(x),
        peak_dbfs=round(db(float(abs(x).max())), 2),
        near_clip_percent=100 * int(np.count_nonzero(abs(x) >= 0.999)) / len(x),
        input_clipped=clipped,
        interruptions=interruptions,
        frames_verified=len(x),
        segment_seconds=sum(b - a for a, b in intervals),
        requests=len(events),
        forced_splits=sum(bool(e.get("forced")) for e in events),
    )
    advice = []
    if clipped or report["near_clip_percent"]:
        advice.append("Possible clipping. Lower input gain and repeat.")
    if interruptions:
        advice.append("Recording interrupted. Repeat for continuous timing.")
    if guide:
        bounds = [0] + guide
        report["step_dbfs"] = [level(x[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]
        if len(report["step_dbfs"]) >= 2:
            noise, speech = report["step_dbfs"][:2]
            report.update(background_dbfs=noise, speech_dbfs=speech)
            if speech < -40:
                advice.append("Speech is quiet. Move closer or check input volume.")
            if noise > -45 or speech - noise < 15:
                advice.append("Background is elevated relative to speech. Try a quieter room.")
            if (
                noise > -120
                and speech - noise >= 6
                and not clipped
                and speech > -45
                and not interruptions
            ):
                report["snr_db"] = round(speech - noise, 2)
                if not advice:
                    advice.append("Good separation and no detected clipping in this sample.")
            else:
                advice.append("Unreliable signal estimate. Check mute, input and room.")
        report["prompt_steps_without_segments"] = [
            i + 1
            for i in range(1, len(guide))
            if not any(bounds[i] <= round(m["start"] * RATE) < bounds[i + 1] for m in events)
        ]
    report["advice"] = " ".join(advice)
    return report


def effects(record):
    scores = record["scores"]
    changes = record["changes"]
    for key in ("Personal", "Project", "D"):
        base = scores["C"]["preferred"]
        after = scores[key]["preferred"]
        lost = {tuple(v) for v in after["missed"]}
        before = {tuple(v) for v in base["missed"]}
        rules = [c for c in changes if c["stage"] == key and c["rule"] == "vocabulary"]
        applied = [c for c in rules if c["applied"]]
        # A preferred term elsewhere in the reference cannot excuse an extra substitution.
        from collections import Counter

        expected = Counter(t for t, _ in before - lost)
        unexpected = []
        for c in applied:
            if expected[c["after"]] > 0:
                expected[c["after"]] -= 1
            elif c["after"] not in record["reference"] or c["after"] in record["terms"]:
                unexpected.append(c)
        scores[key]["vocabulary_effect"] = dict(
            corrected=len(before - lost),
            remaining=len(lost),
            regressed=len(lost - before),
            changes=len(applied),
            absent_target_replacements=sum(
                c["after"] not in record["reference"] for c in unexpected
            ),
            suspect_replacements=len(unexpected),
            missed_eligible_replacements=sum(
                c["after"] in {t for t, _ in lost}
                for c in rules
                if not c["applied"] and c["eligible"]
            ),
            ordinary_word_risks=sum(
                c["before"].casefold() in COMMON or c["before"].casefold() == "blue book"
                for c in unexpected
            ),
            conflict_offers=sum(c["conflict"] for c in rules),
            unapplied_matching_offers=sum(
                not c["applied"] and any(t == c["after"] for t, _ in lost) for c in rules
            ),
        )
    for previous, current in (("A", "B"), ("B", "C"), ("C", "D")):
        if previous in scores:
            scores[current]["error_delta"] = scores[current]["errors"] - scores[previous]["errors"]


def build_report(record, audio, timings, clipped):
    guide = record["guide"]
    events = record["segments"]
    texts = record["texts"]
    record.update(
        schema=1,
        samples=1,
        method=METHOD,
        environment=environment(record.get("configuration", {}).get("model", "parakeet-v2")),
        format=FORMAT,
        frames=len(audio) // 4,
        sha256=checksum(audio),
        metrics=signal(audio, events, guide, record["interruptions"], clipped),
        timings_ms=timings,
        scores={},
    )
    if actual := record.get("configuration", {}).get("runtime_version"):
        record["environment"]["runtime"] = actual
    intervals = record["capture_intervals"]
    total = sum(t["samples"] for t in intervals)
    if total:
        record["metrics"].update(
            input_clip_percent=100 * sum(t["clipped"] for t in intervals) / total,
            conversion_frame_difference=sum(abs(t["frame_delta"]) for t in intervals),
            incomplete_frame_bytes=sum(t["partial_bytes"] for t in intervals),
        )
    if guide:
        # Skip open speech and room noise. All later steps have independent prompts.
        if len(guide) < 3:
            return record
        record["reference"] = " ".join(step[2] for step in GUIDE[2 : len(guide)])
        record["scored_text"] = " ".join(
            m["text"] for m in events if guide[1] <= round(m["start"] * RATE) < guide[-1]
        )
        record["scores"]["B"] = evaluate(record["reference"], record["scored_text"], alignment=True)
    elif record["reference"]:
        cache = {}
        for stage, hyp in texts.items():
            if "command" in record and stage not in ("A", "B", "original"):
                continue
            if hyp not in cache:
                cache[hyp] = evaluate(
                    record["reference"], hyp, record["terms"], record["names"], alignment=True
                )
            record["scores"][stage] = dict(cache[hyp])
        if record.get("study_terms"):
            from .context import bias

            for stage, s in record["scores"].items():
                s["bias"] = bias(record["reference"], texts[stage], record["study_terms"], s)
        if "D" in record["scores"]:
            effects(record)
        origins(record)
    return record


def targets(reference, terms, books):
    # Avoid scanning the whole passage once per catalog entry.
    tokens = set(re.findall(r"\w+", reference))
    return sorted(
        {
            t.preferred
            for t in terms.values()
            if t.book in books
            and t.mode != "Disabled"
            and (first := re.search(r"\w+", t.preferred))
            and first[0] in tokens
            and t.preferred in reference
        }
    )


def origins(record):
    """Label observable divergences only, withholding ambiguous gap attributions."""
    scores = record["scores"]
    events = record["segments"]
    previous = {}
    for key in ("A", "original", "B", "C", "Personal", "Project", "D"):
        if key not in scores:
            continue
        score = scores[key]
        before = previous.get(
            {"B": "original", "C": "B", "Personal": "C", "Project": "C", "D": "C"}.get(key), {}
        )
        observed = score["observed"] = {}
        current = previous[key] = {}
        pos = 0
        for i, (label, gold, predicted) in enumerate(score["alignment"]):
            if not gold:
                continue
            pos += 1
            current[pos] = (label, predicted)
            if label == "correct":
                continue
            if key == "A" and record["direct_blocks"] == 1:
                observed[str(i)] = "Direct recognition"
            elif key == "B" and not events:
                observed[str(i)] = "No speech request"
            elif pos in before and before[pos][0] == "correct":
                if key == "B" and any(e.get("overlap") or e.get("forced") for e in events):
                    observed[str(i)] = "After overlap reconciliation"
                elif key == "C":
                    cmd = any(
                        c["rule"] == "format" and c["applied"]
                        for c in record["changes"]
                        if c["stage"] == "C"
                    )
                    observed[str(i)] = "After commands / cleanup" if cmd else "After cleanup"
                elif key in ("D", "Personal", "Project"):
                    observed[str(i)] = "After vocabulary"
