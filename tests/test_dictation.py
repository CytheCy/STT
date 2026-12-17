import asyncio
import os
import wave
from pathlib import Path

import numpy as np
import pytest
from conftest import Device
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from stt.audio.controller import State
from stt.documents.text import Text
from stt.gui.dictation import Dictation, Phase, insert
from stt.gui.preferences import Settings
from stt.recognition import RecognitionError, Result, models
from stt.recognition.backlog import SECOND, Backlog
from stt.recognition.pipeline import Phrase, Segmenter, reconcile
from stt.recognition.provider import Parakeet
from stt.recognition.scoring import score
from stt.settings import SPEECH, Preferences


@pytest.fixture
def session(window, monkeypatch):
    monkeypatch.setattr("stt.gui.dictation.availability", lambda: Phase.READY)
    monkeypatch.setattr(Dictation, "launch", lambda self: None)
    window.controls.mode.setCurrentIndex(0)
    yield window.speech
    window.speech.cancel()


def result(d, text, number=0, session=None):
    d.message(dict(kind="result", session=session or d.session, segment=number, text=text))


def ack(d):
    d.message(dict(kind="ack", session=d.session, final=True, speech=False))


def test_flush_disconnect(window, session, qtbot):
    d = session
    qtbot.keyClick(window.edit, Qt.Key_F9)
    assert d.phase == Phase.LISTENING and not d.loaded
    window.rec.segment.push(bytes(48000 * 4))
    qtbot.keyClick(window.edit, Qt.Key_F10)
    assert d.phase == Phase.PAUSED
    assert d.queue.seconds == 1
    result(d, "Yes.")
    ack(d)
    qtbot.keyClick(window.edit, Qt.Key_F10)
    assert d.phase == Phase.LISTENING
    window.devices.set()
    assert d.phase == Phase.DISCONNECTED
    window.devices.set(Device(b"1"))
    assert window.rec.state == State.PAUSED
    ack(d)
    window.controls.toggle_pause()
    assert d.phase == Phase.LISTENING
    window.controls.toggle()
    assert d.phase == Phase.FINISHING
    result(d, "No.", 1)
    ack(d)
    assert d.phase == Phase.READY and window.docs.content() == "Yes. No."
    assert window.rec.take is None


def test_order_cancel_and_late(window, session, qtbot):
    d = session
    d.start("")
    old = d.session
    result(d, "One")
    result(d, "One")
    assert window.docs.content() == "One"
    qtbot.keyClick(window.edit, Qt.Key_Escape)
    assert not d.session
    d.start("")
    result(d, "Late", 1, old)
    result(d, "Two")
    result(d, "Gap", 2)
    assert window.docs.content() == "One Two"
    assert d.phase == Phase.ERROR and window.rec.state == State.IDLE


def test_document_guard(window, session):
    d = session
    d.start("")
    uid = d.session
    result(d, "Here")
    window.docs.new()
    assert d.session and window.docs.content() == "Here"
    window.docs.replace(Text("other"))
    result(d, "Late", 1, uid)
    assert window.docs.content() == "other" and not d.session


def test_edit_anchor(window, session):
    e = window.edit
    e.setPlainText("A cat.")
    c = e.textCursor()
    c.setPosition(2)
    e.setTextCursor(c)
    session.start("")
    e.moveCursor(QTextCursor.Start)
    e.insertPlainText("🌻 ")
    e.moveCursor(QTextCursor.Start)
    result(session, "very")
    result(session, "very", 1)
    assert e.textCursor().position() == 0
    assert window.docs.content() == "🌻 A very very cat."
    e.undo()
    assert window.docs.content() == "🌻 A very cat."
    e.redo()
    assert window.docs.content() == "🌻 A very very cat."


@pytest.mark.parametrize(
    "content,pos,text,expected",
    [
        ("Hi!", 2, "there", "Hi there!"),
        ("a\n\nb", 2, "Hello", "a\nHello\nb"),
        ("a", 1, ", really", "a, really"),
        ("“”", 1, "Yes", "“Yes”"),
    ],
)
def test_join(window, content, pos, text, expected):
    window.edit.setPlainText(content)
    anchor = window.edit.textCursor()
    anchor.setPosition(pos)
    insert(anchor, text)
    assert window.docs.content() == expected


