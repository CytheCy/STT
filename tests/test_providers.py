"""Tiny synthetic bundles by default. Real inference requires explicit external assets."""

import asyncio
import hashlib
import os
import wave
from dataclasses import replace
from pathlib import Path
from threading import Event

import numpy as np
import pytest

from stt.gui.dictation import Phase
from stt.lab.comparison import alignments, measurements
from stt.lab.metrics import evaluate
from stt.recognition import RecognitionError, Result, models
from stt.recognition.provider import create, word_times
from stt.settings import Preferences


@pytest.mark.parametrize("key", models.CATALOG)
def test_registration(key):
    engine = create(key, 2)
    assert engine.key == key and engine.model == models.CATALOG[key]
    caps = engine.capabilities()
    assert {"final", "en", "cpu"} <= caps
    if key in ("qwen-06", "qwen-17"):
        assert caps == {"final", "en", "cpu", "force_language", "vocabulary"}
    else:
        assert not caps.intersection(("streaming", "confidence", "vocabulary"))
        assert ("force_language" in caps) == (engine.model.provider == "whisper.cpp")
        assert ("word_onsets" in caps) == (engine.model.provider == "sherpa-onnx")
    assert models.files(key)[models.VAD] == models.FILES[models.VAD]
    assert models.status(models.path_for(key), key)
    assert not engine.engine
    with pytest.raises(RecognitionError):
        asyncio.run(engine.load(models.path_for(key)))


@pytest.mark.parametrize(
    "kwargs", [dict(key="../../tmp"), dict(threads=0), dict(language="fr"), dict(vocabulary=("a",))]
)
def test_reject_unsupported(kwargs):
    with pytest.raises(RecognitionError):
        create(**kwargs)


def test_parallel_bundles_and_transfer(tmp_path, monkeypatch):
    def meta(data):
        return len(data), hashlib.sha256(data).hexdigest()

    sources = tmp_path / "source"
    sources.mkdir()
    monkeypatch.setitem(models.FILES, models.VAD, meta(b"vad"))
    (sources / models.VAD).write_bytes(b"vad")
    for key in ["distil-q5_0", "turbo-q5_0"]:
        spec = models.CATALOG[key]
        monkeypatch.setitem(models.CATALOG, key, replace(spec, size=2, digest=meta(b"ok")[1]))
        file = sources / spec.filename
        file.write_bytes(b"ok")
        models.install(file, key=key)
        current = models.path_for(key)
        old = current.resolve()
        file.write_bytes(b"no")
        with pytest.raises(ValueError):
            models.install(file, key=key)
        assert current.resolve() == old
        models.install(old, key=key)
        assert current.resolve() != old
        models.validate(current, key=key)
        assert not old.exists()
    models.remove("distil-q5_0")
    assert not models.path_for("distil-q5_0").exists()
    models.validate(models.path_for("turbo-q5_0"), key="turbo-q5_0")
    assert not models.location().exists()


def test_reject_foreign_link(tmp_path):
    link = models.path_for("parakeet-v3")
    link.parent.mkdir()
    link.symlink_to(tmp_path)
    with pytest.raises(ValueError):
        models.remove("parakeet-v3")
    assert link.exists()


def test_switch_rollback_and_pending(window, monkeypatch):
    d = window.speech
    window.edit.setPlainText("α私")
    monkeypatch.setattr("stt.gui.dictation.available_model", lambda k: Phase.READY)
    monkeypatch.setattr(d, "launch", lambda: None)
    d.session = "pending"
    assert not d.switch("parakeet-v3")
    d.session = None
    assert d.switch("parakeet-v3")
    d.start("")
    assert not d.session and not d.switch(models.DEFAULT)
    d.failure()
    assert not d.loaded and d.phase == Phase.ERROR
    assert Preferences().get("model") == models.DEFAULT
    assert d.switch("parakeet-v3")
    d.message(dict(kind="ready", model="turbo-f16", seconds=1))
    assert not d.loaded and not d.switching
    assert d.switch("parakeet-v3")
    d.message(dict(kind="ready", model="parakeet-v3", seconds=1))
    assert d.loaded and Preferences().speech()["model"] == "parakeet-v3"
    d.unload()
    assert not d.loaded and window.edit.toPlainText() == "α私"


