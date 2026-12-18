import json
import os
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtWidgets import QPlainTextEdit

from stt.audio.controller import State
from stt.cleanup.models import profile
from stt.gui.lab import Lab
from stt.gui.lab_pipeline import Sandbox, command_report, commands, seed
from stt.lab.metrics import distance, distribution, evaluate, revisions
from stt.lab.passages import PASSAGES
from stt.lab.report import Trace, signal
from stt.lab.storage import FORMAT, Sessions, checksum, export
from stt.recognition import models


@pytest.mark.parametrize(
    "ref,hyp,errors,wer",
    [
        ("a b c", "a d c", 1, 1 / 3),
        ("a b", "a", 1, 0.5),
        ("one", "two three", 2, 2),
        ("", "hello", 1, None),
        ("", "", 0, None),
        ("“I’m” café", "I'm cafe\u0301", 0, 0),
        ("twenty-one", "twenty one", 0, 0),
        ("21", "twenty one", 2, 2),
        ("can't", "cant", 1, 1),
        ("Dr.", "doctor", 1, 1),
    ],
)
def test_score(ref, hyp, errors, wer):
    s = evaluate(ref, hyp, alignment=True)
    assert s["errors"] == errors and s["wer"] == wer
    assert s["correct"] + s["substitutions"] + s["deletions"] == s["words"]
    assert sum(s[k] for k in ("substitutions", "insertions", "deletions")) == errors


def test_marks():
    s = evaluate("One, two three?", "one two three!", alignment=True)
    assert s["sentences"]["precision"] == 1 and s["punctuation"]["hits"] == 0
    assert s["punctuation"]["expected"] == 2 and s["punctuation"]["predicted"] == 1
    assert s["capitalization"] == 2 / 3 and s["strict_wer"] == 2 / 3
    assert "capitalization" in s["alignment"][0][0]
    assert evaluate("one two", "one two")["punctuation"]["f1"] is None
    assert evaluate("a", "A")["cer"] == 1
    assert distance("kitten", "sitting") == 3
    assert evaluate("word.", "word.")["punctuation"]["f1"] == 1


def test_vocabulary():
    s = evaluate(
        "Tray RB saw Crem with cream", "Tray RB saw cream with Crem", ["Crem"], ["Tray RB"]
    )
    assert s["names"]["accuracy"] == 1 and s["preferred"]["accuracy"] == 0


def test_review():
    r = revisions("one two", "two!", 60, 10, {"Intentional rewrite": 5, "Punctuation error": 1})
    assert r["deleted"] == 1 and r["manual_per_1000"] == 500 and r["punctuation_edits"] == 1
    assert "wer" not in r and r["accepted_wpm"] == 60 / 70


def test_levels():
    data = np.r_[np.ones(80000) * 0.001, np.ones(160000) * 0.1].astype("<f4")
    s = signal(data.tobytes(), [], [80000, 240000], [], False)
    assert s["snr_db"] == 40 and s["prompt_steps_without_segments"] == [2]
    assert "clipping" in signal(data.tobytes(), [], [], [], True)["advice"]
    assert distribution([1, 2, 3])["median"] == 2
    t = Trace()
    t.commit(dict(inference=0.25))
    assert t.report()["inference"]["max"] == 250


def record(audio):
    return dict(
        schema=1,
        capture_intervals=[],
        guide=[],
        cuts=[],
        changes=[],
        interruptions=[],
        input_format="synthetic",
        dataset="Reading",
        reference="α",
        microphone="Synthetic",
        profile="Clean Dictation",
        passage="One",
        sha256=checksum(audio),
        format=FORMAT,
        frames=len(audio) // 4,
        environment=dict(model="test"),
        configuration=dict(silence=550, books=[]),
        texts=dict(B="α", C="α", D="α"),
        scores={},
        metrics={},
        timings_ms={},
    )


def test_sessions(tmp_path):
    store = Sessions(tmp_path)
    audio = bytes(16000)
    r = record(audio)
    for i in range(105):
        key = store.save(str(i), r, audio)
    assert len(store.page()) == 100 and len(store.page(100)) == 5
    assert store.load(key) == (r, None)
    key = store.save("saved", r, audio, retain=True)
    assert store.load(key) == (r, audio)
    store.rename(key, "changed")
    assert store.page()[0][1] == "changed"
    store.delete(key)
    with pytest.raises(ValueError):
        store.load(key)
    with pytest.raises(ValueError):
        store.save("broken", r, b"bad", retain=True)
    with pytest.raises(ValueError):
        store.save("empty", {})
    for ext in ("json", "csv", "md"):
        path = tmp_path / ("result." + ext)
        export(path, [r])
        assert "α" in path.read_text()
    assert json.loads((tmp_path / "result.json").read_text()) == [r]


