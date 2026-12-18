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
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    from .jobs import run as file_job

    parent.model_changed = False
    d = win.speech
    choose = QComboBox()
    choose.setAccessibleName("Recognition model")
    for key, spec in models.CATALOG.items():
        choose.addItem(spec.label, key)
    choose.setCurrentIndex(max(0, choose.findData(parent.prefs.get("model"))))
    form.addRow("Model", choose)
    info = QLabel()
    info.setWordWrap(True)
    info.setTextFormat(Qt.TextFormat.PlainText)
    info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    form.addRow(info)

    def update():
        key = choose.currentData()
        spec = models.CATALOG[key]
        path = models.path_for(key)
        issue = models.status(path, key)
        runtime = models.runtime_issue(key)
        active = parent.prefs.get("model") == key
        status = issue or "Installed"
        if active:
            status += " · Selected"
            if d.loaded:
                status += " · Loaded"
        size = sum(n for n, _ in models.files(key).values())
        transfer = (
            f"Download {(spec.size + models.FILES[models.VAD][0]) / 2**20:.1f} MiB"
            if spec.url
            else "Local quantization · import only"
        )
        info.setText(
            "\n".join(
                filter(
                    None,
                    [
                        status,
                        f"{spec.provider} {spec.runtime} · CPU + Silero · {spec.license}",
                        spec.language,
                        (
                            "Experimental · context in Lab · no word timestamps · faster than real time in four-thread screen"
                            if spec.contextual
                            else "No context · "
                            + (
                                "segment times · slower than real time in screen"
                                if spec.provider == "whisper.cpp"
                                else "conditional word onsets · faster than real time in screen"
                            )
                        ),
                        d.measurements.get(key),
                        f"{transfer} · {size / 2**20:.1f} MiB installed size",
                        str(path),
                        runtime,
                    ],
                )
            )
        )
        idle = not d.session and not d.switching
        for b in actions:
            b.setEnabled(idle)
        download.setEnabled(idle and bool(spec.url))
        select.setEnabled(idle and not issue and not runtime)
        remove.setEnabled(idle and path.is_symlink() and not active)
        reveal.setEnabled(path.is_dir())
        read.setEnabled(idle and win.rec.state not in (State.RECORDING, State.PLAYING))
        unload.setEnabled(idle and d.loaded)
        validate.setEnabled(idle and path.is_dir())
        import_file.setEnabled(idle and bool(spec.filename))

    def manage(kind):
        key = choose.currentData()
        path = models.path_for(key)
        try:
            source = None
            if kind == "folder":
                source = QFileDialog.getExistingDirectory(
                    parent, "Model folder including silero_vad.onnx"
                )
            elif kind == "file":
                source = QFileDialog.getOpenFileName(
                    parent,
                    "Model file beside silero_vad.onnx",
                    "",
                    f"Release ({models.CATALOG[key].filename})",
                )[0]
            if source == "":
                return
            if kind == "validate":
                model_job(parent, lambda progress: models.validate(path, progress, key))
            elif kind == "remove":
                if (
                    key == parent.prefs.get("model")
                    or QMessageBox.question(
                        parent,
                        "Remove model",
                        f"Delete {models.CATALOG[key].label} from this computer?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    != QMessageBox.Yes
                ):
                    return
                file_job(parent, "Removing model", models.remove, key)
                return
            else:
                model_job(parent, lambda progress: models.install(source, progress, key))
                if key == parent.prefs.get("model"):
                    d.unload()
                parent.model_changed = True
            QMessageBox.information(
                parent, "Speech models", "All model files match the verified release."
            )
        except CancelledError:
            return
        except Exception as e:
            QMessageBox.warning(parent, "Model operation failed", str(e))
        finally:
            update()

    def switch():
        key = choose.currentData()
        box = QProgressDialog("Loading " + models.CATALOG[key].label, "Cancel", 0, 0, parent)
        box.setWindowTitle("Switch recognition model")
        box.setAutoClose(False)
        d.switched.connect(box.done)
        try:
            if not d.switch(key):
                QMessageBox.warning(
                    parent, "Model unavailable", "Finish dictation and validate the model first."
                )
                return
            parent.model_changed = True
            box.exec()
            if d.switching:
                d.unload()
            elif not d.loaded:
                choose.setCurrentIndex(max(0, choose.findData(parent.prefs.get("model"))))
                QMessageBox.warning(
                    parent,
                    "Initialization failed",
                    "Previous selection retained. Use Select and load to restore it.",
                )
        finally:
            d.switched.disconnect(box.done)
            box.deleteLater()
            update()

    def release():
        d.unload()
        update()

    def test():
        release()
        dialog = Reading(parent)
        dialog.exec()
        dialog.deleteLater()

    actions = []

    def action(title, callback):
        b = QPushButton(title)
        b.setAutoDefault(False)
        b.clicked.connect(callback)
        actions.append(b)
        return b

    download = action("Install or retry…", lambda: manage("download"))
    validate = action("Validate files", lambda: manage("validate"))
    select = action("Select and load", switch)
    unload = action("Unload active model", release)
    remove = action("Remove…", lambda: manage("remove"))
    reveal = action(
        "Open model folder",
        lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(models.path_for(choose.currentData()).resolve()))
        ),
    )
    read = action("Test active model…", test)
    form.addRow(download, validate)
    form.addRow(
        action("Import folder…", lambda: manage("folder")),
        (import_file := action("Import file…", lambda: manage("file"))),
    )
    form.addRow(select, unload)
    form.addRow(reveal, remove)
    form.addRow(read)
    choose.currentIndexChanged.connect(update)
    try:
        update()
    except OSError:
        info.setText("Model directory inaccessible. Check permissions.")
