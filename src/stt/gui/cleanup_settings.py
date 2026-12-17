"""Profile editor and private, non-executing preview."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from stt.cleanup.commands import EDIT, FORMATS
from stt.cleanup.engine import process
from stt.cleanup.models import (
    ACTIVATION,
    MODES,
    PROFILES,
    RULES,
    STYLES,
    expressions,
    profile,
    valid_phrase,
)

from .phrases import selected


def combo(options):
    box = QComboBox()
    box.addItems(options)
    return box


def action(title, slot):
    b = QPushButton(title)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: slot())
    return b


def note(form, text):
    label = QLabel(text)
    label.setWordWrap(True)
    form.addRow(label)


class CleanupSettings:
    def __init__(self, dialog, form, commands):
        self.dialog = dialog
        self.prefs = dialog.prefs
        self.custom = selected(self.prefs, "Custom")
        self.name = combo(PROFILES)
        self.name.setCurrentText(self.prefs.get("profile"))
        form.addRow("Active profile", self.name)
        self.copy = action("Copy current profile into Custom…", self.duplicate)
        form.addRow(self.copy)
        note(
            form,
            "Choose Custom to edit either tab. Changes apply to the next session. Off keeps the original. Suggest only adds a review note.",
        )
        self.fields = {}
        self.edits = []

        def add(where, key, title, choices=None):
            w = combo(choices) if choices else QCheckBox()
            self.fields[key] = w
            self.edits.append(w)
            where.addRow(title, w)
            return w

        for key, rule in RULES.items():
            if key == "join":
                continue
            choices = MODES[:2] if key in ("echo", "question") else MODES
            add(commands if key == "format" else form, key, rule.name, choices).setToolTip(
                rule.description
            )
        for key, title in [
            ("double", "Double quotes"),
            ("single", "Single quotes"),
            ("apostrophe", "Apostrophes"),
        ]:
            add(form, key, title, STYLES)
        add(form, "dots", "Ellipses", ["Preserve", "Three periods", "Ellipsis"])
        add(form, "dash", "Convert -- to em dash")
        add(form, "review", "Keep review history (100 phrases)")
        note(
            form,
            "Typography choices require Typography set to Suggest or Auto. Fillers use the more conservative of the category and expression settings.",
        )
        self.table = QTableWidget(0, 2)
        self.table.setAccessibleName("Filler expressions")
        self.table.setHorizontalHeaderLabels(["Expression", "Behavior"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(170)
        form.addRow(self.table)
        self.edits.append(self.table)
        row = QHBoxLayout()
        for title, fn in [
            ("Add", self.add),
            ("Remove", lambda: self.table.removeRow(self.table.currentRow())),
            ("Reset fillers", lambda: self.fill(expressions())),
        ]:
            b = action(title, fn)
            row.addWidget(b)
            self.edits.append(b)
        form.addRow(row)
        self.sample = QPlainTextEdit("Um, hello comma how are you question mark")
        self.sample.setMaximumHeight(84)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        form.addRow("Sample", self.sample)
        form.addRow(action("Preview without editing", self.preview))
        form.addRow("Result", self.output)
        form.addRow(action("Restore built-in rules disabled in review", self.restore))
        note(
            commands,
            "Edit Custom in Text Cleanup. Editing requests must stand alone. Say Computer literal new paragraph to insert the words. Replace Computer with your prefix.",
        )
        add(commands, "activation", "Activation", ACTIVATION)
        self.prefix = QLineEdit()
        self.prefix.setMaxLength(64)
        self.edits.append(self.prefix)
        commands.addRow("Command prefix", self.prefix)
        add(commands, "editing", "Allow editing commands")
        add(commands, "require_prefix", "Require prefix for all edits")
        add(commands, "literal", "Enable literal escape")
        self.find = QLineEdit()
        commands.addRow("Find a command", self.find)
        self.list = QListWidget()
        self.list.setAccessibleName("Commands and examples")
        self.list.setMinimumHeight(200)
        commands.addRow(self.list)
        self.find.textChanged.connect(self.filter)
        self.prefix.textChanged.connect(self.examples)
        defaults = action("Restore command defaults", self.command_defaults)
        commands.addRow(defaults)
        self.edits.append(defaults)
        self.reset_disabled = False
        self.current = None
        self.name.currentTextChanged.connect(self.load)
        self.load(self.name.currentText())

    def add(self, word="", mode="Suggest"):
        i = self.table.rowCount()
        if i >= 256:
            return
        self.table.insertRow(i)
        self.table.setItem(i, 0, QTableWidgetItem(word))
        box = combo(MODES)
        box.setCurrentText(mode)
        box.setAccessibleName("Filler behavior")
        self.table.setCellWidget(i, 1, box)
        if not word:
            self.table.setCurrentCell(i, 0)
            self.table.editItem(self.table.item(i, 0))

    def fill(self, entries):
        self.table.setRowCount(0)
        for k, v in entries.items():
            self.add(k, v)

    def examples(self):
        for i, name in enumerate((*FORMATS, *EDIT)):
            item = self.list.item(i)
            if item:
                example = self.prefix.text() + " " + name
                if name.endswith("next word"):
                    example += " blue"
                item.setText(example + "   " + (repr(FORMATS[name]) if FORMATS.get(name) else ""))
        self.filter()

    def filter(self):
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(self.find.text().casefold() not in item.text().casefold())

    def command_defaults(self):
        self.prefix.setText("Computer")
        self.fields["activation"].setCurrentText("Natural")
        self.fields["format"].setCurrentText("Auto")
        for key in ("require_prefix", "editing", "literal"):
            self.fields[key].setChecked(True)
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.Checked)

    def restore(self):
        self.reset_disabled = True
        self.load(self.name.currentText())

    def duplicate(self):
        if (
            QMessageBox.question(
                self.dialog,
                "Replace Custom",
                "Replace your Custom settings with this profile?",
                defaultButton=QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.custom = self.policy
            self.name.setCurrentText("Custom")

    def load(self, name):
        if self.current == "Custom" and not self.save():
            self.name.blockSignals(True)
            self.name.setCurrentText("Custom")
            self.name.blockSignals(False)
            return
        self.current = name
        custom = name == "Custom"
        p = self.policy = (
            self.custom
            if custom
            else (profile(name) if self.reset_disabled else selected(self.prefs, name))
        )
        self.copy.setEnabled(not custom)
        for w in self.edits:
            w.setEnabled(custom)
        for key, w in self.fields.items():
            value = p.rules[key] if key in p.rules else getattr(p, key)
            if isinstance(w, QComboBox):
                w.setCurrentText(value)
            else:
                w.setChecked(value)
        self.fill(p.fillers)
        self.list.clear()
        for name in (*FORMATS, *EDIT):
            item = QListWidgetItem(self.list)
            item.setCheckState(Qt.Unchecked if name in p.disabled else Qt.Checked)
            if not custom:
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
        self.prefix.setText(p.prefix)
        self.examples()
        self.output.clear()

    def save(self):
        if self.current != "Custom":
            return True
        p = self.custom
        entries = {}
        for i in range(self.table.rowCount()):
            word = self.table.item(i, 0).text().strip()
            if not valid_phrase(word) or word.lower() in {k.lower() for k in entries}:
                QMessageBox.warning(
                    self.dialog,
                    "Fillers",
                    "Use distinct words or phrases of up to 64 characters. Remove blank rows.",
                )
                return False
            entries[word] = self.table.cellWidget(i, 1).currentText()
        if not valid_phrase(self.prefix.text().strip()):
            QMessageBox.warning(self.dialog, "Commands", "Enter a prefix of one or more words.")
            return False
        p.fillers = entries
        p.prefix = self.prefix.text().strip()
        p.disabled = [
            name
            for i, name in enumerate((*FORMATS, *EDIT))
            if self.list.item(i).checkState() == Qt.Unchecked
        ]
        for key, w in self.fields.items():
            value = w.currentText() if isinstance(w, QComboBox) else w.isChecked()
            if key in p.rules:
                p.rules[key] = value
            else:
                setattr(p, key, value)
        return True

    def preview(self):
        if self.save():
            r = process(self.sample.toPlainText()[:2000], self.policy)
            self.output.setPlainText(
                r.text
                + "\n"
                + " · ".join(
                    r.operations + [c.reason for c in r.applied + r.suggestions] + r.warnings
                )
            )


class Review(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("Review dictation")
        self.resize(560, 440)
        self.phrases = win.speech.phrases
        form = QFormLayout(self)
        self.choice = combo([])
        self.choice.setMinimumContentsLength(16)
        self.choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        form.addRow("Phrase", self.choice)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.changes = QListWidget()
        self.changes.setWordWrap(True)
        form.addRow("Comparison", self.details)
        form.addRow("Changes", self.changes)
        form.addRow(
            action("Restore phrase", lambda: self.revert(True)),
            action("Revert change", lambda: self.revert(False)),
        )
        form.addRow(action("Disable selected rule", self.disable))
        self.vocab_action = combo(
            ["Remember", "Accept", "Reject", "Edit / move", "Disabled", "Suggest"]
        )
        self.vocab_action.setAccessibleName("Vocabulary action")
        form.addRow(action("Apply action", self.vocab), self.vocab_action)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.choice.currentIndexChanged.connect(self.show_entry)
        self.refresh()

    def refresh(self):
        current = None
        if self.isVisible() and self.choice.currentIndex() >= 0:
            current = self.entries[self.choice.currentIndex()]
        self.entries = (
            list(reversed(self.phrases.history)) if self.phrases.owner.policy.review else []
        )
        self.choice.clear()
        self.details.clear()
        self.changes.clear()
        self.status.setText("" if self.entries else "No phrases in this session.")
        for e in self.entries:
            self.choice.addItem(
                str(e.result.metadata["segment"] + 1) + "  " + e.result.original[:50]
            )

        if current in self.entries:
            self.choice.setCurrentIndex(self.entries.index(current))

    def show_entry(self, i):
        if i < 0:
            return
        r = self.entries[i].result
        self.details.setPlainText(
            "Raw\n"
            + r.metadata.get("raw", r.original)
            + "\nAfter overlap\n"
            + r.original
            + "\nInserted\n"
            + r.text
            + ("\nEditing request\n" + ", ".join(r.operations) if r.operations else "")
        )
        self.changes.clear()
        for label, items in [("Applied", r.applied), ("Suggested", r.suggestions)]:
            for c in items:
                state = label
                if c in self.entries[i].decided:
                    state = (
                        "Accepted"
                        if self.entries[i].decided[c]
                        else "Reverted"
                        if c in r.applied
                        else "Rejected"
                    )
                self.changes.addItem(
                    f"{state} · {c.rule} at {c.start} · {c.before!r} → {c.after!r} · {c.reason}"
                )
        self.changes.setCurrentRow(0)
        self.status.setText(" ".join(r.warnings))

    def revert(self, whole):
        if not self.entries:
            return
        e = self.entries[self.choice.currentIndex()]
        i = self.changes.currentRow()
        if (whole or 0 <= i < len(e.result.applied)) and self.phrases.restore(
            e, None if whole else i
        ):
            self.show_entry(self.choice.currentIndex())
            self.status.setText("Restored. Use Undo to reverse.")
        else:
            self.status.setText(
                "Cannot safely revert. The range changed or another rule depends on this edit."
            )

    def vocab(self):
        if not self.entries:
            return
        e = self.entries[self.choice.currentIndex()]
        i = self.changes.currentRow()
        c = (e.result.applied + e.result.suggestions)[i] if i >= 0 else None
        if self.parent().vocabulary.review(e, c, self.vocab_action.currentText()):
            self.show_entry(self.choice.currentIndex())
            self.status.setText("Updated.")
        else:
            self.status.setText("No change. Select an eligible vocabulary change or suggestion.")

    def disable(self):
        i = self.changes.currentRow()
        if i < 0:
            return
        r = self.entries[self.choice.currentIndex()].result
        key = (r.applied + r.suggestions)[i].rule
        if key == "vocabulary":
            self.vocab_action.setCurrentText("Disabled")
            self.vocab()
            return
        self.phrases.disable(key)
        self.status.setText(
            "Essential joining stays on."
            if key == "join"
            else f"Disabled {key}. Restore in Text Cleanup."
        )
