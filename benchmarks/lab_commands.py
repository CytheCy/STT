"""Synthetic speech only. Aggregate command diagnostics without transcripts."""

import asyncio
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QPlainTextEdit
from recognize import pcm, phrases

from stt.cleanup.models import profile
from stt.gui.lab_pipeline import Sandbox, command_report, commands, seed
from stt.recognition.models import location
from stt.recognition.pipeline import detector, reconcile
from stt.recognition.provider import Parakeet
from stt.settings import SPEECH


async def main():
    engine = Parakeet()
    await engine.load(location())
    totals = Counter()
    for name, spoken in commands().items():
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "command.wav"
            subprocess.run(
                ["espeak-ng", "-v", "en-us", "-s", "155", "-w", str(path), spoken], check=True
            )
            audio = b"".join(pcm(path))
        edit = QPlainTextEdit()
        owner = SimpleNamespace(
            edit=edit,
            policy=profile(),
            anchor=edit.textCursor(),
            notice=SimpleNamespace(emit=lambda _: None),
        )
        sandbox = Sandbox(owner)
        seed(sandbox, name)
        parts = []
        parsed = []
        for i, phrase in enumerate(phrases(detector(location(), SPEECH), SPEECH, audio)):
            async for result in engine.submit(phrase.audio, phrase.start):
                text = reconcile(result, phrase)
                parts.append(text)
                msg = dict(
                    text=text, segment=i, words=result.words, start=result.start, end=result.end
                )
                sandbox.commit(msg)
                parsed += msg["cleanup"].commands
        row = command_report(name, spoken, " ".join(parts), parsed, sandbox)
        totals["samples"] += 1
        for field in ("phrase_correct", "interpreted", "executed", "unintended"):
            totals[field] += bool(row[field])
        if not row["executed"]:
            print("Operation missed", name)
    print(totals)
    await engine.unload()


if __name__ == "__main__":
    app = QApplication([])
    asyncio.run(main())
