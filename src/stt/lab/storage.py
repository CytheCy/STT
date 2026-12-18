"""Private local sessions. Audio only crosses the database boundary on opt-in."""

import csv
import hashlib
import io
import json
import platform
import sqlite3
from contextlib import closing
from uuid import uuid4

import numpy as np

from stt.documents.storage import atomic
from stt.recognition.models import CATALOG, DEFAULT

LIMIT = 30 * 60 * 64000
METHOD = "Stage 5A v1 · normalized Unicode word edits, strict whitespace tokens and code points, aligned mark counts. Times in ms unless labeled."
FORMAT = "mono 16000 Hz float32 LE"


def environment(key=DEFAULT):
    import os
    from importlib.metadata import version

    return dict(
        model=CATALOG[key].name,
        precision=CATALOG[key].precision,
        provider=CATALOG[key].provider,
        release=CATALOG[key].digest,
        runtime=CATALOG[key].runtime,
        sherpa=version("sherpa-onnx"),
        cpu=platform.machine(),
        cores=os.cpu_count(),
        system=platform.system(),
        python=platform.python_version(),
    )


def checksum(audio):
    return hashlib.sha256(audio).hexdigest()


def validate(record, audio=None):
    if not isinstance(record, dict) or record.get("schema") != 1:
        raise ValueError("Unknown session")
    for key in ("dataset", "reference", "microphone", "profile", "passage", "sha256"):
        if not isinstance(record.get(key), str):
            raise ValueError("Invalid session field")
    for key in ("configuration", "environment", "texts", "scores", "timings_ms", "metrics"):
        if not isinstance(record.get(key), dict):
            raise ValueError("Missing session details")
    if not all(isinstance(record["texts"].get(k), str) for k in ("B", "C", "D")):
        raise ValueError("Missing transcript")
    if (
        record.get("format") != FORMAT
        or type(record.get("frames")) is not int
        or not 0 < record["frames"] <= LIMIT // 4
    ):
        raise ValueError("Invalid audio format")
    for key in ("guide", "interruptions", "cuts", "changes", "capture_intervals"):
        if not isinstance(record.get(key), list):
            raise ValueError("Missing session sequence")
    for field in ("cuts", "guide"):
        points = record[field]
        if any(
            type(n) is not int or not 0 < n <= record["frames"] for n in points
        ) or points != sorted(points):
            raise ValueError("Invalid frame boundaries")
    if len(record["guide"]) > 9 or not isinstance(record.get("input_format"), str):
        raise ValueError("Invalid input format")
    if not all(isinstance(v, str) for v in record["texts"].values()):
        raise ValueError("Invalid transcript")
    for score in record["scores"].values():
        if not isinstance(score, dict) or not all(
            k in score
            for k in (
                "words",
                "errors",
                "wer",
                "strict_wer",
                "cer",
                "alignment",
                "punctuation",
                "sentences",
                "names",
                "preferred",
            )
        ):
            raise ValueError("Invalid score")
    if audio is not None:
        if len(audio) != record["frames"] * 4 or checksum(audio) != record["sha256"]:
            raise ValueError("Damaged audio")
        samples = np.frombuffer(audio, "<f4")
        if not np.isfinite(samples).all() or abs(samples).max() > 1:
            raise ValueError("Invalid samples")


def summary(r):
    scores = r["scores"].get("D", r["scores"].get("B", {}))
    return dict(
        dataset=r["dataset"],
        passage=r["passage"],
        mic=r["microphone"],
        model=r["environment"]["model"],
        profile=r["profile"],
        silence=r["configuration"]["silence"],
        books=", ".join(r["configuration"]["books"]),
        words=scores.get("words"),
        wer=scores.get("wer"),
        cer=scores.get("cer"),
        snr=r["metrics"].get("snr_db"),
        duration=r["frames"] / 16000,
        punctuation=scores.get("punctuation", {}).get("f1"),
        capitalization=scores.get("capitalization"),
        vocabulary=scores.get("preferred", {}).get("accuracy"),
        configuration=r["configuration"],
        endpoint_ms=r["timings_ms"].get("last_active_block_to_commit", {}).get("median"),
        sha256=r["sha256"],
        inference_ms=r["timings_ms"].get("inference", {}).get("median"),
    )


class Sessions:
    def __init__(self, base):
        self.path = base / "recognition-lab.sqlite3"
        with closing(self.connect()) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, title TEXT, summary TEXT, details TEXT, audio BLOB)"
            )
        self.path.chmod(0o600)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA secure_delete=ON")
        return db

    def save(self, title, record, audio=None, *, retain=False):
        if not title.strip():
            raise ValueError("Title required")
        audio = audio if retain else None
        if retain and audio is None:
            raise ValueError("Audio unavailable")
        validate(record, audio)
        key = uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?,?)",
                (
                    key,
                    title.strip(),
                    json.dumps(summary(record)),
                    json.dumps(record, allow_nan=False),
                    audio,
                ),
            )
        return key

    def page(self, offset=0):
        with closing(self.connect()) as db:
            return [
                (key, title, json.loads(s), bool(audio))
                for key, title, s, audio in db.execute(
                    "SELECT id,title,summary,audio IS NOT NULL FROM sessions ORDER BY rowid DESC LIMIT 100 OFFSET ?",
                    (offset,),
                )
            ]

    def load(self, key, with_audio=True):
        with closing(self.connect()) as db:
            column = "audio" if with_audio else "NULL"
            row = db.execute(f"SELECT details,{column} FROM sessions WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("Unknown session")
            record = json.loads(row[0])
            validate(record, row[1])
            return record, row[1]

    def rename(self, key, title):
        if not title.strip():
            raise ValueError("Title required")
        with closing(self.connect()) as db, db:
            db.execute("UPDATE sessions SET title=? WHERE id=?", (title.strip(), key))

    def delete(self, key):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE id=?", (key,))


def export(path, records):
    """Detailed explicit exports include private transcripts. Never embed PCM."""

    def dump(x):
        return json.dumps(x, ensure_ascii=False, allow_nan=False)

    if path.suffix.lower() == ".csv":
        s = io.StringIO()
        keys = sorted(set().union(*(r.keys() for r in records)))
        writer = csv.writer(s)
        writer.writerow(keys)
        for r in records:
            writer.writerow([dump(r.get(k)) for k in keys])
        text = s.getvalue()
    elif path.suffix.lower() == ".md":
        text = "# STT Recognition Lab\n"
        for i, r in enumerate(records, 1):
            text += (
                f"\n## Test {i}\n\n"
                + "\n".join("    " + k + " = " + dump(v) for k, v in r.items())
                + "\n"
            )
    elif path.suffix.lower() == ".json":
        text = dump(records)
    else:
        raise ValueError("Choose JSON, CSV or Markdown")
    with atomic(path) as file:
        file.write(text.encode())
