"""Optional local synthetic inputs. Requires espeak-ng. No audio device is used."""

import subprocess
import sys
from pathlib import Path

SAMPLES = [
    ("Um, Jeffrey walks toward the door.", "Jeffrey walks toward the door."),
    ("She looks at him comma then turns away period", "She looks at him, then turns away."),
    ("Computer new paragraph", "\n\n"),
    ("The waiting period has ended.", "The waiting period has ended."),
    ("Open quote where are you going question mark close quote", "“Where are you going?”"),
    ("Computer scratch that.", ""),
    ("The answer is no exclamation point", "The answer is no!"),
    ("I had had enough.", "I had had enough."),
]


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for i, (speech, reference) in enumerate(SAMPLES):
        subprocess.run(
            ["espeak-ng", "-v", "en-us", "-s", "155", "-w", str(folder / f"{i}.wav"), speech],
            check=True,
        )
        (folder / f"{i}.txt").write_text(reference)