def test_cancellation_during_decode(monkeypatch):
    p = create("distil-q8_0")
    p.engine = object()
    entered, gate = Event(), Event()

    def decode(*args):
        entered.set()
        gate.wait(4)
        return Result("late", 0, 1, True)

    monkeypatch.setattr(p, "_decode", decode)

    async def exercise():
        it = p.submit(bytes(64000), 0)
        request = asyncio.create_task(anext(it, None))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            await p.cancel()
        finally:
            gate.set()
        assert await request is None
        await p.unload()
        with pytest.raises(RecognitionError):
            await anext(p.submit(b"", 0))

    asyncio.run(exercise())


def test_native_segment_times_and_empty(monkeypatch):
    from types import SimpleNamespace

    class Lib:
        def stt_decode(self, handle, data, size, threads, suppress):
            assert size == 16000 and threads == 2 and not suppress
            return handle

        def stt_segment(self, handle, index, a, b):
            a._obj.value, b._obj.value = 15, 70
            return b" test"

    context = SimpleNamespace(handle=1, lib=Lib())
    p = create("turbo-f16", 2)
    r = p._decode(context, bytes(64000), 16000, "s", 4)
    assert r.segments == ((" test", 1.15, 1.7),) and not r.words
    assert (r.start, r.end, r.session, r.segment) == (1, 2, "s", 4)
    context.handle = 0
    assert p._decode(context, bytes(64000), 0, "", 0).text == ""
    assert not word_times(SimpleNamespace(tokens=["a"], timestamps=[], text="a"), 0)


def test_paired_sites():
    ref = "First second. Third?"

    def record(text):
        return dict(
            sha256="abc",
            reference=ref,
            scores={"B": evaluate(ref, text, alignment=True)},
            recognition_seconds=1.2,
            frames=16000,
            segments=[dict(cpu=2, inference=1, peak_mib=700)],
            environment=dict(model="test", precision="F16"),
        )

    data = [record("FIRST wrong. Third?"), record("First wrong. Extra third")]
    sites = list(alignments(data, "B"))
    assert [r[0] for r in sites] == [
        "Corrected by alternative",
        "New error",
        "Shared error site",
        "New error",
    ]
    assert "additional" in sites[1][-1] and "punctuation" in sites[3][-1]
    assert measurements(data[0], "B")[-3:] == [1.2, 700, 2]
    data[0]["sha256"] = "mismatch"
    with pytest.raises(ValueError):
        list(alignments(data, "B"))


def test_batch_same_audio_and_cancellation(window, monkeypatch, qtbot):
    from stt.gui.lab import Lab
    from stt.lab.storage import FORMAT, checksum

    monkeypatch.setattr("stt.gui.lab.check_installation", lambda: None)
    lab = Lab(window)
    lab.model.addItem("v3", "parakeet-v3")
    audio = bytes(64000)
    record = dict(
        schema=1,
        capture_intervals=[],
        guide=[],
        cuts=[5000],
        changes=[],
        interruptions=[],
        input_format="synthetic",
        dataset="Reading Tests",
        reference="First",
        microphone="simulated",
        profile="Clean Dictation",
        passage="One",
        sha256=checksum(audio),
        format=FORMAT,
        frames=len(audio) // 4,
        environment=dict(model="test"),
        configuration=dict(silence=550, books=[]),
        texts=dict(B="", C="", D=""),
        scores={},
        metrics=dict(input_clipped=False),
        timings_ms={},
    )
    lab.store.save("s", record, audio, retain=True)
    lab.pages()
    lab.saved.selectRow(0)
    monkeypatch.setattr("stt.gui.model_comparison.choose_models", lambda *args: [0, 1])
    calls = []
    monkeypatch.setattr(lab.d, "launch", lambda: None)
    original = lab.d.replay

    def replay(data, cuts):
        calls.append((data, cuts[:], lab.settings.options["model"]))
        original(data, cuts)

    monkeypatch.setattr(lab.d, "replay", replay)
    try:
        lab.compare_models()
        assert lab.busy
        lab.d.session = None
        lab.d.timer.stop()
        lab.position = 0
        lab.direct_parts = []
        lab.direct_done("", -1)
        qtbot.waitUntil(lambda: len(calls) == 2)
        assert calls == [(audio, [5000], models.DEFAULT), (audio, [5000], "parakeet-v3")]
        lab.cancel_test()
        assert not lab.batch and lab.audio is None
        assert window.prefs.get("model") == models.DEFAULT
    finally:
        lab.shutdown()
        lab.deleteLater()


