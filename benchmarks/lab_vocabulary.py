"""Private synthetic contrasts using the Lab's four production editor variants."""

import asyncio
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QPlainTextEdit
from recognize import pcm, phrases

from stt.cleanup.models import profile
from stt.gui.lab_pipeline import Comparison, Sandbox, index
from stt.lab.metrics import evaluate
from stt.recognition.models import location
from stt.recognition.pipeline import detector, reconcile
from stt.recognition.provider import Parakeet
from stt.settings import DEFAULTS, SPEECH
from stt.vocabulary.models import PERSONAL, Book, Term

CASES = [
    ("Cream took the train.", "Crem took the train.", True),
    ("Give the map to Cream.", "Give the map to Crem.", True),
    ("Open the blue book.", "Open the Blue_Book.", True),
    ("They called it blue book.", "They called it Blue_Book.", True),
    ("I need cream for my coffee.", "I need cream for my coffee.", False),
    ("She ordered ice cream.", "She ordered ice cream.", False),
    ("I read the blue book.", "I read the blue book.", False),
    ("The blue book fell.", "The blue book fell.", False),
]


async def main():
    engine = Parakeet()
    await engine.load(location())
    books = {PERSONAL: Book(id=PERSONAL), "story": Book("Story", "story")}
    rules = {
        "personal": Term("Blue_Book", ("blue book",), mode="Auto"),
        "project": Term("Crem", ("cream",), mode="Auto", book="story"),
    }
    idx = index((books, rules, {}), False)
    totals = {stage: Counter() for stage in ("C", "Personal", "Project", "D")}
    for speech, ref, positive in CASES:
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "sample.wav"
            subprocess.run(
                ["espeak-ng", "-v", "en-us", "-s", "155", "-w", str(path), speech], check=True
            )
            audio = b"".join(pcm(path))
        edit = QPlainTextEdit()
        owner = SimpleNamespace(
            edit=edit,
            policy=profile(),
            anchor=edit.textCursor(),
            notice=SimpleNamespace(emit=lambda _: None),
            prefs=DEFAULTS,
            session_profile="Clean Dictation",
        )
        owner.phrases = Sandbox(owner)
        comparison = Comparison(owner, idx, set(books), "")
        for i, phrase in enumerate(phrases(detector(location(), SPEECH), SPEECH, audio)):
            async for result in engine.submit(phrase.audio, phrase.start):
                msg = dict(
                    segment=i,
                    raw=result.text,
                    text=reconcile(result, phrase),
                    words=result.words,
                    start=result.start,
                    end=result.end,
                    overlap=phrase.left is not None,
                )
                owner.phrases.commit(msg)
                comparison.append(msg)
        texts = comparison.snapshot()
        for stage, count in totals.items():
            score = evaluate(ref, texts[stage], ["Blue_Book", "Crem"])
            count["words"] += score["words"]
            count["errors"] += score["errors"]
            count["preferred_hits"] += score["preferred"]["correct"]
            count["preferred_total"] += score["preferred"]["total"]
            count["changed_negatives"] += int(not positive and texts[stage] != texts["C"])
    await engine.unload()
    for stage, counts in totals.items():
        print(stage, dict(counts))


if __name__ == "__main__":
    app = QApplication([])
    asyncio.run(main())