def test_passages():
    assert len(PASSAGES) >= 24 and all(100 <= len(x.split()) <= 200 for x in PASSAGES.values())


@pytest.mark.parametrize("name", commands())
def test_isolation(name, qapp):
    edit = QPlainTextEdit()
    owner = SimpleNamespace(edit=edit, policy=profile(), anchor=edit.textCursor())
    p = Sandbox(owner)
    seed(p, name)
    spoken = commands()[name]
    msg = dict(text=spoken, segment=0)
    p.commit(msg)
    r = command_report(name, spoken, spoken, msg["cleanup"].commands, p)
    assert r["interpreted"] and r["executed"] and not r["unintended"]


@pytest.fixture
def lab(window, qtbot, monkeypatch):
    monkeypatch.setattr("stt.gui.lab.check_installation", lambda: None)
    window.edit.setPlainText("private draft")
    dlg = Lab(window)
    dlg.resize(660, 480)
    dlg.show()
    qtbot.wait(20)
    yield dlg
    dlg.reject()
    assert window.edit.toPlainText() == "private draft"


def test_lab_cancel(lab, monkeypatch):
    monkeypatch.setattr("stt.gui.dictation.models.status", lambda path: "")
    monkeypatch.setattr(lab.d, "launch", lambda: None)
    assert lab.rec.state == State.IDLE
    lab.begin()
    assert lab.rec.state == State.RECORDING
    lab.rec.devices.set()
    assert lab.rec.state == State.PAUSED
    assert lab.interruptions
    lab.cancel_test()
    assert lab.rec.take is None and not lab.d.session and not lab.store.page()


def test_real_lab(lab, qtbot, monkeypatch):
    if not os.getenv("STT_TEST_MODELS") or not os.getenv("STT_TEST_WAV"):
        pytest.skip("Set official fixture variables")
    monkeypatch.setattr(models, "location", lambda: Path(os.environ["STT_TEST_MODELS"]))
    with wave.open(os.environ["STT_TEST_WAV"]) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2")
    lab.use_custom("old portrait")
    lab.begin()
    assert lab.rec.segment.push(x.repeat(6).tobytes())
    lab.d.stop()
    qtbot.waitUntil(lambda: not lab.busy, timeout=40000)
    r = lab.record
    assert r and all("old portrait" in r["texts"][k].lower() for k in "ABCD")
    assert r["timings_ms"]["inference"]["n"] >= 1
    key = lab.store.save("fixture", r, lab.audio, retain=True)
    audio = lab.audio
    lab.pages()
    lab.saved.selectRow(0)
    lab.open_session(True)
    qtbot.waitUntil(lambda: not lab.busy, timeout=40000)
    assert lab.audio == audio and lab.record["texts"] == r["texts"]
    assert lab.record["transport"] == "accelerated replay"
    assert lab.store.load(key)[1] == audio


def test_controlled_audio():
    import sys
    from importlib import import_module

    sys.path.insert(0, str(Path(__file__).parents[1] / "benchmarks"))
    try:
        variants = import_module("conditions").variations
        x = np.sin(np.arange(32000) * 0.1).astype("f")
        a, b = dict(variants(x)), dict(variants(x))
        assert len(a) == 16
        for key, value in a.items():
            assert np.array_equal(value, b[key])
    finally:
        sys.path.pop(0)


def test_lab_natural_review(lab):
    from stt.gui.lab import NATURAL

    r = record(bytes(64000))
    r.update(dataset=NATURAL, reference="", texts=dict(B="A test", C="A test", D="A test"))
    lab.record = r
    lab.show_record()
    review = lab.results
    review.tabs.setCurrentIndex(review.review_index)
    review.reason.setCurrentText("Intentional rewrite")
    review.final.insertPlainText("First, ")
    review.approve()
    assert r["review"]["manual"] == 0 and r["approved"] == "First, A test"
    assert r["review"]["operations"] == {"Intentional rewrite": 1}
    assert review.final.isReadOnly()


