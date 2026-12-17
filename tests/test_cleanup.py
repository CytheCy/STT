import json
import os
import wave
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QMessageBox

from benchmarks.cleanup import cases
from stt.audio.controller import State
from stt.cleanup.engine import process
from stt.cleanup.models import profile
from stt.documents.text import Text
from stt.gui.dictation import Dictation, Phase
from stt.gui.preferences import Settings
from stt.recognition import models
from stt.recognition.scoring import punctuation_counts
from stt.settings import Preferences


@pytest.mark.parametrize(
    "group,held,name,prev,raw,target", [row for row in cases() if not row[1] and row[0] != "manual"]
)
def test_development(group, held, name, prev, raw, target):
    r = process(raw, profile(name), previous=prev)
    assert r.original == raw
    assert ("@" + r.operations[0] if r.operations else r.text) == target
    if group == "ambiguous":
        assert any(c.rule == "echo" for c in r.suggestions)
    if group in ("space", "case", "repeat", "filler", "repeat_safe"):
        assert process(r.text, profile(name), previous=prev).text == r.text


def test_policy():
    p = profile()
    p.rules.update(case="Off", filler="Suggest", repeat="Off", punct="Suggest")
    r = process("um, the the dog , yes.", p)
    assert r.text == r.original
    assert {c.rule for c in r.suggestions} == {"filler", "punct"}
    p.fillers = {"you see": "Auto", "uh": "Off"}
    p.rules["filler"] = "Auto"
    assert process("you see, uh, maybe", p).text == "uh, maybe"
    assert process("What is this.").suggestions[-1].after == "?"
    assert process("You know what to do.").text == "You know what to do."
    assert process("I was, uh, uh, thinking.").text == "I was thinking."
    assert process("Uh oh!").text == "Uh oh!"
    assert process('I said "yes" and "no".').text == 'I said "yes" and "no".'
    assert process("Wait, um.").text == "Wait."
    assert profile("Custom", "broken").activation == "Disabled"


def test_parser():
    p = profile()
    p.prefix = "Hey editor"
    p.activation = "Explicit prefix"
    assert process("Hey editor, new paragraph.", p).text == "\n\n"
    assert process("Computer comma.", p).text == "Computer comma."
    p.disabled = ["comma", "scratch that"]
    assert process("Hey editor comma.", p).text == "Hey editor comma."
    assert not process("Hey editor scratch that.", p).operations
    p.activation = "Natural"
    p.require_prefix = False
    assert process("Undo that.", p).operations == ["undo that"]
    assert not process("Undo that?", p).operations
    assert not process("Undo that.", p, previous="“Wait ").operations
    assert process("Computer scratch that.", profile("Verbatim")).text == "Computer scratch that."
    assert (
        process("Where are you question mark close quote", previous="“").text == "Where are you?”"
    )
    assert process("Very", previous="Very").text == " Very"
    assert process("Walking", previous="Walking").warnings
    assert not process("Walking", previous="Walking", metadata={"overlap": True}).warnings


def test_typography():
    p = profile("Fiction")
    p.rules["type"] = "Auto"
    p.double = p.single = p.apostrophe = "Curly"
    p.dash = True
    p.dots = "Ellipsis"
    text = "He says, \"I don't know.\" The robots' batteries -- 'Cause..."
    result = process(text, p)
    assert result.text == "He says, “I don’t know.” The robots’ batteries — ’Cause…"
    assert process(result.text, p).text == result.text
    assert process("'Hello,' she said.", p).text == "‘Hello,’ she said."
    p.double = p.single = p.apostrophe = "Straight"
    p.dots = "Three periods"
    assert process(result.text, p).text == text.replace("--", "—")


def test_score_marks():
    assert punctuation_counts("“Don’t go!”", '"Dont go."') == {
        "quote": [2, 2, 2],
        "apostrophe": [0, 1, 0],
        "!": [0, 1, 0],
        ".": [0, 0, 1],
    }
    assert punctuation_counts("One, red fox.", "One, big red fox.") == {
        ",": [1, 1, 1],
        ".": [1, 1, 1],
    }