def test_shutdown_pending(window, session):
    session.start("")
    assert not window.close()
    assert session.phase == Phase.FINISHING
    ack(session)
    assert window.close()


def test_options(window, session):
    p = window.prefs
    assert not p.get("listen")
    p.set("listen", "corrupt")
    assert not p.get("listen")
    p.set("threads", -1)
    assert p.get("threads") == SPEECH["threads"]
    p.set("listen", True)
    window.startup()
    assert session.phase == Phase.LISTENING
    session.cancel()
    dlg = Settings(window)
    dlg.defaults()
    dlg.accept()
    assert not Preferences().get("listen")


def test_overload(window, session):
    session.start("")
    for _ in range(240):
        session.queue.append(bytes(SECOND))
    session.pump()
    assert session.phase == Phase.PAUSED
    assert session.queue.seconds == 240


def test_backlog_boundary():
    q = Backlog()
    q.append(b"123")
    q.append(None)
    q.append(b"456")
    assert q.pop() == (b"123", False)
    assert q.pop() == (b"", True)
    assert q.pop() == (b"456", False)
    assert q.pop() is None
    q.size = 300 * SECOND
    with pytest.raises(BufferError):
        q.append(b"x")


class Voice:
    def reset(self):
        pass

    def accept_waveform(self, x):
        self.speech = bool(x.any())

    def is_speech_detected(self):
        return self.speech

    def empty(self):
        return True

    def flush(self):
        pass


def test_short_trailing_and_preroll():
    s = Segmenter(Voice(), SPEECH)
    assert not list(s.feed(bytes(64000)))
    voice = np.ones(2401, "<f4").tobytes()
    (phrase,) = s.feed(voice, True)
    assert phrase.audio.endswith(voice)
    assert 0 < phrase.start <= 16000 - 350 * 16
    assert phrase.start + len(phrase.audio) // 4 == 18401


def test_long_continuity():
    s = Segmenter(Voice(), SPEECH)
    x = np.random.default_rng(3).uniform(-1, 1, 16000 * 75).astype("<f4").tobytes()
    parts = list(s.feed(x, True))
    assert len(parts) >= 5
    for a, b in zip(parts, parts[1:]):
        assert a.right == b.left and a.audio[-32000:] == b.audio[:32000]
    assert b.start + len(b.audio) // 4 == 75 * 16000
    for part in parts:
        assert part.audio == x[4 * part.start : 4 * part.start + len(part.audio)]


def test_overlap_repetitions():
    r = Result("had had", 0, 2, True, words=(("had", 0.8), ("had", 1.1)))
    assert reconcile(r, Phrase(b"", 0)) == "had had"
    assert reconcile(r, Phrase(b"", 0, right=16000)) == "had"
    assert reconcile(r, Phrase(b"", 0, left=16000)) == "had"


def test_scoring():
    r = score("One, two three four.", "one two five.")
    assert r["errors"] == 2 and r["wer"] == 0.5
    assert r["capitalization"] == 0.5 and r["punctuation"] == 0
    assert score("No.", "No. No.")["insertions"] == ["No"]


def test_uninstalled(window, tmp_path):
    window.speech.start("")
    assert window.speech.phase == Phase.MISSING and window.rec.state == State.IDLE
    with pytest.raises(RecognitionError):
        asyncio.run(Parakeet().load(tmp_path))


def test_integrity_interrupt(tmp_path, monkeypatch):
    import hashlib

    folder = tmp_path / "local"
    folder.mkdir()
    (folder / "test").write_bytes(b"ok")
    monkeypatch.setattr(models, "FILES", {"test": (2, hashlib.sha256(b"ok").hexdigest())})
    models.install(folder)
    prev = models.location().resolve()

    def interrupt(*args):
        raise InterruptedError

    with pytest.raises(InterruptedError):
        models.install(folder, interrupt)
    assert models.location().resolve() == prev
    models.validate(prev)
    (folder / "test").write_bytes(b"no")
    with pytest.raises(ValueError):
        models.install(folder)
    assert (prev / "test").read_bytes() == b"ok"
    (prev / "test").write_bytes(b"x")
    assert "Damaged" in models.status(prev)


