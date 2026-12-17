"""Prepare fixed LibriSpeech test-clean selections outside the checkout. Requires ffmpeg."""

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

# Manually punctuated from corpus words, before inference.
TEXT = {
    "1089-134686-0000": "He hoped there would be stew for dinner, turnips and carrots and bruised potatoes and fat mutton pieces to be ladled out in thick peppered flour fattened sauce.",
    "1089-134686-0001": "Stuff it into you, his belly counselled him.",
    "1089-134686-0002": "After early nightfall the yellow lamps would light up here and there the squalid quarter of the brothels.",
    "1089-134686-0003": "Hello, Bertie, any good in your mind?",
    "1089-134686-0004": "Number ten. Fresh Nelly is waiting on you. Good night, husband.",
    "1089-134691-0018": "Again, again!",
    "121-127105-0009": "She has been dead these twenty years.",
    "1995-1836-0002": "Why should he not be as other men?",
    "237-134500-0020": "Yes, don't you?",
    "4507-16021-0004": "What is slang?",
    "3575-170457-0002": "Why are we to be divided?",
    "5105-28241-0010": "Ocean reigned supreme.",
}


def write(folder, name, x, text):
    with wave.open(str(folder / (name + ".wav")), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
    (folder / (name + ".txt")).write_text(text)


def build(src, dest):
    dest.mkdir(parents=True, exist_ok=True)
    clips = []
    for name, text in TEXT.items():
        path = next(src.rglob(name + ".flac"))
        audio = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-"]
        )
        x = np.frombuffer(audio, "<i2").astype(float)
        clips.append(x)
        write(dest, name, x, text)
    write(dest, "short", clips[8][:11200], "Yes.")
    x = clips[2]
    text = list(TEXT.values())[2]
    rng = np.random.default_rng(2)
    write(dest, "quiet", x * 0.05, text)
    write(dest, "noisy", x + rng.normal(0, np.std(x) * 0.18, len(x)), text)
    write(dest, "noise", rng.normal(0, 350, 80000), "")
    write(dest, "silence", np.zeros(80000), "")
    write(dest, "tone", 3000 * np.sin(2 * np.pi * 440 * np.arange(80000) / 16000), "")
    parts = []
    for x in clips[:5]:
        nz = np.flatnonzero(abs(x) > 200)
        parts.append(x[max(nz[0] - 800, 0) : nz[-1] + 800])
    write(dest, "continuous", np.concatenate(parts), " ".join(list(TEXT.values())[:5]))


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