@pytest.fixture
def d(window, monkeypatch):
    monkeypatch.setattr("stt.gui.dictation.availability", lambda: Phase.READY)
    monkeypatch.setattr(Dictation, "launch", lambda self: None)
    window.controls.mode.setCurrentIndex(0)
    s = window.speech
    s.start("")
    yield s
    s.cancel()


def say(d, text, **fields):
    msg = dict(kind="result", session=d.session, segment=d.next_id, text=text)
    msg.update(fields)
    d.message(msg)
    return msg


def test_split_and_review(window, d):
    say(d, "Computer new")
    say(d, "paragraph.")
    say(d, "Computer all caps next word")
    say(d, "start here")
    assert window.docs.content() == "\n\nSTART here"
    r = say(d, "um, i  know .")
    assert r["cleanup"].original == "um, i  know ."
    assert window.docs.content().endswith("START here I know.")
    window.review()
    review = window.review_window
    assert "um," in review.details.toPlainText()
    review.revert(True)
    assert window.docs.content().endswith(" here um, i  know .")
    window.edit.undo()
    assert window.docs.content().endswith(" here I know.")
    window.docs.replace(Text("other"))
    assert not review.details.toPlainText()


def test_revert_individual(window, d):
    say(d, "hello  there")
    e = d.phrases.last
    assert d.phrases.restore(e, 0)
    assert window.docs.content() == "Hello  there"
    assert not d.phrases.restore(e)


@pytest.mark.parametrize("raw", [row[4] for row in cases() if row[0] == "manual"])
def test_manual(window, d, raw):
    say(d, raw)
    e = d.phrases.last
    c = window.edit.textCursor()
    c.setPosition(2)
    c.insertText("🌞")
    expected = window.docs.content()
    assert not d.phrases.restore(e)
    for command in ("scratch that", "undo that", "delete last word"):
        assert say(d, "Computer " + command)["cleanup"].warnings
        assert window.docs.content() == expected


def test_edit(window, d):
    say(d, "Hello.")
    say(d, "One. Two.")
    say(d, "Computer select last word")
    assert window.edit.textCursor().selectedText() == "Two"
    say(d, "Computer delete last sentence")
    assert window.docs.content().rstrip() == "Hello. One."
    say(d, "Computer undo that.")
    assert window.docs.content() == "Hello. One. Two."
    say(d, "Computer redo that.")
    assert window.docs.content().rstrip() == "Hello. One."
    say(d, "More.")
    say(d, "Computer scratch that")
    assert window.docs.content().rstrip() == "Hello. One."
    window.edit.undo()
    assert window.docs.content().endswith("More.")
    say(d, "Computer pause dictation.")
    assert window.rec.state == State.PAUSED
    say(d, "Computer stop dictation.")
    assert d.phase == Phase.FINISHING


def test_guard_emoji(window, d):
    say(d, "Hello 🌷.")
    say(d, "A second phrase.")
    window.edit.moveCursor(QTextCursor.Start)
    window.edit.insertPlainText("First. ")
    say(d, "Computer scratch that")
    assert window.docs.content() == "First. Hello 🌷."


def test_long_session(window, d):
    for _ in range(500):
        say(d, "Um, take the the train.")
    assert len(d.phrases.history) == 100
    assert window.docs.content().count("Take the train.") == 500


def test_custom(window, monkeypatch):
    dlg = Settings(window)
    ui = dlg.cleanup
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kw: QMessageBox.Yes)
    ui.name.setCurrentText("Fiction")
    ui.duplicate()
    ui.prefix.setText("Echo")
    ui.fields["space"].setCurrentText("Off")
    ui.fill({"like": "Suggest"})
    ui.sample.setPlainText("Echo delete last word")
    ui.preview()
    assert "delete last word" in ui.output.toPlainText() and not window.docs.content()
    ui.find.setText("scratch")
    assert ui.list.item(0).isHidden()
    ui.name.setCurrentText("Verbatim")
    dlg.accept()
    prefs = Preferences()
    assert prefs.get("profile") == "Verbatim"
    p = profile("Custom", prefs.get("custom"))
    assert p.prefix == "Echo" and p.fillers == {"like": "Suggest"} and p.rules["space"] == "Off"