@pytest.fixture
def real(monkeypatch):
    if not os.getenv("STT_TEST_MODELS"):
        pytest.skip("Set STT_TEST_MODELS and STT_TEST_WAV for real CPU integration")
    path = Path(os.environ["STT_TEST_MODELS"])
    monkeypatch.setattr(models, "location", lambda: path)
    with wave.open(os.environ["STT_TEST_WAV"]) as f:
        assert (f.getnchannels(), f.getframerate(), f.getsampwidth()) == (1, 16000, 2)
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2")
    return x


def test_real_worker(window, qtbot, real):
    d = window.speech
    window.controls.mode.setCurrentIndex(0)
    for x in [np.zeros_like(real), real]:
        d.start("")
        assert d.session
        assert window.rec.segment.push(x.repeat(3).repeat(2).tobytes())
        d.stop()
        qtbot.waitUntil(lambda: not d.session, timeout=25000)
        assert d.phase == Phase.READY and d.loaded
        if not x.any():
            assert not window.docs.content()
        else:
            assert "old portrait" in window.docs.content().lower()
        d.unload()
        assert not d.loaded and not d.process


def test_real_crash(window, qtbot, real):
    d = window.speech
    d.start("")
    qtbot.waitUntil(lambda: d.loaded, timeout=20000)
    d.process.kill()
    qtbot.waitUntil(lambda: not d.session)
    assert d.phase == Phase.ERROR
    assert window.rec.take is None


def test_personal_test_private(window, session):
    from stt.gui.speech_settings import Reading

    window.edit.insertPlainText("manuscript")
    dialog = Settings(window)
    test = Reading(dialog)
    test.choice.setCurrentIndex(1)
    test.toggle()
    assert test.rec.state == State.RECORDING
    assert window.rec.state == State.IDLE
    test.d.message(
        dict(kind="result", session=test.d.session, segment=0, text="Here is Mara.", seconds=0.25)
    )
    test.toggle()
    ack(test.d)
    assert "Word error rate" in test.feedback.text()
    assert "0.25 s" in test.feedback.text()
    assert window.docs.content() == "manuscript"
    test.reject()
    dialog.reject()


def test_save_race(window, session, monkeypatch, tmp_path):
    window.docs.path = tmp_path / "doc"
    session.start("")
    result(session, "First.")

    def writing(parent, title, fn, *args):
        result(session, "Late.", 1)
        fn(*args)

    monkeypatch.setattr("stt.gui.documents.run", writing)
    assert window.docs.save()
    assert window.docs.path.read_text() == "First."
    assert window.docs.content() == "First. Late."
    assert window.edit.document().isModified()


def test_startup_requires_exact_id(window, session):
    from stt.audio.devices import preference

    window.launch_key = preference(Device(b"gone"))
    window.prefs.set("listen", True)
    window.startup()
    assert not session.session and not window.rec.take


def test_pending_selection(window, session):
    window.edit.setPlainText("Keep this.")
    window.edit.moveCursor(QTextCursor.End)
    session.start("")
    c = window.edit.textCursor()
    c.setPosition(0)
    c.setPosition(4, QTextCursor.KeepAnchor)
    window.edit.setTextCursor(c)
    result(session, "More.")
    assert window.edit.textCursor().selectedText() == "Keep"
    assert window.docs.content() == "Keep this. More."


def test_archive_rejected(tmp_path):
    malicious = tmp_path / "model.tar.bz2"
    malicious.write_bytes(b"not a release")
    with pytest.raises(ValueError, match="SHA-256"):
        models.install(malicious)
    assert not models.location().exists()


def test_backlog_bytes():
    q = Backlog()
    data = bytes(SECOND * 2 + 10)
    q.append(data)
    assert [len(q.pop()[0]) for _ in range(3)] == [SECOND, SECOND, 10]
    assert q.seconds == 0


def test_split_followed_by_silence():
    vad = Voice()
    pipe = Segmenter(vad, dict(SPEECH, maximum=5))
    data = np.ones(16000 * 5 + 512, "<f4").tobytes()
    assert len(list(pipe.feed(data))) == 1
    assert len(list(pipe.feed(bytes(SECOND)))) == 1
    assert not pipe.active
    assert not list(pipe.feed(bytes(SECOND * 10), True))


