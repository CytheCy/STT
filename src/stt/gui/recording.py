from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QFontDatabase, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from stt.audio.controller import State
from stt.audio.pcm import RATE
from stt.recognition.models import CATALOG

from .dictation import Dictation, Phase, available_model
from .jobs import run
from .widgets import Picker, Scope, button, icon


def duration(take):
    s = take.stats.frames // RATE if take else 0
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}"


class Controls(QWidget):
    status = Signal(str, str)

    def __init__(self, recorder, prefs, window):
        super().__init__(window)
        self.rec, self.prefs = recorder, prefs
        self.speech = Dictation(recorder, window.edit, prefs, self)
        self.speech.notice.connect(window.notice)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Microphone mode")
        self.mode.addItems(["Dictation", "Record Audio"])
        self.mode.setCurrentText(
            prefs.get("mode") if self.speech.phase == Phase.READY else "Record Audio"
        )
        self.mic = Picker(recorder.devices, prefs.get("mic"))
        self.mic.currentIndexChanged.connect(self.select)
        self.record = button(
            "Record",
            "audio-input-microphone",
            "DialogYesButton",
            "Start recording",
            self.toggle,
            True,
        )
        self.pause = button(
            "", "media-playback-pause", "MediaPause", "Pause recording", self.toggle_pause
        )
        self.stop = button("", "media-playback-stop", "MediaStop", "Stop", self.stop_active)
        self.play = button(
            "",
            "media-playback-start",
            "MediaPlay",
            "Play recording",
            lambda: recorder.play(prefs.get("output")),
        )
        self.export = button(
            "", "document-save-as", "DialogSaveButton", "Save recording as WAV", self.save
        )
        self.delete = button("", "edit-delete", "TrashIcon", "Discard recording", self.discard)
        self.time = QLabel()
        self.time.setAccessibleName("Recorded duration")
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(13)
        self.time.setFont(font)
        self.scope = Scope()
        row = QHBoxLayout()
        for w in [
            self.record,
            self.pause,
            self.stop,
            self.time,
            self.scope,
            self.play,
            self.export,
            self.delete,
        ]:
            if w in (self.time, self.scope):
                row.addSpacing(6)
            row.addWidget(w, int(w is self.scope))
        sub = QHBoxLayout()
        label = QLabel("&Microphone")
        label.setBuddy(self.mic)
        sub.addWidget(label)
        sub.addWidget(self.mic, 1)
        sub.addSpacing(12)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        sub.addWidget(self.mode)
        sub.addWidget(self.hint)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)
        layout.addLayout(row)
        layout.addLayout(sub)
        self.keys = [
            QShortcut("F9", window, activated=self.toggle),
            QShortcut("F10", window, activated=self.toggle_pause),
        ]
        self.mode.currentTextChanged.connect(self.refresh)
        self.speech.changed.connect(self.refresh)
        recorder.changed.connect(self.refresh)
        recorder.progress.connect(self.update_level)
        recorder.devices.changed.connect(self.refresh)
        recorder.problem.connect(window.notice)
        self.apply()

    @property
    def dictating(self):
        return self.mode.currentIndex() == 0

    def apply(self):
        if not self.speech.session:
            self.speech.phase = available_model(self.prefs.get("model"))
            if self.rec.state == State.IDLE:
                self.mode.setCurrentText(
                    self.prefs.get("mode") if self.speech.phase == Phase.READY else "Record Audio"
                )
            if not self.prefs.get("keep") or self.speech.opts != self.prefs.speech():
                self.speech.unload()
        self.mic.refresh(self.prefs.get("mic"))
        for key in self.keys:
            key.setEnabled(self.prefs.get("shortcuts"))
        self.refresh()

    def select(self):
        self.prefs.set("mic", self.mic.currentData())
        self.refresh()

    def refresh(self):
        s = self.rec.state
        paused = s == State.PAUSED
        live = s == State.RECORDING
        playing = s == State.PLAYING
        ready = s == State.STOPPED
        device = self.rec.devices.get(self.mic.currentData())
        self.record.setEnabled(bool(device) and not (live or playing or paused))
        self.record.setText("Recording" if live else "Record")
        if self.record.property("live") != live:
            self.record.setProperty("live", live)
            self.record.style().unpolish(self.record)
            self.record.style().polish(self.record)
        self.mic.setEnabled(not live)
        if live:
            self.record.setAccessibleName("Recording")
        else:
            self.record.setAccessibleName("Start recording")
        self.pause.setEnabled(live or (paused and bool(device)))
        self.pause.setIcon(
            icon("media-playback-start", "MediaPlay")
            if paused
            else icon("media-playback-pause", "MediaPause")
        )
        action = "Resume recording" if paused else "Pause recording"
        self.pause.setToolTip(action + (" (F10)" if self.keys[1].isEnabled() else ""))
        self.pause.setAccessibleName(action)
        self.record.setToolTip("Start recording" + (" (F9)" if self.keys[0].isEnabled() else ""))
        self.stop.setEnabled(live or playing or paused)
        for control in [self.play, self.export, self.delete]:
            control.setEnabled(ready)
        if not live:
            self.scope.reset()
        self.time.setText(duration(self.rec.take))
        name = device.description() if device else "No microphone"
        state = s.value if s != State.IDLE or device else "Input unavailable"
        if ready and self.rec.take.saved:
            state = "WAV saved"
        d = self.speech
        self.mode.setEnabled(not d.session and not (live or paused or playing))
        for w in (self.play, self.export, self.delete):
            w.setVisible(not self.dictating)
        if self.dictating:
            active = bool(d.session)
            finishing = d.phase == Phase.FINISHING
            spec = CATALOG.get(self.prefs.get("model"))
            state = d.status
            self.mode.setToolTip(spec.label if spec else "Model unavailable")
            title = "Stop dictation" if active else "Dictate"
            if d.phase == Phase.RETRY:
                title = "Retry speech"
            self.record.setText(title)
            self.record.setAccessibleName(title)
            self.record.setToolTip(title + " (F9)" if self.keys[0].isEnabled() else title)
            self.record.setEnabled(not finishing and (active or bool(device)))
            self.stop.setEnabled(active and not finishing and d.phase != Phase.RETRY)
            self.pause.setEnabled(
                active
                and d.phase != Phase.RETRY
                and not finishing
                and (live or (paused and bool(device) and d.pending < 64 and d.queue.seconds < 240))
            )
            action = "Resume dictation" if paused else "Pause dictation"
            self.pause.setAccessibleName(action)
            self.pause.setToolTip(action)
        if d.session:
            hint = "Esc cancels pending speech"
        elif d.phase in (Phase.MISSING, Phase.UNAVAILABLE):
            hint = "Set up speech in Settings"
        else:
            hint = spec.label if self.dictating and spec else ""
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self.status.emit(state, name)

    def update_level(self):
        self.time.setText(duration(self.rec.take))
        self.scope.sample(self.rec.take)

    def stop_active(self):
        if self.speech.session:
            self.speech.stop()
        else:
            self.rec.stop()

    def toggle(self):
        if self.dictating:
            if self.speech.session:
                self.speech.stop()
            elif self.record.isEnabled() and self.confirm():
                self.speech.start(self.mic.currentData())
            return
        if self.rec.state in (State.RECORDING, State.PAUSED, State.PLAYING):
            self.rec.stop()
        elif self.record.isEnabled():
            self.start()

    def toggle_pause(self):
        if self.dictating and not self.speech.session:
            return
        if self.rec.state == State.PAUSED and self.pause.isEnabled():
            self.rec.start(self.mic.currentData())
        else:
            self.rec.pause()

    def start(self):
        if self.confirm():
            self.rec.start(self.mic.currentData(), replace=True)

    def confirm(self):
        if not self.rec.unsaved:
            return True
        b = QMessageBox.StandardButton
        result = QMessageBox.question(
            self,
            "Unsaved recording",
            "Save the current recording as WAV?",
            b.Save | b.Discard | b.Cancel,
            b.Save,
        )
        return result == b.Discard or (result == b.Save and self.save())

    def discard(self):
        if (
            not self.prefs.get("confirm_recording")
            or QMessageBox.question(
                self,
                "Discard recording",
                "Discard this recording?",
                defaultButton=QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.rec.discard()

    def save(self):
        dialog = QFileDialog(
            self, "Save recording", self.prefs.get("wav_directory"), "WAV audio (*.wav)"
        )
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix("wav")
        if not dialog.exec():
            return False
        path = Path(dialog.selectedFiles()[0])
        try:
            run(self, "Writing WAV…", self.rec.take.export, path, self.prefs.get("bits"))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not export WAV", str(exc))
            return False
        self.prefs.set("wav_directory", str(path.parent))
        self.refresh()
        return True
