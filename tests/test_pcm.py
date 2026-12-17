import tracemalloc
import wave
from threading import Event

import numpy as np
import pytest
import soxr

from stt.audio.analysis import Stats, calibration, db
from stt.audio.pcm import RATE, Converter, Format, playback_blocks
from stt.audio.session import Segment, Take


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 44100, 48000, 96000])
def test_stream_continuity(rate):
    time = np.arange(rate * 3 + 23) / rate
    x = (np.sin(2 * np.pi * time * 414) * np.linspace(0.01, 0.8, len(time))).astype("f")
    converter = Converter(Format(rate, 1, "Float"))
    rng = np.random.default_rng(43)
    parts = []
    raw = x.tobytes()
    while raw:
        n = rng.integers(1, 1307)
        parts.append(converter.feed(raw[:n]))
        raw = raw[n:]
    parts.append(converter.feed(b"", True))
    result = np.concatenate(parts)
    reference = soxr.resample(x, rate, RATE)
    assert len(result) == round(len(x) * RATE / rate)
    np.testing.assert_allclose(result, reference, atol=1e-5)
    assert not converter.tail


def test_anti_alias():
    x = np.sin(2 * np.pi * 12000 * np.arange(48000) / 48000).astype("f")
    y = Converter(Format(48000, 1, "Float")).feed(x.tobytes(), True)
    assert np.abs(y[300:-300]).max() < 0.0001


@pytest.mark.parametrize(
    "kind,dtype,scale",
    [("UInt8", "u1", 128), ("Int16", "i2", 32768), ("Int32", "i4", 2**31), ("Float", "f4", 1)],
)
def test_formats(kind, dtype, scale):
    fmt = Format(RATE, 2, kind)
    raw = np.array([0, scale // 2, -scale, 0, scale - 1 if scale > 1 else 1, 0], "d")
    if kind == "UInt8":
        raw += 128
    if kind == "Float":
        raw[1] = 0.5
    c = Converter(fmt)
    samples = c.feed(raw.astype(dtype).tobytes(), True)
    assert samples.dtype == np.float32 and c.clipped
    np.testing.assert_allclose(samples, [0.25, -0.5, 0.5], atol=0.004)
    y = np.frombuffer(fmt.encode(np.array([-1.0, 0.0, 1.0])), dtype).astype("d")
    if kind == "UInt8":
        y -= 128
    np.testing.assert_allclose(y / scale, [-1, -1, 0, 0, 1, 1], atol=0.008)


def test_incomplete():
    c = Converter(Format(RATE, 2, "Int16"))
    assert not len(c.feed(b"\x00\x40\x00"))
    assert c.feed(b"\x40")[0] == 0.5
    take = Take()
    s = Segment(take, c.fmt)
    s.push(b"x")
    s.finish()
    assert "frame" in take.error
    take.close()


def test_clipping_and_silence():
    c = Converter(Format(RATE, 1, "Int16"))
    c.feed(np.array([32767], "i2").tobytes())
    assert c.clipped
    assert db(0) == -120 and db(0.5) == pytest.approx(-6.02, abs=0.01)
    st = Stats()
    st.add(np.zeros(320), 0, False)
    assert st.rms == -120
    assert "quiet" in st.advice()


def stats(seconds, amp):
    x = np.random.default_rng(44).normal(0, amp, RATE * seconds)
    s = Stats()
    s.add(x, np.max(abs(x)), False)
    return s


def test_calibration():
    n = stats(5, 0.001)
    s = stats(10, 0.1)
    report, valid = calibration(n, s, s)
    assert valid and "40.0 dB" in report
    assert not calibration(n, n, n)[1]
    assert not calibration(stats(5, 0), s, s)[1]
    assert not calibration(n, stats(1, 0.1), s)[1]
    s.clipped = True
    assert not calibration(n, s, s)[1]


@pytest.mark.parametrize("bits", [16, 32])
def test_export(tmp_path, bits):
    take = Take()
    x = np.tile(np.array([-1.0, -0.25, 0, 0.25, 1.0], "f"), 3200)
    take.append(x, 1, True)
    path = tmp_path / "sample.wav"
    take.export(path, bits)
    with wave.open(str(path)) as wav:
        assert (wav.getframerate(), wav.getsampwidth(), wav.getnchannels(), wav.getnframes()) == (
            16000,
            bits // 8,
            1,
            16000,
        )
        raw = wav.readframes(RATE)
    y = np.frombuffer(raw, f"<i{bits // 8}") / 2 ** (bits - 1)
    np.testing.assert_allclose(x, y, atol=1 / 32768)
    assert len(b"".join(playback_blocks(take.file, Format(44100, 2, "Int16")))) == 44100 * 4
    take.close()


def test_overrun(monkeypatch):
    take = Take()
    entered, go = Event(), Event()

    def block(*args):
        entered.set()
        go.wait(2)

    monkeypatch.setattr(take, "append", block)
    worker = Segment(take, Format(RATE, 1, "Int16"), 1)
    try:
        assert worker.push(bytes(512)) and entered.wait(1)
        assert worker.push(bytes(512))
        assert not worker.push(bytes(512))
        assert "dropped" in take.error
    finally:
        go.set()
        worker.finish()
        take.close()


def test_extended_session():
    take = Take()
    block = np.zeros(RATE, "f")
    tracemalloc.start()
    try:
        for _ in range(600):
            take.append(block, 0, False)
        assert tracemalloc.get_traced_memory()[1] < 2_000_000
        assert len(take.history) == 160 and take.file.tell() == 600 * RATE * 4
    finally:
        tracemalloc.stop()
        take.close()