def test_lab_guide(lab, monkeypatch):
    from stt.gui.lab import MIC

    monkeypatch.setattr("stt.gui.dictation.models.status", lambda path: "")
    monkeypatch.setattr(lab.d, "launch", lambda: None)
    lab.section.setCurrentText(MIC)
    lab.begin()
    lab.rec.take.stats.frames = 80000
    lab.progress()
    assert lab.rec.state == State.PAUSED and lab.step == 1
    lab.toggle()
    assert lab.cuts == [80000] and lab.rec.state == State.RECORDING
    lab.cancel_test()


def test_private_dictionary_comparison(lab):
    from stt.gui.lab_pipeline import Comparison, index
    from stt.lab.report import build_report
    from stt.vocabulary.models import PERSONAL, Book, Term

    books = {PERSONAL: Book(id=PERSONAL), "p": Book("Story", "p", enabled=False)}
    rules = {
        "a": Term("Crem", ("cream",), mode="Auto"),
        "b": Term("Blue_Book", ("blue book",), book="p", mode="Auto"),
    }
    d = lab.d
    d.session_profile = "Clean Dictation"
    d.anchor = d.edit.textCursor()
    c = Comparison(d, index((books, rules, {}), False), set(books), "")
    msg = dict(text="Um, bring cream and the blue book.", segment=0, start=0, end=1)
    d.phrases.commit(msg)
    c.append(msg)
    texts = c.snapshot()
    assert texts["B"].startswith("Um") and texts["C"] == "Bring cream and the blue book."
    assert texts["Personal"] == "Bring Crem and the blue book."
    assert texts["Project"] == "Bring cream and the Blue_Book."
    assert texts["D"] == "Bring Crem and the Blue_Book."
    data = bytes(64000)
    r = record(data)
    r.update(
        texts=texts,
        reference="Bring cream and the Blue_Book.",
        terms=["Crem", "Blue_Book"],
        names=[],
        segments=c.messages,
        changes=c.changes,
        direct_blocks=0,
    )
    build_report(r, data, {}, False)
    effect = r["scores"]["D"]["vocabulary_effect"]
    assert effect["corrected"] == 1 and effect["ordinary_word_risks"] == 1
    assert "After vocabulary" in r["scores"]["D"]["observed"].values()
    assert lab.catalog[1] == {} and not books["p"].enabled


def test_replay_recovery(lab, monkeypatch):
    d = lab.d
    launches = []
    monkeypatch.setattr(d, "launch", lambda: launches.append(1))
    d.replay(bytes(64000), [])
    d.pump()
    d.failure()
    assert d.retried and len(launches) == 2
    d.failure()
    assert d.phase.name == "RETRY"
    lab.cancel_test()
    assert not d.session and d.replay_data is None


def test_full_scale_counts():
    from stt.audio.pcm import Converter, Format

    conv = Converter(Format(48000, 2, "Int16"))
    conv.measure = True
    conv.feed(np.array([-32768, 32767, 0, 2, 3, 4], "i2").tobytes(), True)
    assert conv.input_samples == 6 and conv.clipped_samples == 2


def test_boundary_abbreviations():
    text = "Dr. Green ordered 2.5 pounds. How much?"
    s = evaluate(text, text)
    assert s["sentences"]["expected"] == 2 and s["sentences"]["hits"] == 2


def test_invalid_saved_boundaries(tmp_path):
    s = Sessions(tmp_path)
    data = bytes(400)
    broken = record(data)
    broken["cuts"] = [101]
    with pytest.raises(ValueError):
        s.save("test", broken, data, retain=True)


def test_audio_save_opt_in_is_per_save(lab):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QCheckBox

    lab.audio = bytes(400)
    lab.record = record(lab.audio)
    for expected in (True, False):

        def choose():
            dialog = QApplication.activeModalWidget()
            box = dialog.findChild(QCheckBox)
            assert not box.isChecked()
            box.setChecked(expected)
            dialog.accept()

        QTimer.singleShot(20, choose)
        lab.save()
        assert lab.rows[0][-1] == expected


def test_profile_preserves_passage(lab):
    lab.use_custom("# Example\nCafé — sample.")
    lab.profile.setCurrentText("Fiction")
    assert lab.reference.toPlainText() == "# Example\nCafé — sample."


def test_no_saved_audio_activation(lab):
    data = bytes(400)
    lab.store.save("no audio", record(data), data)
    lab.pages()
    lab.saved.selectRow(0)
    lab.open_session(True)
    assert lab.rec.state == State.IDLE and not lab.busy
    assert "requires saved audio" in lab.status.text()