@pytest.mark.parametrize("key", models.CATALOG)
def test_real_provider(window, qtbot, monkeypatch, key):
    if not os.getenv("STT_TEST_ALL_MODELS"):
        pytest.skip(
            "Set STT_TEST_ALL_MODELS to STT data directory with installed runtime and bundles"
        )
    base = Path(os.environ["STT_TEST_ALL_MODELS"])
    dest = Path(os.environ["XDG_DATA_HOME"]) / "STT"
    dest.mkdir(exist_ok=True)
    for name in ("runtime", "models"):
        (dest / name).symlink_to(base / name)
    with wave.open(os.environ["STT_TEST_WAV"]) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2")
    d = window.speech
    window.prefs.set("threads", 4)
    assert d.switch(key)
    qtbot.waitUntil(lambda: not d.switching, timeout=90000)
    assert d.loaded
    proc = d.process
    commits = []
    d.committed.connect(commits.append)
    d.start("")
    assert window.rec.segment.push(x.repeat(6).tobytes())
    d.stop()
    qtbot.waitUntil(lambda: not d.session, timeout=180000)
    assert d.process is proc and commits
    assert "portrait" in " ".join(m["text"] for m in commits).lower()
    assert list(range(len(commits))) == [m["segment"] for m in commits]
    d.unload()
    assert proc.processId() == 0


def test_frozen_ownership(monkeypatch):
    from importlib import import_module

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "benchmarks"))
    tools = import_module("compare_models")
    audio = np.arange(20, dtype="<f4").tobytes()
    pieces = tools.frozen(audio, [[2, 11, None, 9], [7, 20, 9, None]])
    assert pieces[0].audio == audio[8:44]
    assert pieces[1].audio == audio[28:]
    assert pieces[0].right == pieces[1].left == 9
    assert pieces[0].audio[-16:] == pieces[1].audio[:16]


def test_worker_registration_and_offline(monkeypatch):
    import io
    import json
    from types import SimpleNamespace

    from stt.recognition import worker
    from stt.settings import SPEECH

    class Mock:
        runtime_version = "test"

        async def load(self, path):
            pass

        async def unload(self):
            pass

        def capabilities(self):
            return {"en", "final"}

    opts = dict(SPEECH, model="turbo-q5_0", threads=2)
    packets = io.BytesIO(json.dumps([".", opts]).encode() + b"\n")
    used = []
    monkeypatch.setattr(worker.sys, "stdin", SimpleNamespace(buffer=packets))
    monkeypatch.setattr(worker, "detector", lambda *args: None)

    def make(key, threads):
        assert (key, threads) == ("turbo-q5_0", 2)
        return Mock()

    monkeypatch.setattr(worker, "create", make)
    monkeypatch.setattr(worker, "send", lambda kind, **fields: used.append((kind, fields)))
    monkeypatch.setattr("socket.create_connection", lambda *args: pytest.fail("Network access"))
    asyncio.run(worker.serve())
    assert used[0][0] == "ready"
    assert used[0][1]["version"] == "test"
    assert used[0][1]["capabilities"] == ["en", "final"]


