from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import Event

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
)

from stt.audio.controller import Recorder, State
from stt.cleanup.models import PROFILES
from stt.recognition import models
from stt.recognition.scoring import score

from .dictation import Dictation, Phase
from .widgets import Picker

PASSAGES = [
    "The morning train crossed the river just after sunrise. We counted twenty boats from the window. How many will we see tomorrow?",
    "“Don't look back,” said Mara. “We're almost there.” Elias pulled his coat tight. The old house at the edge of Raven Hill was dark again.",
]


class Reading(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Private dictation test")
        self.resize(520, 440)
        self.rec = Recorder(parent.rec.devices, parent.rec.driver)
        self.mic = Picker(self.rec.devices, parent.mic.currentData())
        self.choice = QComboBox()
        self.choice.addItems(["General prose", "Fiction"])
        self.profile = QComboBox()
        self.profile.setAccessibleName("Test profile")
        self.profile.addItems(PROFILES)
        self.profile.setCurrentText(parent.prefs.get("profile"))
        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setPlaceholderText("Raw speech and applied rules")
        self.raw.setAccessibleName("Raw recognition")
        self.reference = QLabel()
        self.reference.setWordWrap(True)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setAccessibleName("Recognized text")
        self.d = Dictation(self.rec, self.text, parent.prefs, self)
        self.action = QPushButton("Start reading")
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        layout = QVBoxLayout(self)
        for w in (
            self.mic,
            self.choice,
            self.profile,
            self.reference,
            self.raw,
            self.text,
            self.action,
            self.feedback,
        ):
            layout.addWidget(w)
        self.choice.currentIndexChanged.connect(self.reset)
        self.action.clicked.connect(self.toggle)
        self.d.committed.connect(self.timing)
        self.d.changed.connect(self.refresh)
        self.d.finished.connect(self.results)
        self.rec.problem.connect(self.feedback.setText)
        self.d.notice.connect(self.feedback.setText)
        self.rec.progress.connect(self.limit)
        self.finished.connect(self.cleanup)
        self.reset()

    def cleanup(self):
        self.d.cancel()
        self.d.unload()
        self.rec.discard()

    def limit(self):
        if self.rec.take.stats.frames >= 16000 * 90:
            self.d.stop()

    def timing(self, msg):
        self.elapsed += msg["seconds"]
        self.original.append(msg["text"])
        self.raw.appendPlainText(
            msg.get("raw", msg["text"])
            + "  ["
            + ", ".join(c.rule for c in msg["cleanup"].applied)
            + "]"
        )

    def reset(self):
        self.reference.setText(PASSAGES[self.choice.currentIndex()])
        self.text.clear()
        self.original = []
        self.raw.clear()
        self.elapsed = 0
        self.feedback.setText("Read for up to 90 seconds. Nothing is saved.")

    def refresh(self):
        active = bool(self.d.session)
        self.mic.setEnabled(not active)
        self.choice.setEnabled(not active)
        self.profile.setEnabled(not active)
        self.action.setText("Stop and compare" if active else "Start reading")
        if active:
            self.feedback.setText(self.d.status)
            if self.d.phase == Phase.RETRY:
                self.action.setText("Retry speech (close to discard)")

    def toggle(self):
        if self.d.session:
            self.d.stop()
        else:
            self.reset()
            self.d.profile_override = self.profile.currentText()
            self.d.start(self.mic.currentData())

    def results(self):
        s = score(self.reference.text(), self.text.toPlainText())
        raw = score(self.reference.text(), " ".join(self.original))
        wrong = ", ".join(a + " → " + b for a, b in s["substitutions"])
        self.feedback.setText(
            f"Raw WER {raw['wer']:.1%} · Punctuation matches {raw['punctuation_correct']}/{raw['punctuation_sites']} → {s['punctuation_correct']}/{s['punctuation_sites']} cleaned\n"
            f"Word error rate {s['wer']:.1%} · Recognition {self.elapsed:.2f} s\n"
            f"Incorrect — {wrong or 'none'}\nMissing — {', '.join(s['deletions']) or 'none'}\n"
            f"Additional — {', '.join(s['insertions']) or 'none'}"
        )


def model_job(parent, operation):
    cancel = Event()
    latest = ("", 0)

    def progress(name, percent):
        nonlocal latest
        if cancel.is_set():
            raise CancelledError
        latest = (name, percent)

    box = QProgressDialog("Preparing…", "Cancel", 0, 101, parent)
    box.setWindowTitle("Speech models")
    box.setMinimumWidth(460)
    box.setAutoClose(False)
    box.setAutoReset(False)
    box.canceled.connect(cancel.set)
    timer = QTimer(box, interval=60)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(operation, progress)

        def poll():
            if future.done():
                box.accept()
            else:
                box.setLabelText(latest[0])
                box.setValue(latest[1])

        timer.timeout.connect(poll)
        timer.start()
        box.exec()
        timer.stop()
        box.deleteLater()
        if not future.done():
            cancel.set()
            wait = QProgressDialog("Cancelling…", "", 0, 0, parent)
            wait.setCancelButton(None)
            timer = QTimer(wait, interval=100)
            timer.timeout.connect(lambda: wait.accept() if future.done() else None)
            timer.start()
            wait.exec()
            timer.stop()
            wait.deleteLater()
        future.result()


def add_models(form, parent, win):
    parent.model_changed = False
    info = QLabel()
    info.setWordWrap(True)
    info.setTextFormat(Qt.TextFormat.PlainText)
    info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    form.addRow(info)

    def update():
        path = models.location()
        issue = models.status(path)
        size = sum((path / f).stat().st_size for f in models.FILES if (path / f).is_file())
        status = issue or "Installed"
        loaded = " · Loaded" if win.speech.loaded else ""
        info.setText(
            f"English · Parakeet TDT 0.6B V2 INT8 + Silero VAD\n{status} · {size / 2**20:.1f} MiB{loaded}\n{path}"
        )

    def run(kind):
        try:
            source = None
            if kind == "folder":
                source = QFileDialog.getExistingDirectory(
                    parent, "Folder with Parakeet and silero_vad.onnx"
                )
            if kind == "archive":
                source = QFileDialog.getOpenFileName(
                    parent,
                    "Parakeet archive beside silero_vad.onnx",
                    "",
                    "Sherpa archive (*.tar.bz2)",
                )[0]
            if source == "":
                return
            if kind == "validate":
                model_job(parent, lambda progress: models.validate(models.location(), progress))
            else:
                model_job(parent, lambda progress: models.install(source, progress))
                win.speech.unload()
                parent.model_changed = True
            update()
            QMessageBox.information(
                parent, "Speech models", "All five model files match the verified release."
            )
        except CancelledError:
            return
        except Exception as e:
            QMessageBox.warning(parent, "Model operation failed", str(e))

    def unload():
        win.speech.unload()
        update()

    def test():
        unload()
        dialog = Reading(parent)
        dialog.exec()
        dialog.deleteLater()

    def action(title, callback):
        b = QPushButton(title)
        b.setAutoDefault(False)
        b.setEnabled(not win.speech.session)
        b.clicked.connect(callback)
        return b

    form.addRow(
        action("Install from Sherpa-ONNX…", lambda: run("install")),
        action("Validate files", lambda: run("validate")),
    )
    form.addRow(
        action("Import folder…", lambda: run("folder")),
        action("Import archive…", lambda: run("archive")),
    )
    read = action("Test dictation…", test)
    if win.rec.state in (State.RECORDING, State.PLAYING):
        read.setEnabled(False)
    form.addRow(action("Unload model", unload), read)
    try:
        update()
    except OSError:
        info.setText("Model directory inaccessible. Check permissions.")