def test_real_short_and_continuous(real):
    from stt.recognition.pipeline import detector

    path = models.location()
    opts = dict(SPEECH, maximum=5, silence=2000)
    vad = detector(path, opts)
    pipeline = Segmenter(vad, opts)
    x = real.astype("<f4") / 32768
    parts = list(pipeline.feed(np.tile(x, 4).tobytes(), True))
    assert len(parts) > 4 and any(p.right for p in parts)
    assert all(len(p.audio) <= SECOND * 5 + 2048 for p in parts)
    assert not list(pipeline.feed(bytes(SECOND * 6), True))


def test_mock_worker_sessions(monkeypatch, tmp_path):
    import io
    import json
    from types import SimpleNamespace

    from stt.recognition import worker

    events = []

    class MockProvider:
        def __init__(self, threads):
            assert threads == SPEECH["threads"]

        async def load(self, path):
            assert path == tmp_path
            events.append("load")

        async def unload(self):
            events.append("unload")

        async def submit(self, audio, start, session, segment):
            events.append((session, segment, start))
            yield Result(
                "No.", start / 16000, (start + len(audio) // 4) / 16000, True, session, segment
            )

    def line(fields):
        return json.dumps(fields).encode() + b"\n"

    audio = np.ones(4000, "<f4").tobytes()
    data = line([str(tmp_path), SPEECH])
    for name in ["first", "first", "second"]:
        data += line([name, len(audio), True]) + audio
    monkeypatch.setattr(worker.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(data)))
    monkeypatch.setattr(worker, "Parakeet", MockProvider)
    monkeypatch.setattr(worker, "detector", lambda *args: Voice())
    monkeypatch.setattr(worker, "send", lambda kind, **fields: events.append(kind))
    asyncio.run(worker.serve())
    assert events == [
        "load",
        "ready",
        "processing",
        ("first", 0, 0),
        "result",
        "ack",
        "processing",
        ("first", 1, 4000),
        "result",
        "ack",
        "processing",
        ("second", 0, 0),
        "result",
        "ack",
        "unload",
    ]


def test_provider_cancel_loading(monkeypatch, tmp_path):
    from threading import Event

    gate = Event()
    began = Event()
    provider = Parakeet()

    def delayed(path):
        began.set()
        gate.wait(3)
        return object()

    monkeypatch.setattr(provider, "_load", delayed)

    async def exercise():
        task = asyncio.create_task(provider.load(tmp_path))
        try:
            assert await asyncio.to_thread(began.wait, 2)
            await provider.cancel()
        finally:
            gate.set()
        await task
        assert provider.engine is None
        with pytest.raises(RecognitionError):
            await anext(provider.submit(bytes(100), 0))
        await provider.load(tmp_path)
        assert provider.engine is not None
        await provider.unload()
        assert provider.engine is None

    asyncio.run(exercise())


def test_validation_dialog(window):
    from threading import get_ident

    from stt.gui.speech_settings import model_job

    gui = get_ident()

    def work(progress):
        assert get_ident() != gui
        progress("File", 100)

    model_job(window, work)


def test_end_marker_while_processing(window, session):
    session.start("")
    session.message(dict(kind="processing", session=session.session))
    assert session.processing and window.rec.state == State.RECORDING
    window.controls.toggle_pause()
    window.controls.toggle_pause()
    session.stop()
    assert session.pending == 2
    result(session, "No.")
    ack(session)
    assert session.phase == Phase.FINISHING
    result(session, "No.", 1)
    ack(session)
    assert window.docs.content() == "No. No."
    assert session.phase == Phase.READY


def test_real_vocabulary(window, qtbot, real):
    from stt.vocabulary.models import Term

    v = window.vocabulary
    assert v.save(terms=[Term("Old_Portrait", ("old portrait",), mode="Auto")])
    d = window.speech
    window.controls.mode.setCurrentIndex(0)
    d.start("")
    assert d.session
    assert window.rec.segment.push(real.repeat(3).repeat(2).tobytes())
    d.stop()
    qtbot.waitUntil(lambda: not d.session, timeout=25000)
    assert d.phase == Phase.READY
    assert window.docs.content().count("Old_Portrait") == 1
    assert any("old portrait" in e.result.original.lower() for e in d.phrases.history)