def test_switch_dialog(window, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QComboBox, QPushButton

    from stt.gui.preferences import Settings

    monkeypatch.setattr("stt.gui.dictation.available_model", lambda k: Phase.READY)
    monkeypatch.setattr(models, "status", lambda *args: "")
    d = window.speech

    def ready():
        d.message(dict(kind="ready", model="parakeet-v3", version="test", seconds=0.25))

    monkeypatch.setattr(d, "launch", lambda: QTimer.singleShot(25, ready))
    dlg = Settings(window)
    combo = next(
        w for w in dlg.findChildren(QComboBox) if w.accessibleName() == "Recognition model"
    )
    combo.setCurrentIndex(combo.findData("parakeet-v3"))
    select = next(b for b in dlg.findChildren(QPushButton) if b.text() == "Select and load")
    select.click()
    assert d.loaded and dlg.model_changed and window.prefs.get("model") == "parakeet-v3"
    dlg.reject()
    d.unload()


def test_invalid_worker_audio():
    p = create()
    p.engine = object()

    async def run():
        for data in (b"", b"xxx", bytearray(4)):
            with pytest.raises(RecognitionError):
                await anext(p.submit(data, 0))

    asyncio.run(run())


def test_long_cancel_and_reuse(monkeypatch):
    import weakref
    from collections import deque

    p = create("turbo-q8_0")

    class Context:
        pass

    refs = deque(maxlen=3)
    monkeypatch.setattr(p, "_load", lambda path: Context())
    monkeypatch.setattr(
        p, "_decode", lambda ctx, data, start, session, seq: Result("", 0, 1, True, session, seq)
    )

    async def run():
        for i in range(25):
            await p.load(Path("."))
            refs.append(weakref.ref(p.engine))
            for j in range(40):
                out = [r async for r in p.submit(bytes(4), 0, str(i), j)]
                assert len(out) == 1 and out[0].segment == j
            await p.unload()
            assert all(r() is None for r in refs)

    asyncio.run(run())


@pytest.mark.parametrize("scheme", ["Light", "Dark"])
def test_layout_small_window(window, qtbot, scheme):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox, QTabWidget

    from stt.gui.preferences import Settings

    hints = QApplication.styleHints()
    original = hints.colorScheme()
    hints.setColorScheme(getattr(Qt.ColorScheme, scheme))
    try:
        dlg = Settings(window)
        dlg.resize(660, 480)
        tabs = dlg.findChild(QTabWidget)
        tabs.setCurrentIndex(
            next(i for i in range(tabs.count()) if tabs.tabText(i) == "Speech Recognition")
        )
        dlg.show()
        qtbot.wait(30)
        chooser = next(
            w for w in dlg.findChildren(QComboBox) if w.accessibleName() == "Recognition model"
        )
        for i in range(chooser.count()):
            chooser.setCurrentIndex(i)
            assert chooser.isVisible()
        assert dlg.minimumSizeHint().width() <= 660
        dlg.reject()
    finally:
        hints.setColorScheme(original)


def test_real_paired_replay(window, qtbot, monkeypatch):
    from stt.gui.lab import Lab
    from stt.lab.storage import FORMAT, checksum

    if not os.getenv("STT_TEST_ALL_MODELS"):
        pytest.skip("Requires installed model directory")
    base = Path(os.environ["STT_TEST_ALL_MODELS"])
    monkeypatch.setattr(models, "location", lambda: base / "models/current")
    with wave.open(os.environ["STT_TEST_WAV"]) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2")
    audio = (x.astype("<f4") / 32768).tobytes()
    window.edit.setPlainText("Unchanged")
    window.prefs.set("threads", 4)
    lab = Lab(window)
    record = dict(
        schema=1,
        capture_intervals=[],
        guide=[],
        cuts=[],
        changes=[],
        interruptions=[],
        input_format="public fixture",
        dataset="Reading Tests",
        reference="old portrait",
        microphone="simulated",
        profile="Clean Dictation",
        passage="Smoke",
        sha256=checksum(audio),
        format=FORMAT,
        frames=len(audio) // 4,
        environment=dict(model="original"),
        configuration=dict(silence=550, books=[]),
        texts=dict(B="", C="", D=""),
        scores={},
        metrics=dict(input_clipped=False),
        timings_ms={},
    )
    key = lab.store.save("paired", record, audio, retain=True)
    lab.pages()
    lab.saved.selectRow(0)
    seen = []
    monkeypatch.setattr("stt.gui.model_comparison.choose_models", lambda *args: [0, 1])
    monkeypatch.setattr(
        "stt.gui.model_comparison.display", lambda owner, records: seen.extend(records)
    )
    try:
        lab.compare_models()
        qtbot.waitUntil(lambda: not lab.busy, timeout=90000)
        assert [r["configuration"]["model"] for r in seen] == [models.DEFAULT, "parakeet-v3"]
        assert all(r["sha256"] == checksum(audio) and r["segments"] for r in seen)
        assert all("portrait" in r["texts"]["A"].lower() for r in seen)
        assert all(measurements(r, "B")[-1] > 0 for r in seen)
        assert lab.store.load(key) == (record, audio)
        assert window.prefs.get("model") == models.DEFAULT
        assert window.edit.toPlainText() == "Unchanged"
        assert lab.d.process is None
    finally:
        lab.shutdown()
        lab.deleteLater()
