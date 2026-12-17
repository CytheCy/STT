import pytest
from conftest import Device

from stt.audio.controller import State
from stt.audio.devices import preference


def test_id_fallback(recorder):
    catalog = recorder.devices
    key = preference(catalog.options[0])
    a, b = Device(b"x"), Device(b"y")
    catalog.set(a)
    assert catalog.get(key) == a
    catalog.set(a, b)
    assert catalog.get(key) is None
    assert catalog.get(preference(b)) == b


def test_hotplug(window):
    w = window
    w.edit.insertPlainText("draft")
    rec = w.rec
    w.controls.mic.setCurrentIndex(1)
    rec.start(w.prefs.get("mic"))
    rec.segment.push(bytes(48000 * 4))
    source = rec.endpoint
    rec.devices.set()
    assert source.stopped and rec.state == State.PAUSED and rec.take.stats.frames == 16000
    assert not w.controls.pause.isEnabled()
    assert w.docs.content() == "draft"
    rec.devices.set(Device(b"new"))
    assert rec.state == State.PAUSED
    w.controls.toggle_pause()
    assert rec.state == State.RECORDING
    rec.segment.push(bytes(48000 * 4))
    rec.stop()
    assert rec.take.stats.frames == 32000
    assert w.controls.time.text() == "00:00:02"


def test_default_change(recorder):
    recorder.start("")
    recorder.devices.set(Device(b"new", "External"), Device(b"1"))
    assert recorder.state == State.PAUSED


def test_no_mic(window):
    window.devices.set()
    assert not window.controls.record.isEnabled()
    window.edit.insertPlainText("works")
    assert window.docs.content() == "works"


def test_playback_and_protection(recorder):
    r = recorder
    r.start("")
    r.segment.push(bytes(4 * 4800))
    r.play("")
    assert r.state == State.RECORDING
    r.stop()
    r.start("")
    assert r.state == State.STOPPED
    r.play("")
    assert r.state == State.PLAYING
    r.start("")
    assert r.state == State.PLAYING
    r.tick()
    assert r.state == State.STOPPED
    r.play("")
    r.stop()
    assert not r.timer.isActive()
    f = r.take.file
    r.discard()
    assert r.state == State.IDLE and f.closed


def test_failed_start(recorder, qtbot):
    recorder.devices.set()
    with qtbot.waitSignal(recorder.problem):
        recorder.start("")
    assert recorder.state == State.IDLE
    recorder.devices.set(Device(b"2"))
    recorder.start("")
    assert recorder.state == State.RECORDING


def test_disk_full(recorder, qtbot, monkeypatch):
    r = recorder
    r.start("")
    r.segment.push(bytes(48000 * 4))
    r.pause()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(r.take, "append", fail)
    r.start("")
    with qtbot.waitSignal(r.problem, timeout=2000):
        r.segment.push(bytes(48000 * 4))
    assert r.state == State.PAUSED and r.take.stats.frames == 16000
    assert "disk full" in r.take.error


def test_shutdown_while_recording(window, monkeypatch):
    window.rec.start("")
    thread = window.rec.segment.thread
    window.rec.segment.push(bytes(48000 * 4))
    monkeypatch.setattr(window.controls, "confirm", lambda: True)
    assert window.close()
    assert not thread.is_alive()
    assert not window.rec.timer.isActive()


def test_guided_calibration(window, qtbot):
    import numpy as np

    from stt.gui.testing import MicrophoneTest

    dialog = MicrophoneTest(window, window.rec, "", "", window.prefs)
    dialog.show()
    dialog.begin(False)
    assert window.rec.state == State.IDLE
    dialog.rec.segment.push(bytes(4800 * 4))
    dialog.stop_sample()
    assert "quiet" in dialog.message.text()
    dialog.play.click()
    assert dialog.rec.state == State.PLAYING
    dialog.stop_sample()
    for seconds, amp in [(5, 32), (10, 3200), (10, 2800)]:
        dialog.begin(True)
        rng = np.random.default_rng(30)
        block = rng.normal(0, amp, 48000).astype("i2").repeat(2).tobytes()
        for i in range(seconds):
            for j in range(0, len(block), 64000):
                assert dialog.rec.segment.push(block[j : j + 64000])
        # An extra short block releases the streaming filter's latency.
        dialog.rec.segment.push(block[:32000])
        qtbot.waitUntil(lambda: dialog.rec.state == State.STOPPED, timeout=2000)
    report = window.prefs.local.value("calibration/" + dialog.uid)
    assert "Approx. SNR" in report
    assert "Clipping no" in report
    dialog.reject()
    assert dialog.rec.take is None


def test_release_error(recorder, monkeypatch, qtbot):
    recorder.start("")
    worker = recorder.segment.thread

    def fail():
        raise RuntimeError("device removed")

    monkeypatch.setattr(recorder.endpoint, "stop", fail)
    with qtbot.waitSignal(recorder.problem):
        recorder.pause()
    assert not worker.is_alive()


def test_failed_wav_keeps_recording(recorder, monkeypatch, tmp_path):
    path = tmp_path / "out.wav"
    path.write_bytes(b"keep")
    recorder.start("")
    recorder.segment.push(bytes(48000 * 4))
    recorder.stop()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(OSError):
        recorder.take.export(path)
    assert path.read_bytes() == b"keep" and recorder.unsaved


def test_cancel_close_can_resume(window, monkeypatch):
    window.rec.start("")
    window.rec.segment.push(bytes(48000 * 4))
    monkeypatch.setattr(window.controls, "confirm", lambda: False)
    assert not window.close()
    assert window.rec.state == State.PAUSED
    window.controls.toggle_pause()
    assert window.rec.state == State.RECORDING


def test_ambiguous_disconnect(window):
    a, b = Device(b"a"), Device(b"b")
    window.devices.set(a, b)
    window.controls.mic.setCurrentIndex(1)
    key = window.prefs.get("mic")
    window.devices.set(b)
    assert not window.devices.get(key)
    assert not window.controls.record.isEnabled()
