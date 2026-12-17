"""Replay the frozen cases as final result messages in a disposable editor."""

import json
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication
from vocabulary_eval import catalog

from stt.gui.dictation import Phase
from stt.gui.window import Window
from stt.recognition.backlog import Backlog


def replay(win, text, enabled, manual):
    win.prefs.set("vocab_profiles", "Clean Dictation" if enabled else "")
    d = win.speech
    d.phrases.reset()
    win.edit.clear()
    d.anchor = win.edit.textCursor()
    d.next_id = 0
    commands = []
    for i, part in enumerate(text.split("|")):
        if i and manual:
            QTextCursor(win.edit.document()).insertText("!")
        msg = dict(kind="result", session=d.session, segment=i, text=part)
        d.message(msg)
        commands.extend(msg["cleanup"].operations)
    return win.docs.content(), commands


def main():
    app = QApplication([])
    w = Window()
    w.prefs.set("confirm", False)
    w.prefs.set("approximate", True)
    books, terms = catalog()
    assert w.vocabulary.save(books=books.values(), terms=terms)
    d = w.speech
    d.session = "simulation"
    d.session_profile = "Clean Dictation"
    d.phase = Phase.PAUSED
    d.queue = Backlog()
    d.pending = 0
    scores = defaultdict(Counter)
    try:
        for line in Path(__file__).with_name("vocabulary_cases.jsonl").read_text().splitlines():
            split, kind, x, y, _ = json.loads(line)
            c = scores[split]
            before, ops = replay(w, x, False, kind == "manual")
            after, new_ops = replay(w, x, True, kind == "manual")
            expected = before if x == y else y
            c["cases"] += 1
            c["operation_changes"] += ops != new_ops
            c["expected"] += expected != before
            c["changes"] += after != before
            c["correct_changes"] += after != before and after == expected
            c["false"] += after != before and before == expected
            c["exact"] += after == expected
            if expected != after:
                c[kind + "_miss"] += 1
            app.processEvents()
            w.vocabulary.poll()
        print(dict(scores))
    finally:
        d.cancel()
        w.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(XDG_DATA_HOME=folder, XDG_CACHE_HOME=folder, XDG_CONFIG_HOME=folder)
        main()