@pytest.mark.parametrize("stage", ["before", "during", "after"])
def test_lost_response(d, stage):
    d.journal.sent(bytes(2048), False)
    session = d.session
    if stage != "before":
        d.message(dict(kind="processing", session=session))
    response = dict(kind="result", session=session, segment=0, text="First.")
    if stage == "after":
        # Inference produced a complete response but the pipe lost it.
        assert json.loads(json.dumps(response)) == response
    d.failure()
    assert d.session == session and d.restarting and d.journal.audio == bytes(2048)
    d.message(response)
    d.message(response)
    assert d.edit.toPlainText() == "First." and d.next_id == 1


def test_recovery_controls(window, d):
    d.journal.sent(b"x" * 4096, False)
    say(d, "First.", checkpoint=dict(start=512, held=2048, left=None, active=False, inactive=0))
    d.failure()
    assert len(d.journal.audio) == 2048 and d.phase == Phase.PAUSED
    d.failure()
    assert d.phase == Phase.RETRY and not d.timer.isActive()
    window.controls.toggle()
    assert d.timer.isActive()
    d.failure()
    assert d.phase == Phase.RETRY
    old = d.session
    window.docs.replace(Text("New"))
    assert not d.session and d.journal is None
    say(d, "Computer undo that", session=old)
    assert window.docs.content() == "New"


def test_cancel_recovery(d):
    d.queue.append(bytes(500))
    d.failure()
    d.cancel()
    assert d.journal is None and d.queue is None and not d.timer.isActive()


def test_real_restart(window, qtbot, monkeypatch):
    if not os.getenv("STT_TEST_MODELS"):
        pytest.skip("Official fixture and CPU bundle required")
    monkeypatch.setattr(models, "location", lambda: Path(os.environ["STT_TEST_MODELS"]))
    with wave.open(os.environ["STT_TEST_WAV"]) as f:
        data = np.frombuffer(f.readframes(f.getnframes()), "<i2").repeat(6).tobytes()
    d = window.speech
    ids = []
    killed = []

    def crash():
        if d.processing and not killed:
            killed.append(d.session)
            d.process.kill()

    d.changed.connect(crash)
    d.committed.connect(lambda m: ids.append((m["session"], m["segment"])))
    d.start("")
    assert window.rec.segment.push(data)
    d.stop()
    qtbot.waitUntil(lambda: not d.session, timeout=35000)
    assert d.phase == Phase.READY
    assert ids == [(killed[0], 0), (killed[0], 1)]
    assert window.docs.content().lower().count("old portrait") == 1


def test_paragraph_range(window, d):
    say(d, "First.")
    say(d, "Computer new paragraph")
    say(d, "Second.")
    say(d, "Third.")
    say(d, "Computer select last paragraph")
    assert window.edit.textCursor().selectedText() == "Second. Third."
    say(d, "Computer delete last paragraph")
    assert window.docs.content() == "First.\n\n"
    window.edit.undo()
    assert window.docs.content() == "First.\n\nSecond. Third."


def test_held_out():
    from benchmarks.cleanup import evaluate

    totals, _, failures = evaluate(True)
    assert totals["cases"] == 90 and not failures


@pytest.mark.parametrize("stage", ["before", "during", "after"])
def test_retry_through_worker(d, stage, monkeypatch, tmp_path):
    """Run the actual wire protocol twice, dropping the worker at three different points."""
    import asyncio
    import io
    from types import SimpleNamespace

    from stt.recognition import Result, worker
    from stt.settings import SPEECH

    class Voice:
        def reset(self):
            pass

        def accept_waveform(self, x):
            pass

        def is_speech_detected(self):
            return True

        def empty(self):
            return True

        def flush(self):
            pass

    class Crash(Exception):
        pass

    class Engine:
        def __init__(self, threads):
            pass

        async def load(self, path):
            pass

        async def unload(self):
            pass

        async def submit(self, data, start, session, number):
            assert data == audio and start == 0 and session == uid and number == 0
            if first and stage == "during":
                raise Crash
            yield Result("Um, good.", 0, 1, True, session, number)

    class Pipe:
        def write(self, packet):
            packets.append(packet)
            return len(packet)

    def receive(kind, **msg):
        if first and (
            (kind == "processing" and stage == "before") or (kind == "result" and stage == "after")
        ):
            raise Crash
        if kind != "ready":
            d.message(dict(kind=kind, **msg))

    def attempt():
        d.loaded = True
        d.process = Pipe()
        d.pump()
        data = json.dumps([str(tmp_path), SPEECH]).encode() + b"\n" + packets.pop()

        class Requests(io.BytesIO):
            def readline(self):
                return super().readline() or (packets.pop() if packets else b"")

        monkeypatch.setattr(worker.sys, "stdin", SimpleNamespace(buffer=Requests(data)))
        try:
            asyncio.run(worker.serve())
        finally:
            d.process = None

    monkeypatch.setattr(worker, "Parakeet", Engine)
    monkeypatch.setattr(worker, "detector", lambda *args: Voice())
    monkeypatch.setattr(worker, "send", receive)
    uid = d.session
    audio = np.ones(1777, "<f4").tobytes()
    d.queue.append(audio)
    d.stop()
    packets = []
    first = True
    # The first ACK transfers ownership of the detector state, including an incomplete window.
    with pytest.raises(Crash):
        attempt()
    d.failure()
    assert d.journal.audio == audio and d.journal.final
    first = False
    attempt()
    assert d.edit.toPlainText() == "Good." and not d.session


