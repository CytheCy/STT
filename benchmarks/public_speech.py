"""Explicit fixture preparation only. See docs/dataset_manifest.md for attribution."""

import argparse
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def get(url):
    return subprocess.check_output(["curl", "--retry", "3", "-fsSL", url])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(group, root):
    if root.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Choose a fixture directory outside the checkout")
    dest = root / group
    dest.mkdir(parents=True, exist_ok=True)

    def save(name, data, transcript, source, identifier):
        # FFmpeg's non-seekable WAV output needs finalized RIFF and data lengths.
        data = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", "-", "-f", "wav", "-bitexact", "-"], input=data
        )
        if data[:4] != b"RIFF" or data[36:40] != b"data":
            raise ValueError("Expected canonical PCM header")
        data = (
            data[:4]
            + (len(data) - 8).to_bytes(4, "little")
            + data[8:40]
            + (len(data) - 44).to_bytes(4, "little")
            + data[44:]
        )
        (dest / (name + ".wav")).write_bytes(data)
        raw = transcript.encode()
        (dest / (name + ".txt")).write_bytes(raw)
        return [group, name, source, identifier, digest(data), digest(raw)]

    if group in ("clean", "other"):
        src = root / "LibriSpeech" / ("test-" + group)
        paths = [sorted(p.rglob("*.flac")) for p in sorted(src.iterdir()) if p.is_dir()]
        # Round robin across readers, skip the frozen first two clips.
        clips = [p[i] for i in range(2, 30) for p in paths if i < len(p)][:180]
        if len(clips) != 180:
            raise ValueError("Incomplete test archive")

        def extract(p):
            ref = next(
                s.split(" ", 1)[1]
                for s in next(p.parent.glob("*.trans.txt")).read_text().splitlines()
                if s.startswith(p.stem + " ")
            )
            data = p.read_bytes()
            return save(p.stem, data, ref, "SLR12/test-" + group, p.stem)
    else:
        meeting = group in ("ihm", "sdm")
        dataset, split, n = (
            ("edinburghcstr/ami", "test", 80) if meeting else ("PolyAI/minds14", "train", 30)
        )
        url = f"https://datasets-server.huggingface.co/rows?dataset={dataset}&config={group}&split={split}&offset=0&length={n}"
        clips = json.loads(get(url))["rows"]
        if len(clips) != n:
            raise ValueError("Incomplete fixture selection")

        def extract(item):
            row = item["row"]
            audio = row["audio"][0]["src"]
            if not audio.startswith("https://datasets-server.huggingface.co/cached-assets/"):
                raise ValueError("Unexpected asset host")
            return save(
                f"{item['row_idx']:03}",
                get(audio),
                row["text" if meeting else "transcription"],
                dataset + "@" + audio.split("/--/")[1] + "/" + split,
                row["audio_id" if meeting else "path"],
            )

    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(extract, clips))
    pinned = [
        json.loads(line)
        for line in Path(__file__).with_name("public_manifest.jsonl").read_text().splitlines()
    ]
    if rows != [row for row in pinned if row[0] == group]:
        raise ValueError("Public fixture content or selection changed. Do not pool results.")
    (root / (group + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "groups", choices=["clean", "other", "ihm", "sdm", "en-AU", "en-US", "en-GB"], nargs="+"
    )
    args = parser.parse_args()
    for group in args.groups:
        prepare(group, args.root)
