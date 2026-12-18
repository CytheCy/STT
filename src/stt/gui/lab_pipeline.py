"""Private editor owners. Share production Phrases and Vocabulary.apply without writes."""

import json
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPlainTextEdit

from stt.cleanup.commands import EDIT, FORMATS
from stt.lab.metrics import evaluate
from stt.recognition.backlog import Backlog
from stt.vocabulary.matching import Engine
from stt.vocabulary.models import PERSONAL

from .dictation import Dictation, Phase
from .lexicon import Vocabulary
from .phrases import Phrases


def commands(prefix="Computer"):
    result = {}
    for name, token in FORMATS.items():
        result[name] = prefix + " " + name + ("" if token else " river")
    result.update({name: prefix + " " + name for name in EDIT})
    result["literal"] = prefix + " literal new paragraph"
    result["conversation"] = "The waiting period is over and the new line is open."
    result["conversation about edits"] = "Please don't scratch that table or undo that knot."
    return result


class Sandbox(Phrases):
    def reset(self):
        super().reset()
        self.effects = []
        self.local_copy = None

    def operation(self, name):
        # Never touch the system clipboard or change real transport from recognized speech.
        if name == "copy everything":
            self.local_copy = self.doc.toPlainText()
        elif name not in ("stop dictation", "pause dictation"):
            if not super().operation(name):
                return False
        self.effects.append(name)
        return True


def seed(phrases, name):
    if name in EDIT:
        phrases.commit(dict(segment=-1, text="Silver river"))
        if name == "redo that":
            phrases.operation("undo that")
            phrases.effects.clear()


def command_report(name, spoken, actual, parsed, phrases):
    text = phrases.doc.toPlainText()
    intended = [] if name.startswith("conversation") else [name]
    interpreted = parsed == intended
    if name in EDIT:
        expected = {
            "scratch that": "",
            "undo that": "",
            "delete last word": "Silver",
            "delete last paragraph": "",
            "delete last sentence": "",
        }.get(name, "Silver river")
        applied = phrases.effects == [name] and text == expected
        if name.startswith("select"):
            applied &= phrases.owner.edit.textCursor().selectedText() == (
                "river" if name.endswith("word") else expected
            )
        if name == "copy everything":
            applied &= phrases.local_copy == expected
    elif name in FORMATS:
        target = FORMATS[name] or ("RIVER" if name.startswith("all") else "River")
        applied = text.rstrip(".") == target if not FORMATS[name] else text == target
    elif name == "literal":
        applied = text.lower().rstrip(".") == "new paragraph"
    else:
        applied = not parsed and not phrases.effects and not evaluate(spoken, text)["errors"]
    return dict(
        phrase_correct=not evaluate(spoken, actual)["errors"],
        interpreted=interpreted,
        executed=bool(applied and interpreted),
        unintended=[p for i, p in enumerate(parsed) if i >= len(intended) or p != intended[i]],
        parsed=parsed,
        effects=phrases.effects,
        simulated_transport_or_clipboard=name in EDIT[-3:],
    )


def index(catalog, approximate):
    books, terms, _ = catalog
    books = {i: replace(b, enabled=True) for i, b in books.items()}
    return books, Engine(books, terms.values(), approximate)


class PrivateVocabulary:
    apply = Vocabulary.apply
    generation = 1
    repo = SimpleNamespace(count=None)

    def __init__(self, settings, idx, selected):
        self.prefs = settings
        self.books, self.engine = idx
        self.selected = selected

    def active(self):
        return self.selected

    def enqueue(self, *args):
        pass


