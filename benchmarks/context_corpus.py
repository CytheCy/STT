"""Frozen text fixtures and offline eSpeak NG stimulus generator. No dictionary writes."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

# Written form, predeclared spoken alias, positive, negative. Keep classes paired.
PAIRS = [
    ("Crem", "cream", "Crem arrived early.", "I bought cream for my coffee."),
    ("Blue_Book", "blue book", "Open Blue_Book today.", "I read a blue book."),
    ("Tray RB", "tray R B", "Tray RB called twice.", "Put the tray down."),
    ("Drawlly", "draw lee", "Drawlly needs a ride.", "Draw a tiny boat."),
    ("Fab-all", "fab all", "Fab-all broke again.", "Grab all the bags."),
    ("Thrive AI", "thrive A I", "Try Thrive AI first.", "Seeds thrive in sunlight."),
    ("Philipo", "fill ee po", "Philipo sang softly.", "Fill each pot halfway."),
    ("Pamma", "pam a", "Pamma waved back.", "Pam ate the cake."),
    ("PySide6", "pie side six", "Install PySide6 now.", "Put the pie aside."),
    (
        "The Nursery Colony",
        "the nursery colony",
        "Visit The Nursery Colony.",
        "The nursery closed early.",
    ),
    (
        "Preventative Biotic",
        "preventative biotic",
        "Order Preventative Biotic.",
        "We need preventive care.",
    ),
    ("ONNX", "onyx", "Export to ONNX.", "Her ring was onyx."),
    ("KDE", "K D E", "KDE runs well.", "Katie ordered tea."),
    ("Orin", "ore in", "Orin fixed it.", "There was ore in it."),
    ("Zev", "zev", "Ask Zev tomorrow.", "Save the receipt."),
    ("Aster Vale", "aster veil", "Meet in Aster Vale.", "I wore a veil."),
    ("quincunx", "kwin kunks", "Sketch a quincunx.", "Five dots made a square."),
    ("Lira", "lee rah", "Lira knows why.", "The train was late."),
    ("Voss", "voss", "Tell Voss tonight.", "Turn the lights off."),
    ("Nyx", "nicks", "Nyx went home.", "The blade has nicks."),
]
GLOSSARY = tuple(t for t, *_ in PAIRS)
DISTRACTORS = ("Kreem", "Blu Book", "Trey", "Dra Lee", "Fab Hall", "Fillipo", "Pama", "Pyside")
IRRELEVANT = ("Avignon", "Lovelace", "Juniper", "Lithium", "Borealis", "Fjord", "Ravenna", "Zircon")
FRAMES = (
    "{}",
    "Listen carefully. {}",
    "I heard the news. {}",
    "We have time. {}",
    "Remember this. {}",
)


def references():
    for i, frame in enumerate(FRAMES):
        for j, (term, alias, positive, negative) in enumerate(PAIRS):
            for k, text in enumerate((positive, negative)):
                yield dict(
                    id=40 * i + 2 * j + k,
                    positive=not k,
                    reference=frame.format(text),
                    spoken=frame.format(text.replace(term, alias)),
                    voice=("en-us", "en-gb")[i % 2],
                )


def synthesize(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "manifest.jsonl").open("x") as out:
        for row in references():
            wav = folder / f"{row['id']}.wav"
            subprocess.run(
                ["espeak-ng", "-v", row["voice"], "-s", "160", "-w", str(wav), row["spoken"]],
                check=True,
            )
            row["sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
            print(json.dumps(row), file=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    os.umask(0o077)
    synthesize(parser.parse_args().folder)