def test_deletion_and_copy(window, d, monkeypatch):
    from unittest.mock import Mock

    from PySide6.QtWidgets import QApplication

    clipboard = Mock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    say(d, "First draft here.")
    say(d, "Computer copy everything.")
    clipboard.setText.assert_called_once_with("First draft here.")
    say(d, "Computer delete last word.")
    assert window.docs.content() == "First draft"
    window.edit.undo()
    assert window.docs.content() == "First draft here."


def test_disable_and_restore(window, d):
    say(d, "Um, test.")
    window.review()
    win = window.review_window
    win.disable()
    assert "filler" in window.prefs.get("disabled_rules")
    say(d, "Um, next.", raw="Other raw.", words=[["Um,", 0.1]], start=0.1, end=0.5)
    assert d.phrases.last.result.metadata["raw"] == "Other raw."
    assert window.docs.content() == "Test. Um, next."
    dlg = Settings(window)
    dlg.cleanup.restore()
    dlg.accept()
    assert not window.prefs.get("disabled_rules")


def test_boundary_conflict_and_timing():
    r = process("Computer question mark", previous="Hello.")
    assert not r.text and r.warnings
    assert process("hello comma").text == "Hello,"
    r = process("the the story", metadata={"words": [("the", 1), ("the", 2)]})
    assert r.text == "The the story"
    assert any(c.rule == "repeat" for c in r.suggestions)
    assert not process("Story", previous="Story", metadata={"gap": 3.2}).warnings


def test_corrupt_ack_before_acceptance(d):
    d.journal.sent(b"1234", False)
    with pytest.raises(ValueError):
        say(d, "Hello", checkpoint=dict(start=55, held=0, active=False, inactive=0, left=None))
    assert d.next_id == 0 and not d.edit.toPlainText() and d.journal.audio == b"1234"


def test_overlapping_segment_ownership():
    from stt.recognition.pipeline import Segmenter
    from stt.settings import SPEECH

    class Voice:
        def accept_waveform(self, x):
            pass

        def reset(self):
            pass

        def empty(self):
            return True

        def flush(self):
            pass

        def is_speech_detected(self):
            return True

    x = np.ones(16000 * 9, "<f4").tobytes()
    opts = dict(SPEECH, maximum=5)
    pipe = Segmenter(Voice(), opts)
    iterator = pipe.feed(x, True)
    first = next(iterator)
    state = pipe.checkpoint()
    pending = x[4 * state["start"] :]
    fresh = Segmenter(Voice(), opts)
    received = list(fresh.feed(fresh.restore(state, pending), True))
    assert received == list(iterator)
    assert received[0].left == first.right


def test_empty_target(d, window):
    say(d, "My previous paragraph.")
    say(d, "Computer new paragraph")
    for suffix in ("word", "paragraph", "sentence"):
        say(d, "Computer delete last " + suffix)
        assert window.docs.content() == "My previous paragraph.\n\n"
        assert d.phrases.history[-1].result.warnings


def test_quoted_reference():
    raw = "He said, “Computer new paragraph.”"
    assert not process(raw).commands
    assert process(raw).text == raw