class Comparison:
    """One document per condition. Replay ordered ASR events through the same dispatcher."""

    def __init__(self, d, idx, selected, command):
        self.stages = {"D": d}
        self.messages = []
        self.changes = []
        self.parsed = []
        self.command = command
        for stage, active in (
            ("C", set()),
            ("Personal", selected & {PERSONAL}),
            ("Project", selected - {PERSONAL}),
            ("D", selected),
        ):
            if stage == "D":
                owner = d
            else:
                edit = QPlainTextEdit()
                owner = SimpleNamespace(
                    edit=edit,
                    policy=d.policy,
                    session_profile=d.session_profile,
                    anchor=edit.textCursor(),
                    notice=d.notice,
                )
                owner.phrases = Sandbox(owner)
                self.stages[stage] = owner
            owner.vocabulary = PrivateVocabulary(d.prefs, idx, active) if active else None
            seed(owner.phrases, command)

    def append(self, msg):
        part = {
            k: msg[k]
            for k in (
                "text",
                "raw",
                "segment",
                "start",
                "end",
                "words",
                "segments",
                "inference",
                "cpu",
                "peak_mib",
                "session",
                "overlap",
                "forced",
                "endpoint_frame",
            )
            if k in msg
        }
        self.messages.append(part)
        for stage, owner in self.stages.items():
            event = msg if stage == "D" else dict(part)
            if stage != "D":
                owner.phrases.commit(event)
            result = event["cleanup"]
            if stage == "D":
                self.parsed.extend(result.commands)
            for applied, changes in ((True, result.applied), (False, result.suggestions)):
                for c in changes:
                    self.changes.append(
                        dict(
                            stage=stage,
                            segment=part["segment"],
                            rule=c.rule,
                            before=c.before,
                            after=c.after,
                            applied=applied,
                            eligible=bool(
                                c.term_id
                                and " · one edit · " not in c.reason
                                and " · conflict · " not in c.reason
                            ),
                            conflict=" · conflict · " in c.reason,
                        )
                    )

    def snapshot(self):
        texts = {key: owner.edit.toPlainText() for key, owner in self.stages.items()}
        texts["B"] = " ".join(m["text"] for m in self.messages).strip()
        texts["original"] = " ".join(m.get("raw", m["text"]) for m in self.messages).strip()
        return texts


class LabSpeech(Dictation):
    direct_ready = Signal(str, float)
    direct_id = None
    replay_data = None

    def __init__(self, rec, prefs, parent):
        super().__init__(rec, QPlainTextEdit(), prefs, parent)
        self.phrases.doc.contentsChange.disconnect(self.phrases.track)
        self.phrases = Sandbox(self)

    def release_take(self):
        self.rec.stop()
        if self.rec.take:
            self.rec.take.sink = None
        self.replay_data = None

    def replay(self, data, cuts):
        opts = self.prefs.speech()
        if self.opts != opts:
            self.unload()
        self.queue = Backlog()
        self.begin(opts)
        self.replay_data = memoryview(data)
        self.offset = 0
        self.cuts = [4 * n for n in cuts if 0 < n < len(data) // 4] + [len(data)]
        self.pending = len(self.cuts)
        self.set_phase(Phase.FINISHING)

    def pump(self):
        if self.replay_data is not None and self.cuts and self.queue.seconds < 2:
            stop = min(self.offset + 64000, self.cuts[0])
            self.queue.append(self.replay_data[self.offset : stop])
            self.offset = stop
            if stop == self.cuts[0]:
                self.cuts.pop(0)
                self.queue.append(None)
        super().pump()

    def direct(self, block):
        self.direct_id = uuid4().hex
        self.watch.start()
        self.process.write(
            json.dumps([self.direct_id, len(block), True, "direct"]).encode() + b"\n" + block
        )

    def message(self, msg):
        if msg["kind"] == "direct" and msg["session"] == self.direct_id:
            self.direct_id = None
            self.watch.stop()
            self.direct_ready.emit(msg["text"], msg["seconds"])
        else:
            super().message(msg)

    def failure(self):
        if self.direct_id:
            self.direct_id = None
            self.unload()
            self.direct_ready.emit("", -1)
        else:
            super().failure()
