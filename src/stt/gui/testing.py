from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from stt.audio.analysis import calibration
from stt.audio.controller import Recorder, State
from stt.audio.devices import identity
from stt.audio.pcm import RATE

from .widgets import Picker, Scope, button

STEPS = (
    ("Stay quiet for five seconds to measure the room.", 5, "Measure background"),
    ("Speak normally for ten seconds, as if dictating a letter.", 10, "Measure speech"),
    (
        "Read aloud at a natural pace. “The morning train crossed the river just as the sun "
        "rose. Along the bank, a small boat rocked gently in the waves.”",
        10,
        "Read passage",
    ),
)


class MicrophoneTest(QDialog):
    def __init__(self, parent, source, key, output, prefs):
        super().__init__(parent)
        self.setWindowTitle("Test microphone — STT")
        self.resize(520, 380)
        self.rec = Recorder(source.devices, source.driver)
        self.prefs, self.output = prefs, output
        self.mic = Picker(source.devices, key)
        self.scope = Scope()
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.record = button(
            "Record sample",
            "audio-input-microphone",
            "DialogYesButton",
            "Record up to 15 seconds",
            lambda: self.begin(False),
            True,
        )
        self.play = button(
            "Play",
            "media-playback-start",
            "MediaPlay",
            "Play sample",
            lambda: self.rec.play(output),
        )
        self.stop = button("Stop", "media-playback-stop", "MediaStop", "Stop", self.stop_sample)
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        self.next = QPushButton()
        self.next.setAutoDefault(False)
        self.next.clicked.connect(lambda: self.begin(True))
        box = QGroupBox("Guided calibration")
        guide = QVBoxLayout(box)
        guide.addWidget(self.guide)
        guide.addWidget(self.next)
        row = QHBoxLayout()
        for widget in (self.record, self.play, self.stop):
            row.addWidget(widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.mic)
        layout.addWidget(self.scope)
        layout.addLayout(row)
        layout.addWidget(self.message)
        layout.addWidget(box)
        layout.addWidget(buttons)
        self.rec.progress.connect(self.progress)
        self.rec.changed.connect(self.refresh)
        self.rec.problem.connect(self.problem)
        self.mic.currentIndexChanged.connect(self.reset)
        source.devices.changed.connect(self.check_device)
        self.finished.connect(self.cleanup)
        self.uid = None
        self.reset()

    def cleanup(self):
        self.rec.discard()

    def check_device(self):
        if self.device_id() != self.uid:
            self.reset()
        else:
            self.refresh()

    def device_id(self):
        return identity(self.rec.devices.get(self.mic.currentData()))

    def reset(self):
        self.uid = self.device_id()
        self.results = []
        self.rec.discard()
        self.instructions()
        previous = self.prefs.local.value("calibration/" + self.uid, "") if self.uid else ""
        self.message.setText(
            previous
            or (
                "Record a sample or start calibration."
                if self.uid
                else "Select an available microphone."
            )
        )

    def instructions(self):
        hint, _, text = STEPS[len(self.results)]
        self.guide.setText(f"Step {len(self.results) + 1} of 3 · {hint}")
        self.next.setText(text)

    def begin(self, guided):
        self.guided = guided
        self.limit = STEPS[len(self.results)][1] if guided else 15
        self.rec.start(self.mic.currentData(), replace=True)
        if self.rec.state == State.RECORDING:
            self.message.setText("Recording…")

    def problem(self, message):
        if self.rec.state == State.PAUSED:
            self.rec.stop()
        self.message.setText(message)

    def refresh(self):
        busy = self.rec.state in (State.RECORDING, State.PLAYING)
        self.mic.setEnabled(not busy)
        self.record.setEnabled(not busy and bool(self.uid))
        self.next.setEnabled(self.record.isEnabled())
        self.play.setEnabled(self.rec.state == State.STOPPED)
        self.stop.setEnabled(busy)
        self.scope.reset()

    def progress(self):
        self.scope.sample(self.rec.take)
        seconds = self.rec.take.stats.frames / RATE
        self.message.setText(f"Recording · {max(0, self.limit - seconds):.1f} seconds left")
        if seconds >= self.limit:
            self.stop_sample()

    def stop_sample(self):
        recording = self.rec.state == State.RECORDING
        self.rec.stop()
        if not recording or not self.rec.take or self.rec.take.error:
            return
        stats = self.rec.take.stats
        if not self.guided:
            self.message.setText(f"Average {stats.rms:.1f} dBFS. {stats.advice()}")
            return
        if stats.frames < (self.limit - 0.2) * RATE:
            self.message.setText("Step stopped early. Repeat when ready.")
            return
        self.results.append(stats)
        self.message.setText(
            f"Measured {stats.rms:.1f} dBFS. {stats.advice() if len(self.results) > 1 else ''}"
        )
        if len(self.results) == 3:
            report, valid = calibration(*self.results)
            if valid:
                self.prefs.local.setValue("calibration/" + self.uid, report)
            self.message.setText(report)
            self.results.clear()
        self.instructions()
