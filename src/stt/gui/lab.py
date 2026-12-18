"""An opt-in, document-isolated owner of the production capture and recognition path."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path
from time import perf_counter

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stt.audio.controller import Recorder, State
from stt.audio.devices import identity
from stt.audio.session import Take
from stt.cleanup.models import PROFILES
from stt.integration.local import data_dir
from stt.lab.passages import GUIDE, NAMES, PASSAGES
from stt.lab.report import Trace, build_report, read_audio, targets
from stt.lab.storage import LIMIT, Sessions, export
from stt.recognition import models
from stt.settings import RANGES

from .dictation import Phase
from .jobs import run
from .lab_context import ContextControls
from .lab_pipeline import Comparison, LabSpeech, command_report, commands, index
from .lab_results import Results, button, label, number, plain, populate, rate, row, table
from .phrases import selected
from .widgets import Picker, Scope

MIC, READ, NATURAL, VOCAB, PUNCT, COMMAND, LONG = SECTIONS = (
    "Microphone Test",
    "Reading Tests",
    "Natural Dictation",
    "Vocabulary Tests",
    "Punctuation Tests",
    "Spoken Commands",
    "Extended Dictation",
)


def check_installation():
    path = models.location()
    models.validate(path)


def combo(name, options):
    box = QComboBox()
    box.setAccessibleName(name)
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(14)
    box.addItems(options)
    return box


def spin(name, a, b, value):
    s = QSpinBox()
    s.setAccessibleName(name)
    s.setRange(a, b)
    s.setValue(value)
    return s


def restore_take(audio):
    take = Take()
    try:
        x = np.frombuffer(audio, "<f4").astype("f", copy=False)
        take.append(x, float(abs(x).max()), False)
        return take
    except Exception:
        take.close()
        raise


class Settings:
    def __init__(self, prefs):
        self.get = prefs.get
        self.options = prefs.speech()

    def speech(self):
        return dict(self.options, keep=True)


class Lab(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("Recognition Lab — STT")
        self.resize(850, 650)
        self.settings = Settings(win.prefs)
        self.local = win.prefs.local
        self.rec = Recorder(win.devices, win.rec.driver)
        self.rec.spool = True
        self.d = LabSpeech(self.rec, self.settings, self)
        self.batch = None
        self.scorer = ThreadPoolExecutor(max_workers=1)
        self.scoring = None
        self.busy = self.cancelled = False
        self.audio = self.record = self.comparison = None
        self.offset = 0
        self.configured = False
        self.step = 0
        self.custom = ""
        self.store = run(self, "Opening private sessions", Sessions, data_dir())
        repo = win.vocabulary.repo
        self.catalog = run(self, "Reading dictionaries", repo.catalog) if repo else ({}, {}, {})
        self.idx = None
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs)
        self.setup_test(win)
        self.setup_config(win)
        self.results = Results()
        self.tabs.addTab(self.results, "Benchmark &Results")
        self.tabs.setTabEnabled(2, False)
        self.setup_saved()
        self.status = label(
            "Ready. Start Test opens the selected microphone."
            if self.model.count()
            else self.status_hint
        )
        v.addWidget(self.status)
        self.start = button("&Start Test", self.begin)
        self.start.setToolTip(
            "Start a new microphone recording with the current Test tab selections"
        )
        self.pause = button("&Pause", self.toggle)
        self.finish = button("&Finish", self.d.stop)
        self.cancel = button("Cancel test", self.cancel_test)
        self.play = button("Playback", self.playback)
        self.save_button = button("Save Test…", self.save)
        v.addLayout(
            row(self.start, self.pause, self.finish, self.cancel, self.play, self.save_button)
        )
        self.rec.progress.connect(self.progress)
        self.rec.problem.connect(self.problem)
        self.rec.changed.connect(self.refresh)
        self.d.notice.connect(self.status.setText)
        self.d.committed.connect(self.committed)
        self.d.finished.connect(self.finished_test)
        self.d.direct_ready.connect(self.direct_done)
        self.d.changed.connect(self.refresh)
        self.finished.connect(self.shutdown)
        self.sections()
        self.refresh()
        self.pages()

    def setup_test(self, win):
        w = QWidget()
        v = QVBoxLayout(w)
        self.section = combo("Test section", SECTIONS)
        self.section.setCurrentText(READ)
        self.mic = Picker(win.devices, win.controls.mic.currentData())
        v.addLayout(row(self.section, self.mic))
        self.passage = combo("Test passage", [])
        self.reading_size = spin("Reading size", 10, 48, 18)
        self.reading_size.setSuffix(" pt")
        self.import_btn = button("Import…", self.import_file)
        self.pick = button("Terms…", self.pick_terms)
        v.addLayout(row(self.passage, self.import_btn, self.pick, self.reading_size))
        self.hint = label()
        v.addWidget(self.hint)
        self.reference = plain("Reading passage")
        v.addWidget(self.reference)
        self.scope = Scope()
        v.addWidget(self.scope)
        self.tabs.addTab(w, "&Test")
        self.section.currentIndexChanged.connect(self.sections)
        self.mic.currentIndexChanged.connect(
            lambda: self.prompt() if self.section.currentText() == MIC else None
        )
        self.passage.currentIndexChanged.connect(self.prompt)
        self.reading_size.valueChanged.connect(self.font_size)
        self.font_size()

    def setup_config(self, win):
        config = QWidget()
        layout = QVBoxLayout(config)
        self.model = combo("Installed provider", [])
        try:
            run(self, "Validating Parakeet and Silero", check_installation)
            self.model.addItem(models.CATALOG[models.DEFAULT].label, models.DEFAULT)
        except Exception:
            self.status_hint = "Install or validate models in Speech Recognition."
        for key, spec in models.CATALOG.items():
            if (
                key != models.DEFAULT
                and not models.status(models.path_for(key), key)
                and not models.runtime_issue(key)
            ):
                self.model.addItem(spec.label, key)
        if self.model.count():
            self.model.setCurrentIndex(max(0, self.model.findData(self.settings.options["model"])))
        else:
            layout.addWidget(label(self.status_hint))
        self.profile = combo("Dictation profile", PROFILES)
        self.profile.setCurrentText(win.prefs.get("profile"))
        layout.addLayout(row(label("Model"), self.model, label("Profile"), self.profile))
        self.profile.currentIndexChanged.connect(
            lambda: self.sections() if self.section.currentText() == COMMAND else None
        )
        grid = QGridLayout()
        self.options = {}
        for i, (key, title) in enumerate(
            zip(
                (
                    "silence",
                    "sensitivity",
                    "preroll",
                    "minimum",
                    "padding",
                    "maximum",
                    "overlap",
                    "threads",
                ),
                (
                    "End silence (ms)",
                    "Sensitivity (%)",
                    "Pre-roll (ms)",
                    "Minimum (ms)",
                    "Padding (ms)",
                    "Maximum (s)",
                    "Overlap (ms)",
                    "CPU threads",
                ),
                strict=True,
            )
        ):
            s = self.options[key] = spin(title, *RANGES[key], win.prefs.get(key))
            grid.addWidget(label(title), i // 2, (i % 2) * 2)
            grid.addWidget(s, i // 2, (i % 2) * 2 + 1)
        layout.addLayout(grid)
        layout.addWidget(
            label(
                "Lab dictionaries · the chosen profile’s vocabulary exclusions still apply. These choices leave production preferences unchanged."
            )
        )
        self.books = {}
        for key, b in self.catalog[0].items():
            cb = self.books[key] = QCheckBox(b.name.replace("&", "&&"))
            cb.setChecked(key in win.vocabulary.active())
            layout.addWidget(cb)
        self.context = ContextControls(self, layout)
        self.names = QLineEdit()
        self.names.setPlaceholderText("Additional proper names, separated by commas")
        self.names.setAccessibleName("Additional proper names")
        layout.addWidget(self.names)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(config)
        self.tabs.addTab(scroll, "&Configuration")

    def setup_saved(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(
            label(
                "Local plaintext sessions can contain private speech. Select rows to compare or export. Open a row for details. Reevaluate uses current Lab settings and the original recording."
            )
        )
        v.addWidget(button("Compare models on one saved recording…", self.compare_models))
        self.saved = table(
            [
                "Title",
                "Audio",
                "Test",
                "WER",
                "CER",
                "Words",
                "Mic",
                "SNR dB",
                "Profile",
                "Silence ms",
                "Dictionaries",
                "Passage",
                "Seconds",
                "Inference ms",
                "Model",
            ]
        )
        v.addWidget(self.saved)
        self.saved.doubleClicked.connect(lambda: self.open_session())
        v.addLayout(
            row(
                button("Open", self.open_session),
                button("Reevaluate", lambda: self.open_session(True)),
                button("Compare", self.compare),
                button("Rename", self.rename),
                button("Delete", self.delete),
            )
        )
        v.addLayout(
            row(
                button("Previous 100", lambda: self.pages(-100)),
                button("Next 100", lambda: self.pages(100)),
                button("Export selected…", self.export),
            )
        )
        self.tabs.addTab(w, "Sa&ved Test Sessions")

    def font_size(self):
        font = self.reference.font()
        font.setPointSize(self.reading_size.value())
        self.reference.setFont(font)

    def sections(self):
        mode = self.section.currentText()
        self.step = 0
        self.passage.blockSignals(True)
        self.passage.clear()
        self.prompts = OrderedDict(PASSAGES)
        if mode == COMMAND:
            self.prompts = commands(selected(self.settings, self.profile.currentText()).prefix)
        elif mode == NATURAL:
            self.prompts = {"Free speaking": ""}
        elif mode == MIC:
            self.prompts = {"Guided check": ""}
        else:
            if mode == LONG:
                self.prompts = {
                    "Continuous reading": "\n\n".join(PASSAGES.values()),
                    **self.prompts,
                }
            self.prompts["Custom text"] = self.custom
        self.passage.addItems(list(self.prompts))
        if mode == VOCAB:
            self.passage.setCurrentIndex(23)
        if mode == PUNCT:
            self.passage.setCurrentIndex(17)
        self.passage.blockSignals(False)
        self.import_btn.setVisible(mode not in (COMMAND, NATURAL, MIC))
        self.pick.setVisible(mode == VOCAB)
        self.prompt()

    def prompt(self):
        mode = self.section.currentText()
        name = self.passage.currentText()
        text = self.prompts.get(name, "")
        hint = "Read aloud. Results appear after Finish. Use Configuration to adjust this run."
        if mode == MIC:
            duration, task, text = GUIDE[self.step]
            hint = f"Step {self.step + 1} of {len(GUIDE)} · {task} · {duration} seconds"
        elif mode == COMMAND:
            hint = "Read this phrase alone. Editing uses a private sample. Transport and clipboard actions are simulated."
        elif mode == NATURAL:
            hint = "Speak freely. Use Review after Finish to classify edits and approve your text."
        elif name == "Custom text":
            hint = "Enter your reference below or import plain text or Markdown."
        if mode == MIC and self.step == 0:
            key = identity(self.rec.devices.get(self.mic.currentData()))
            if previous := self.local.value("lab-calibration/" + key, ""):
                hint += "\n" + previous
        self.hint.setText(hint)
        self.reference.setReadOnly(name != "Custom text" or self.busy)
        self.reference.setPlaceholderText(
            "No script required." if mode == NATURAL else "Type or paste your passage here."
        )
        self.reference.setPlainText(text)

    def import_file(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Import private reference", "", "Text and Markdown (*.txt *.md *.markdown)"
        )
        if name:
            try:

                def read():
                    with Path(name).open(encoding="utf-8-sig") as f:
                        return f.read(60001)

                self.use_custom(run(self, "Reading reference", read))
            except (OSError, ValueError):
                self.status.setText("Choose readable UTF-8 text up to 60,000 characters.")

    def use_custom(self, text):
        if len(text) > 60000:
            raise ValueError
        self.prompts["Custom text"] = self.custom = text
        self.passage.setCurrentText("Custom text")
        self.prompt()

    def pick_terms(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Private evaluation list")
        v = QVBoxLayout(dlg)
        search = QLineEdit()
        search.setPlaceholderText("Filter selected dictionaries")
        v.addWidget(search)
        items = QListWidget()
        items.setSelectionMode(QListWidget.MultiSelection)
        v.addWidget(items)
        active = self.active()
        terms = run(
            self,
            "Collecting private terms",
            lambda: sorted({t.preferred for t in self.catalog[1].values() if t.book in active}),
        )
        picked = set()

        def fill():
            picked.update(
                items.item(i).text() for i in range(items.count()) if items.item(i).isSelected()
            )
            picked.difference_update(
                items.item(i).text() for i in range(items.count()) if not items.item(i).isSelected()
            )
            items.clear()
            for term in terms:
                if search.text().casefold() in term.casefold():
                    item = QListWidgetItem(term, items)
                    item.setSelected(term in picked)
                    if items.count() >= 500:
                        break

        search.textChanged.connect(fill)
        fill()
        v.addWidget(
            label(
                "First 500 matches. Select terms across searches. This creates a private passage only."
            )
        )
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        v.addWidget(buttons)
        if dlg.exec():
            fill()
            if picked:
                self.use_custom(". ".join(sorted(picked)[:250]) + ".")
        dlg.deleteLater()

    def active(self):
        return {k for k, b in self.books.items() if b.isChecked()}

    def refresh(self):
        recording = self.rec.state == State.RECORDING
        playing = self.rec.state == State.PLAYING
        paused = self.rec.state == State.PAUSED
        idle = not self.busy and not playing
        self.start.setEnabled(idle and bool(self.model.count()))
        self.pause.setEnabled(
            self.busy
            and (recording or paused)
            and self.d.phase not in (Phase.FINISHING, Phase.RETRY)
        )
        self.pause.setText("Resume" if paused else "Pause")
        self.finish.setEnabled(bool(self.d.session) and self.d.phase != Phase.FINISHING)
        self.finish.setText("Retry worker" if self.d.phase == Phase.RETRY else "Finish")
        self.cancel.setEnabled(self.busy)
        self.play.setEnabled(playing or idle and bool(self.audio))
        self.play.setText("Stop playback" if playing else "Playback")
        self.save_button.setEnabled(idle and bool(self.record))
        for widget in (self.passage, self.section, self.mic, self.pick, self.import_btn):
            widget.setEnabled(idle)
        for i in (1, 3):
            self.tabs.setTabEnabled(i, idle)
        if paused and self.busy:
            self.status.setText(self.d.status)
        if self.d.phase == Phase.FINISHING:
            self.status.setText("Finishing recognition…")
        if idle and self.status.text() == "Playing private audio…":
            self.status.setText("Playback finished.")
        if playing:
            self.status.setText("Playing private audio…")

    def begin(self, source=None):
        if self.busy or self.rec.state == State.PLAYING or not self.model.count():
            return
        mode = source["dataset"] if source else self.section.currentText()
        passage = source["passage"] if source else self.passage.currentText()
        ref = source["reference"] if source else self.reference.toPlainText()
        if mode == MIC and not source:
            self.step = 0
            self.prompt()
            ref = ""
        if mode not in (NATURAL, MIC) and (
            not ref.strip() or len(ref) > 60000 or len(ref.split()) > 4000
        ):
            self.status.setText(
                "Choose a reference with 1–4,000 words and up to 60,000 characters."
            )
            return
        if passage == "Custom text" and not source:
            self.custom = self.prompts[passage] = ref
        if not source and not identity(self.rec.devices.get(self.mic.currentData())):
            self.status.setText("Choose an available microphone.")
            return
        if self.idx is None:
            self.idx = run(
                self,
                "Indexing private vocabulary",
                index,
                self.catalog,
                self.settings.get("approximate"),
            )
        self.selected = self.active()
        self.settings.options.update({key: s.value() for key, s in self.options.items()})
        self.settings.options["model"] = self.model.currentData()
        spec = models.CATALOG[self.model.currentData()]
        self.study_terms = ()
        self.settings.options.pop("vocabulary", None)
        if self.context.enabled.isChecked() and (
            spec.contextual or (self.batch and self.batch["paired"])
        ):
            context = self.context.snapshot()
            if not context or not context.entries or self.settings.options["maximum"] > 15:
                self.status.setText(
                    "Check the vocabulary preview and use a maximum segment of 15 seconds or less."
                )
                return
            self.study_terms = context.entries
            if spec.contextual and (not self.batch or self.batch["prompt"]):
                self.settings.options["vocabulary"] = context.entries
        self.d.profile_override = self.profile.currentText()
        self.d.edit.clear()
        self.command = passage if mode == COMMAND else ""
        self.scope.reset()
        self.trace = Trace()
        self.rec.trace = self.trace
        self.busy = True
        self.cancelled = False
        self.replaying = bool(source)
        self.mic_id = identity(self.rec.devices.get(self.mic.currentData()))
        self.guide = source["guide"][:] if source else []
        self.cuts = source["cuts"][:] if source else []
        self.interruptions = source["interruptions"][:] if source else []
        self.configured = False
        self.tabs.setCurrentIndex(0)
        self.tabs.setTabEnabled(2, False)
        self.reference.setReadOnly(True)
        self.refresh()
        self.started = perf_counter()
        if source:
            self.d.replay(self.audio, self.cuts)
        else:
            self.d.start(self.mic.currentData())
        if not self.d.session:
            self.busy = False
            self.refresh()
            return
        self.post_books = self.selected if self.context.post.isChecked() else set()
        self.comparison = Comparison(self.d, self.idx, self.post_books, self.command)
        self.record = None
        self.results.record = None
        if not source:
            self.audio = None
        self.current = dict(
            capture_intervals=source["capture_intervals"] if source else self.trace.intervals,
            dataset=mode,
            passage=passage,
            reference=ref,
            profile=self.d.session_profile,
            configuration=dict(
                self.d.opts,
                post_vocabulary=self.context.post.isChecked(),
                context_limit=self.context.limit.value(),
                context_strategy=self.context.strategy.currentText(),
                context_seconds=self.context.elapsed if self.study_terms else 0,
                books=sorted(self.catalog[0][i].name for i in self.selected),
                policy=self.d.policy.dump(),
                approximate=self.settings.get("approximate"),
                vocab_profiles=self.settings.get("vocab_profiles"),
            ),
            microphone=source["microphone"] if source else self.mic.currentText(),
            guide=self.guide,
            cuts=self.cuts,
            interruptions=self.interruptions,
            transport="accelerated replay" if source else "live",
            input_format=source["input_format"] if source else str(self.rec.endpoint.format),
        )
        self.clipped = source["metrics"]["input_clipped"] if source else False
        self.configured = True
        self.status.setText(
            "Reevaluating saved audio…" if source else "● Listening · Finish to stop"
        )
        self.refresh()

    def committed(self, msg):
        self.trace.commit(msg)
        self.comparison.append(msg)

    def problem(self, message):
        if self.busy:
            self.interruptions.append(message)
        self.status.setText(message)

    def toggle(self):
        if self.rec.state == State.RECORDING:
            self.rec.pause()
        elif self.rec.state == State.PAUSED:
            if identity(self.rec.devices.get(self.mic.currentData())) != self.mic_id:
                self.status.setText("Reconnect the same microphone or finish this test.")
                return
            if self.rec.take.stats.frames:
                if not self.cuts or self.cuts[-1] != self.rec.take.stats.frames:
                    self.cuts.append(self.rec.take.stats.frames)
            self.rec.start(self.mic.currentData())
            if self.rec.state == State.RECORDING:
                self.status.setText("● Listening")

    def progress(self):
        take = self.rec.take
        self.scope.sample(take)
        frames = take.stats.frames
        self.status.setText(f"● Listening · {frames / 16000:.1f} s · {self.d.status}")
        if frames * 4 >= LIMIT - 64000:
            self.d.stop()
        elif self.section.currentText() == MIC:
            seconds = (frames - (self.guide[-1] if self.guide else 0)) / 16000
            left = GUIDE[self.step][0] - seconds
            self.status.setText(f"● Listening · {max(0, left):.1f} s left")
            if left <= 0:
                self.rec.pause()
                self.guide.append(take.stats.frames)
                if len(self.guide) == len(GUIDE):
                    self.d.stop()
                else:
                    self.step += 1
                    self.prompt()
                    self.status.setText("Paused · Resume when ready for the next step.")

    def finished_test(self):
        if self.cancelled or not self.configured:
            return
        if self.d.phase == Phase.ERROR or not self.rec.take:
            self.cancel_test()
            self.status.setText("No complete sample. Check the device and worker, then retry.")
            return
        self.current["recognition_seconds"] = perf_counter() - self.started
        self.status.setText("Preparing the same audio for direct recognition…")
        QTimer.singleShot(0, self, self.start_direct)

    def start_direct(self):
        if self.cancelled:
            return
        try:
            if not self.replaying:
                self.audio = run(self, "Checking recorded frames", read_audio, self.rec.take)
                self.clipped = self.rec.take.stats.clipped
            self.position = 0
            self.direct_parts = []
            self.direct_done("", 0)
        except (OSError, ValueError):
            self.cancel_test()
            self.status.setText("Incomplete audio. Check storage and retry.")

    def direct_done(self, text, elapsed):
        if self.cancelled:
            return
        if elapsed > 0:
            self.direct_parts.append(text)
            self.trace("direct", elapsed)
        if elapsed >= 0 and self.position < len(self.audio) and self.d.loaded:
            length = (60 if not self.batch and len(self.audio) <= 60 * 64000 else 30) * 64000
            if self.study_terms:
                length = 15 * 64000
            elif models.CATALOG[self.model.currentData()].contextual:
                length = 30 * 64000
            block = self.audio[self.position : self.position + length]
            self.position += len(block)
            self.status.setText(f"Direct recognition · block {len(self.direct_parts) + 1}")
            self.d.direct(block)
            return
        c = self.comparison
        r = self.current
        texts = c.snapshot()
        if elapsed >= 0 and self.position == len(self.audio):
            texts["A"] = " ".join(self.direct_parts)
        if self.study_terms:
            r["study_terms"] = self.study_terms
            if self.context.post.isChecked() and not self.command and not r["guide"]:
                from functools import partial

                match = partial(
                    self.idx[1].match, texts["B"], books=self.post_books, profile=r["profile"]
                )
                texts["V"] = run(self, "Comparing literal vocabulary", match).text
        r["direct_blocks"] = len(self.direct_parts)
        if self.d.runtime_version:
            r["configuration"]["runtime_version"] = self.d.runtime_version
        if self.command:
            r["command"] = command_report(
                self.command, r["reference"], texts["B"], c.parsed, self.d.phrases
            )
        names = [s.strip() for s in self.names.text().split(",") if s.strip()]
        r.update(
            texts=texts,
            segments=c.messages,
            changes=c.changes,
            names=list(NAMES) + names,
            terms=run(
                self,
                "Finding reference terms",
                targets,
                r["reference"],
                self.catalog[1],
                self.selected,
            ),
        )
        args = (r, self.audio, self.trace.report(), self.clipped)
        if self.batch:
            # The scoring worker receives only detached Python values. A cancelled
            # batch must never advance a replacement run when alignment completes.
            self.status.setText("Scoring · " + self.model.currentText())
            self.scoring = self.scorer.submit(build_report, *args)
            self.poll_score(self.scoring)
            return
        try:
            self.record = run(self, "Aligning and scoring", build_report, *args)
        except ValueError:
            self.cancel_test()
            self.status.setText("Alignment limit reached. Use a shorter reference.")
            return
        self.scored()

    def poll_score(self, future):
        if future is not self.scoring:
            return
        if not future.done():
            QTimer.singleShot(50, self, lambda: self.poll_score(future))
            return
        self.scoring = None
        try:
            self.record = future.result()
        except Exception:
            self.cancel_test()
            self.status.setText(
                "Comparison failed. Check the saved reference and alignment length."
            )
            return
        self.scored()

    def scored(self):
        r = self.record
        texts = r["texts"]
        self.busy = False
        if self.batch:
            self.batch["records"].append(self.record)
            self.d.unload()
            if self.batch["remaining"]:
                self.next_model()
                return
            batch = self.batch
            self.batch = None
            self.model.setCurrentIndex(batch["original"])
            from .model_comparison import display

            display(self, batch["records"])
        self.show_record()
        self.status.setText(
            r["metrics"]["advice"]
            or (
                "Direct pass unavailable."
                if "A" not in texts
                else "Complete · Review results or save a private session."
            )
        )
        self.refresh()

    def show_record(self):
        self.results.display(self.record)
        self.tabs.setTabEnabled(2, True)
        self.tabs.setCurrentIndex(2)
        self.start.setText("Retry · mic")
        self.reference.setReadOnly(self.passage.currentText() != "Custom text")

    def playback(self):
        if self.rec.state == State.PLAYING:
            self.rec.stop()
            self.status.setText("Playback stopped.")
        else:
            self.rec.play(self.settings.get("output"))

    def compare_models(self):
        from .model_comparison import choose_models

        if self.busy or self.rec.state == State.PLAYING:
            return
        item = self.one()
        if not item:
            return
        if (self.model.count() < 2 and not self.context.enabled.isChecked()) or not item[3]:
            self.status.setText(
                "Select a session saved with audio and install at least two models."
            )
            return
        indices = choose_models(self, self.model)
        if not indices:
            return
        plan = []
        for i in indices:
            plan.append((i, False))
            if (
                self.context.enabled.isChecked()
                and models.CATALOG[self.model.itemData(i)].contextual
            ):
                plan.append((i, True))
        if any(prompt for _, prompt in plan):
            c = self.context.snapshot()
            if not c or not c.entries or self.options["maximum"].value() > 15:
                self.status.setText(
                    "Check the vocabulary preview and use a maximum segment of 15 seconds or less."
                )
                return
        loaded = self.job(self.store.load, item[0])
        if not loaded or not loaded[1]:
            return
        record, audio = loaded
        take = self.job(restore_take, audio)
        if not take:
            return
        self.rec.discard()
        self.rec.take = take
        self.rec.transition(State.STOPPED)
        self.audio = audio
        self.d.unload()
        self.batch = dict(
            original=self.model.currentIndex(),
            remaining=plan,
            source=record,
            records=[],
            paired=any(p for _, p in plan),
        )
        self.next_model()

    def next_model(self):
        index, self.batch["prompt"] = self.batch["remaining"].pop(0)
        self.model.setCurrentIndex(index)
        self.begin(self.batch["source"])
        if not self.busy:
            self.cancel_test()
            self.status.setText("Cannot compare this session. Check the reference and model.")
        else:
            suffix = " · with context" if self.batch["prompt"] else ""
            self.status.setText("Replaying · " + self.model.currentText() + suffix)

    def cancel_test(self):
        if self.scoring is not None:
            self.scoring.cancel()
            self.scoring = None
        if self.batch:
            self.model.setCurrentIndex(self.batch["original"])
            self.batch = None
        self.cancelled = True
        self.d.direct_id = None
        self.d.cancel()
        self.d.unload()
        self.rec.discard()
        self.audio = self.record = self.comparison = None
        self.busy = False
        self.scope.reset()
        self.status.setText("Cancelled. Temporary audio discarded.")
        self.reference.setReadOnly(self.passage.currentText() != "Custom text")
        self.refresh()

    def shutdown(self):
        self.cancel_test()
        self.scorer.shutdown(wait=False, cancel_futures=True)
        self.d.edit.deleteLater()

    def job(self, func, *args):
        try:
            return run(self, "Private session storage", func, *args)
        except Exception:
            self.status.setText(
                "Cannot complete operation. Check the session, permissions and free space."
            )
            return None

    def save(self):
        r = self.record
        if not r:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Save private test")
        v = QVBoxLayout(dlg)
        v.addWidget(
            label(
                "Transcripts, corrections and settings can contain private content. Saved locally as plaintext, outside portable profiles."
            )
        )
        title = QLineEdit(datetime.now().strftime("%Y-%m-%d %H.%M · ") + r["passage"])
        title.setAccessibleName("Session title")
        v.addWidget(title)
        keep = QCheckBox("Include original 16 kHz microphone audio for replay")
        keep.setEnabled(bool(self.audio))
        v.addWidget(keep)
        calibration = QCheckBox("Remember measured levels for this microphone on this computer")
        can_calibrate = (
            len(r["guide"]) == len(GUIDE)
            and "snr_db" in r["metrics"]
            and self.configured
            and self.current is r
            and not self.replaying
        )
        if can_calibrate:
            v.addWidget(calibration)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        v.addWidget(buttons)
        if dlg.exec():
            if self.job(
                partial(self.store.save, retain=keep.isChecked()), title.text(), r, self.audio
            ):
                if can_calibrate and calibration.isChecked():
                    metrics = r["metrics"]
                    self.local.setValue(
                        "lab-calibration/" + self.mic_id,
                        f"Previous background {metrics['background_dbfs']} dBFS · speech {metrics['speech_dbfs']} dBFS · estimated SNR {metrics['snr_db']} dB",
                    )
                self.offset = 0
                self.pages()
                self.status.setText("Private session saved.")
        dlg.deleteLater()

    def pages(self, delta=0):
        offset = max(0, self.offset + delta)
        rows = self.job(self.store.page, offset)
        if rows is None or not rows and delta > 0:
            return
        self.rows = rows
        self.offset = offset
        populate(
            self.saved,
            [
                [
                    title,
                    "Yes" if audio else "No",
                    s["dataset"],
                    rate(s["wer"]),
                    rate(s["cer"]),
                    s["words"] if s["words"] is not None else "—",
                    s["mic"],
                    number(s["snr"]),
                    s["profile"],
                    s["silence"],
                    s["books"],
                    s["passage"],
                    number(s["duration"]),
                    number(s["inference_ms"]),
                    s["model"],
                ]
                for key, title, s, audio in rows
            ],
        )

    def selection(self):
        return [self.rows[i.row()] for i in self.saved.selectionModel().selectedRows()]

    def one(self):
        rows = self.selection()
        if len(rows) == 1:
            return rows[0]
        self.status.setText("Select one saved test.")

    def open_session(self, replay=False):
        item = self.one()
        if not item:
            return
        result = self.job(self.store.load, item[0])
        if not result:
            return
        record, audio = result
        if replay and (not audio or not self.model.count()):
            self.status.setText("Reevaluation requires saved audio and an installed model.")
            return
        take = self.job(restore_take, audio) if audio else None
        if audio and not take:
            return
        self.rec.discard()
        if take:
            self.rec.take = take
            self.rec.transition(State.STOPPED)
        self.record, self.audio = record, audio
        self.show_record()
        self.refresh()
        self.start.setText("Start Test")
        self.status.setText("Saved session · " + item[1])
        if replay:
            self.begin(record)

    def compare(self):
        rows = self.selection()
        if len(rows) < 2:
            self.status.setText("Select two or more tests with Ctrl or Shift.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Compare saved tests")
        dlg.resize(760, 450)
        v = QVBoxLayout(dlg)
        v.addWidget(
            label("Compare like passages and references. Scroll horizontally for more tests.")
        )
        grid = table(["Condition", *[r[1] for r in rows]])
        populate(
            grid,
            [
                [
                    key,
                    *[
                        rate(s[key])
                        if key in ("wer", "cer", "punctuation", "capitalization", "vocabulary")
                        else s[key]
                        for _, _, s, _ in rows
                    ],
                ]
                for key in rows[0][2]
            ],
        )
        v.addWidget(grid)
        dlg.exec()
        dlg.deleteLater()

    def rename(self):
        if item := self.one():
            name, ok = QInputDialog.getText(self, "Rename private session", "Title", text=item[1])
            if ok:
                self.job(self.store.rename, item[0], name)
                self.pages()

    def delete(self):
        if (item := self.one()) and QMessageBox.question(
            self, "Delete test", "Permanently remove this saved test and its audio?"
        ) == QMessageBox.Yes:
            self.job(self.store.delete, item[0])
            self.pages(-100 if len(self.rows) == 1 else 0)

    def export(self):
        rows = self.selection()
        if not rows:
            self.status.setText("Select sessions to export.")
            return
        path, kind = QFileDialog.getSaveFileName(
            self,
            "Export private transcripts and results",
            "",
            "JSON (*.json);;CSV (*.csv);;Markdown (*.md)",
        )
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(kind.split("*")[-1][:-1])
            if (
                target.exists()
                and QMessageBox.question(self, "Overwrite", "Replace existing file?")
                != QMessageBox.Yes
            ):
                return

        def write():
            records = [
                dict(self.store.load(key, False)[0], test_id=key, title=title)
                for key, title, _, _ in rows
            ]
            export(target, records)
            return True

        if self.job(write):
            self.status.setText("Exported private results without audio.")
