from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stt.audio.controller import State
from stt.settings import RANGES, SPEECH

from .cleanup_settings import CleanupSettings
from .speech_settings import add_models
from .testing import MicrophoneTest
from .widgets import Picker


class Settings(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("Settings — STT")
        self.resize(660, 480)
        self.resetters = []
        self.prefs = p = win.prefs
        self.rec = win.rec
        self.fields = {}
        layout = QVBoxLayout(self)
        if win.speech.session:
            stop = QPushButton("Stop dictation")
            stop.setAutoDefault(False)
            stop.clicked.connect(win.speech.stop)
            win.speech.finished.connect(stop.hide)
            layout.addWidget(stop)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        def tab(title, index=-1):
            page = QWidget()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            tabs.insertTab(index, scroll, title)
            form = QFormLayout(page)
            form.setContentsMargins(18, 18, 18, 18)
            form.setVerticalSpacing(15)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            return form

        def check(name, title):
            widget = QCheckBox(title)
            widget.setChecked(p.get(name))
            form.addRow(widget)
            self.fields[name] = widget.isChecked
            if name in SPEECH or name == "listen":
                self.resetters.append(lambda: widget.setChecked(SPEECH.get(name, False)))

        def choice(name, title, options):
            widget = QComboBox()
            widget.addItems(options)
            widget.setCurrentText(p.get(name))
            form.addRow(title, widget)
            self.fields[name] = widget.currentText
            if name in SPEECH:
                self.resetters.append(lambda: widget.setCurrentText(SPEECH[name]))

        def number(name, title, start, end, unit):
            widget = QSpinBox()
            widget.setRange(start, end)
            widget.setValue(p.get(name))
            widget.setSuffix(unit)
            form.addRow(title, widget)
            self.fields[name] = widget.value
            if name in SPEECH:
                self.resetters.append(lambda: widget.setValue(SPEECH[name]))

        def note(text):
            label = QLabel(text)
            label.setWordWrap(True)
            form.addRow(label)

        form = tab("General")
        choice("startup", "Open window", ["Remember last state", "Normal", "Maximized"])
        check("remember", "Remember window size and position")
        check("restore", "Reopen the last saved document on startup")
        check("confirm", "Ask before discarding unsaved text")

        def open_vocabulary():
            self.accept()
            if self.result() == QDialog.Accepted:
                win.apply()
                win.vocabulary.manage()

        vocab = QPushButton("Apply settings and manage vocabulary…")
        vocab.setAutoDefault(False)
        vocab.clicked.connect(open_vocabulary)
        form.addRow(vocab)
        form = tab("Audio")
        self.mic = Picker(win.devices, p.get("mic"))
        self.output = Picker(win.devices, p.get("output"), True)
        for widget, name, title in [
            (self.mic, "mic", "Microphone"),
            (self.output, "output", "Playback"),
        ]:
            form.addRow(title, widget)
            self.fields[name] = widget.currentData
        self.mic.setEnabled(self.rec.state != State.RECORDING)
        test = QPushButton("Test microphone and calibrate…")
        test.clicked.connect(self.test)
        test.setEnabled(self.rec.state not in (State.RECORDING, State.PLAYING))
        form.addRow(test)
        if not test.isEnabled():
            note("Pause recording or stop playback to test a microphone.")
        note(
            "System Default follows the desktop selection. If the active input changes or disconnects, "
            "recording pauses until you resume. Adjust input volume in System Settings."
        )
        note("Device audio is converted to 16 kHz mono, 32-bit float.")

        form = tab("Recording")
        bits = QComboBox()
        for n in (16, 32):
            bits.addItem(f"{n}-bit PCM", n)
        bits.setCurrentIndex(int(p.get("bits") == 32))
        self.fields["bits"] = bits.currentData
        form.addRow("WAV export", bits)
        check("shortcuts", "Enable F9 to record or stop and F10 to pause or resume")
        check("confirm_recording", "Ask before using Discard recording")
        note(
            "Pauses are omitted from audio. Unsaved recordings are temporary. "
            "STT always asks before replacing or closing an unsaved recording."
        )
        form = tab("Speech Recognition")
        add_models(form, self, win)
        check("listen", "Start dictation when STT opens")
        check("keep", "Keep the model loaded while idle")
        note(
            "Automatic start enables your selected microphone on this computer. Only Install uses the internet."
        )
        form = tab("Dictation")
        choice("mode", "Default mode", ["Dictation", "Record Audio"])
        number("silence", "End-of-phrase silence", *RANGES["silence"], " ms")
        number("sensitivity", "Speech sensitivity", *RANGES["sensitivity"], "%")
        number("preroll", "Keep before speech", *RANGES["preroll"], " ms")
        number("maximum", "Maximum phrase", *RANGES["maximum"], " s")
        note(
            "Increase silence for longer pauses. Higher sensitivity detects quieter speech but can include more noise. Changes apply next session."
        )
        reset = QPushButton("Restore speech and dictation defaults")
        reset.clicked.connect(self.defaults)
        form.addRow(reset)
        self.cleanup = CleanupSettings(self, tab("Text Cleanup"), tab("Spoken Commands"))
        form = tab("Advanced")
        number("threads", "CPU inference threads", *RANGES["threads"], "")
        number("minimum", "Minimum speech", *RANGES["minimum"], " ms")
        number("padding", "Post-speech padding", *RANGES["padding"], " ms")
        number("overlap", "Forced-split overlap", *RANGES["overlap"], " ms")
        note(
            "Extra context protects words at phrase boundaries. Padding is limited by the available silence."
        )
        form = tab("Appearance", 1)
        font = QFontComboBox()
        font.setCurrentFont(QFont(p.get("font")) if p.get("font") else win.font())
        form.addRow("Editor font", font)
        self.fields["font"] = lambda: font.currentFont().family()
        number("size", "Text size", 8, 72, " pt")
        number("margin", "Document margins", 4, 100, " px")
        check("wrap", "Wrap long lines")
        note("STT follows the system color palette and icon theme.")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

    def defaults(self):
        for reset in self.resetters:
            reset()

    def test(self):
        dialog = MicrophoneTest(
            self, self.rec, self.mic.currentData(), self.output.currentData(), self.prefs
        )
        dialog.exec()
        self.mic.refresh(dialog.mic.currentData())
        dialog.deleteLater()

    def accept(self):
        if not self.cleanup.save():
            return
        self.prefs.set("profile", self.cleanup.name.currentText())
        self.prefs.set("custom", self.cleanup.custom.dump())
        if self.cleanup.reset_disabled:
            self.prefs.set("disabled_rules", "")
        for name, read in self.fields.items():
            self.prefs.set(name, read())
        self.prefs.sync()
        super().accept()
