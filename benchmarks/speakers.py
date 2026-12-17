"""First two utterances per speaker in LibriSpeech test-clean, in lexical ID order."""

import subprocess
import sys
from pathlib import Path

import numpy as np
from fixtures import write

src, dest = map(Path, sys.argv[1:])
dest.mkdir(parents=True, exist_ok=True)
for speaker in sorted(src.iterdir()):
    if speaker.is_dir():
        for path in sorted(speaker.rglob("*.flac"))[:2]:
            text = next(
                line.split(" ", 1)[1]
                for line in next(path.parent.glob("*.trans.txt")).read_text().splitlines()
                if line.startswith(path.stem + " ")
            )
            audio = subprocess.check_output(
                ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-"]
            )
            write(dest, path.stem, np.frombuffer(audio, "<i2"), text)
